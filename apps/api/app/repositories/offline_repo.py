"""Offline Repository.

Handles:
- Offline package authorizations (time-bound, tenant-scoped, tamper-resistant).
- Authorized course, assessment, and game bundle generation.
- Idempotent batch synchronization outbox processing with server-side grading.
- Zero-trust score evaluation against PostgreSQL answer keys.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from app.authz.context import ScopeContext
from app.core.errors import BusinessRuleViolation, NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection
from app.services.offline_crypto import (
    sign_offline_package,
    generate_sync_receipt,
    verify_package_signature,
    compute_attempt_integrity_hash,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_uuid(val: Any) -> uuid.UUID | None:
    if not val:
        return None
    try:
        return uuid.UUID(str(val))
    except Exception:
        return None


def _parse_json(val: Any) -> Any:
    if isinstance(val, (dict, list)):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return {}
    return {}


def _parse_json_dict(val: Any) -> dict[str, Any]:
    parsed = _parse_json(val)
    return parsed if isinstance(parsed, dict) else {}


class OfflineRepository:
    @classmethod
    async def authorize_package(
        cls,
        ctx: ScopeContext,
        package_type: str,
        resource_id_str: str,
        duration_days: int = 7,
        device_fingerprint: str | None = None,
    ) -> dict[str, Any]:
        u_uuid = _safe_uuid(ctx.user_id)
        r_uuid = _safe_uuid(resource_id_str)
        if not u_uuid:
            raise ValidationError("Invalid user identifier.")
        if not r_uuid:
            raise ValidationError("Invalid resource identifier.")

        inst_uuid = _safe_uuid(ctx.college_id)
        now = _now()
        expires_at = now + timedelta(days=duration_days)

        async with get_pg_connection() as conn:
            if inst_uuid:
                inst_exists = await conn.fetchval("SELECT 1 FROM institutions WHERE id = $1", inst_uuid)
                if not inst_exists:
                    inst_uuid = None
            # Validate resource existence & permissions based on package_type
            if package_type == "COURSE_BUNDLE":
                course = await conn.fetchrow(
                    "SELECT id, title, description, thumbnail_url, institution_id FROM courses WHERE id = $1",
                    r_uuid,
                )
                if not course:
                    raise NotFound("Course not found.")
                manifest = {
                    "resourceId": str(course["id"]),
                    "title": course["title"],
                    "description": course.get("description"),
                    "thumbnailUrl": course.get("thumbnail_url"),
                    "type": "COURSE_BUNDLE",
                }
            elif package_type == "ASSESSMENT_PACK":
                quiz = await conn.fetchrow(
                    "SELECT id, title, duration_minutes, max_score, institution_id, batch_id, status FROM quizzes WHERE id = $1 AND status = 'active'",
                    r_uuid,
                )
                if not quiz:
                    raise NotFound("Active assessment not found.")
                manifest = {
                    "resourceId": str(quiz["id"]),
                    "title": quiz["title"],
                    "durationMinutes": quiz["duration_minutes"],
                    "maxScore": quiz["max_score"],
                    "type": "ASSESSMENT_PACK",
                }
            elif package_type == "GAME_PACK":
                game = await conn.fetchrow(
                    "SELECT id, title, code, category FROM games WHERE id = $1",
                    r_uuid,
                )
                if not game:
                    raise NotFound("Game not found.")
                manifest = {
                    "resourceId": str(game["id"]),
                    "title": game["title"],
                    "code": game.get("code"),
                    "category": game.get("category"),
                    "type": "GAME_PACK",
                }
            elif package_type == "EBOOK_PACK":
                ebook = await conn.fetchrow(
                    "SELECT id, title, author, allow_download FROM ebooks WHERE id = $1",
                    r_uuid,
                )
                if not ebook:
                    raise NotFound("eBook not found.")
                manifest = {
                    "resourceId": str(ebook["id"]),
                    "title": ebook["title"],
                    "author": ebook.get("author"),
                    "type": "EBOOK_PACK",
                }
            else:
                raise ValidationError(f"Unsupported package type '{package_type}'.")

            pkg_id = uuid.uuid4()
            duration_mins = int(quiz["duration_minutes"]) if (package_type == "ASSESSMENT_PACK" and quiz and quiz.get("duration_minutes")) else 60
            pkg_signature = sign_offline_package(str(pkg_id), str(r_uuid), str(u_uuid), expires_at.isoformat(), duration_mins)
            device_fp_hash = hashlib.sha256(device_fingerprint.encode("utf-8")).hexdigest() if device_fingerprint else None

            row = await conn.fetchrow(
                """
                INSERT INTO offline_packages (
                    id, user_id, institution_id, batch_id, package_type, resource_id,
                    server_revision, manifest, authorized_at, expires_at, status,
                    package_signature, max_duration_minutes, device_fingerprint_hash, downloaded_at
                ) VALUES (
                    $1, $2, $3, $4, $5, $6, 1, $7::jsonb, $8, $9, 'ACTIVE', $10, $11, $12, NOW()
                ) RETURNING id, server_revision, authorized_at, expires_at, status, package_signature
                """,
                pkg_id,
                u_uuid,
                inst_uuid,
                None,
                package_type,
                r_uuid,
                json.dumps(manifest),
                now,
                expires_at,
                pkg_signature,
                duration_mins,
                device_fp_hash,
            )

        return {
            "packageId": str(row["id"]),
            "packageType": package_type,
            "resourceId": str(r_uuid),
            "serverRevision": row["server_revision"],
            "manifest": manifest,
            "authorizedAt": row["authorized_at"].isoformat(),
            "expiresAt": row["expires_at"].isoformat(),
            "status": row["status"],
            "packageSignature": row.get("package_signature"),
            "durationMinutes": duration_mins,
        }

    @classmethod
    async def get_package_bundle(cls, ctx: ScopeContext, package_id_str: str) -> dict[str, Any]:
        p_uuid = _safe_uuid(package_id_str)
        u_uuid = _safe_uuid(ctx.user_id)
        if not p_uuid or not u_uuid:
            raise NotFound("Package not found.")

        async with get_pg_connection() as conn:
            pkg = await conn.fetchrow(
                """
                SELECT id, user_id, package_type, resource_id, server_revision,
                       manifest, authorized_at, expires_at, status, package_signature, max_duration_minutes
                FROM offline_packages
                WHERE id = $1 AND user_id = $2
                """,
                p_uuid,
                u_uuid,
            )
            if not pkg:
                raise NotFound("Offline package not found or does not belong to the current user.")

            now = _now()
            if pkg["expires_at"] < now:
                raise ScopeForbidden("Offline authorization package has expired. Please re-authorize online.")

            pkg_type = pkg["package_type"]
            resource_id = pkg["resource_id"]
            bundle_data: dict[str, Any] = {}

            if pkg_type == "COURSE_BUNDLE":
                course = await conn.fetchrow(
                    "SELECT id, title, description, thumbnail_url FROM courses WHERE id = $1",
                    resource_id,
                )
                modules = await conn.fetch(
                    "SELECT id, title, order_index FROM modules WHERE course_id = $1 ORDER BY order_index ASC",
                    resource_id,
                )
                lessons = await conn.fetch(
                    "SELECT id, module_id, title, content_type, text_content, duration_minutes, order_index FROM lessons WHERE course_id = $1 ORDER BY order_index ASC",
                    resource_id,
                )
                bundle_data = {
                    "course": dict(course) if course else {},
                    "modules": [dict(m) for m in modules],
                    "lessons": [dict(l) for l in lessons],
                }

            elif pkg_type == "ASSESSMENT_PACK":
                quiz = await conn.fetchrow(
                    """
                    SELECT id, title, kind, duration_minutes, max_score, questions,
                           settings, instructions, opens_at, closes_at, timing_mode
                    FROM quizzes WHERE id = $1
                    """,
                    resource_id,
                )
                if not quiz:
                    raise NotFound("Assessment not found.")

                raw_questions = _parse_json(quiz["questions"])
                if not isinstance(raw_questions, list):
                    raw_questions = []

                # SECURITY: Strip correct flags and answers before delivering to offline bundle
                sanitized_questions = []
                for q in raw_questions:
                    opts = [
                        {"id": str(o.get("id")), "text": o.get("text")}
                        for o in q.get("options", [])
                    ]
                    sanitized_questions.append({
                        "id": str(q.get("id")),
                        "text": q.get("text"),
                        "marks": q.get("marks", 1),
                        "question_type": q.get("question_type") or q.get("questionType") or ("mcq_multiple" if len(q.get("correct", [])) > 1 else "mcq_single"),
                        "options": opts,
                    })

                from app.repositories.assignment_quiz_repo import QuizRepository
                att_row = await conn.fetchrow(
                    """
                    SELECT id, question_order, option_order
                    FROM quiz_attempts
                    WHERE quiz_id = $1 AND student_user_id = $2
                      AND status = 'in_progress'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    resource_id, u_uuid,
                )
                q_settings = _parse_json(quiz.get("settings"))
                if att_row:
                    q_ord, o_ord = await QuizRepository._ensure_attempt_shuffle_order(
                        conn, att_row["id"], raw_questions, q_settings
                    )
                else:
                    q_ord, o_ord = QuizRepository._generate_shuffle_order(raw_questions, q_settings)
                sanitized_questions = QuizRepository._apply_shuffle_order(sanitized_questions, q_ord, o_ord)

                bundle_data = {
                    "quizId": str(quiz["id"]),
                    "title": quiz["title"],
                    "kind": quiz.get("kind", "quiz"),
                    "durationMinutes": quiz["duration_minutes"],
                    "maxScore": quiz["max_score"],
                    "timingMode": quiz.get("timing_mode", "FIXED_TOTAL"),
                    "instructions": quiz.get("instructions") or "Read each question carefully and select the best answer.",
                    "settings": _parse_json(quiz.get("settings")),
                    "questions": sanitized_questions,
                    "authorization": {
                        "studentId": str(u_uuid),
                        "authorizedAt": pkg["authorized_at"].isoformat(),
                        "expiresAt": pkg["expires_at"].isoformat(),
                        "packageSignature": pkg.get("package_signature"),
                    },
                }

            elif pkg_type == "GAME_PACK":
                game = await conn.fetchrow(
                    "SELECT id, title, code, category, rules_markdown, mechanics FROM games WHERE id = $1",
                    resource_id,
                )
                bundle_data = {
                    "game": dict(game) if game else {},
                }

        return {
            "packageId": str(pkg["id"]),
            "packageType": pkg["package_type"],
            "resourceId": str(pkg["resource_id"]),
            "serverRevision": pkg["server_revision"],
            "authorizedAt": pkg["authorized_at"].isoformat(),
            "expiresAt": pkg["expires_at"].isoformat(),
            "packageSignature": pkg.get("package_signature"),
            "bundle": bundle_data,
        }

    @classmethod
    async def process_sync_batch(
        cls, ctx: ScopeContext, operations: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        u_uuid = _safe_uuid(ctx.user_id)
        if not u_uuid:
            raise ValidationError("Invalid user session.")

        inst_uuid = _safe_uuid(ctx.college_id)
        results: list[dict[str, Any]] = []

        async with get_pg_connection() as conn:
            if inst_uuid:
                inst_exists = await conn.fetchval("SELECT 1 FROM institutions WHERE id = $1", inst_uuid)
                if not inst_exists:
                    inst_uuid = None
            for op in operations:
                op_id_str = op.get("operationId")
                op_uuid = _safe_uuid(op_id_str)
                if not op_uuid:
                    results.append({
                        "operationId": op_id_str,
                        "status": "FAILED",
                        "message": "Missing or malformed operationId UUID.",
                    })
                    continue

                # Idempotency check: see if operation already recorded
                existing_op = await conn.fetchrow(
                    "SELECT id, status, result FROM sync_operations WHERE user_id = $1 AND operation_id = $2",
                    u_uuid,
                    op_uuid,
                )
                if existing_op:
                    results.append({
                        "operationId": str(op_uuid),
                        "status": "ALREADY_PROCESSED",
                        "data": _parse_json(existing_op["result"]),
                    })
                    continue

                resource_type = op.get("resourceType")
                op_type = op.get("operationType")
                payload = op.get("payload") or {}
                resource_id = _safe_uuid(op.get("resourceId"))
                client_ts_str = op.get("clientTimestamp")
                client_ts = _now()
                if client_ts_str:
                    try:
                        client_ts = datetime.fromisoformat(client_ts_str.replace("Z", "+00:00"))
                    except Exception:
                        pass

                try:
                    async with conn.transaction():
                        op_result: dict[str, Any] = {}

                        # Operation 1: SUBMIT_ASSESSMENT (Server-Side Grading & Zero-Trust Scoring)
                        if op_type == "SUBMIT_ASSESSMENT" or resource_type == "ASSESSMENT_SUBMISSION":
                            quiz_id = _safe_uuid(payload.get("quizId") or resource_id)
                            if not quiz_id:
                                raise ValidationError("Missing quiz identifier.")

                            quiz = await conn.fetchrow(
                                "SELECT id, title, questions, max_score, allow_retake, settings FROM quizzes WHERE id = $1",
                                quiz_id,
                            )
                            if not quiz:
                                raise NotFound("Assessment not found.")

                            # Serialize concurrent sync/online mutations for this student+quiz
                            await conn.execute(
                                "SELECT pg_advisory_xact_lock(hashtext($1))",
                                f"{quiz_id}:{u_uuid}",
                            )

                            existing_attempt = await conn.fetchrow(
                                """
                                SELECT id, score, status, candidate_status, submission_reason, answer_source,
                                       answers, question_states, batch_id, institution_id
                                FROM quiz_attempts
                                WHERE quiz_id = $1 AND student_user_id = $2
                                  AND COALESCE(LOWER(status), '') <> 'superseded'
                                ORDER BY (CASE WHEN status = 'in_progress' THEN 0 ELSE 1 END), created_at DESC
                                LIMIT 1
                                """,
                                quiz_id,
                                u_uuid,
                            )
                            can_reconcile_late_timeout = bool(
                                existing_attempt
                                and existing_attempt["status"] == "completed"
                                and existing_attempt["submission_reason"] == "AUTO_SUBMITTED_CONNECTION_TIMEOUT"
                                and existing_attempt["answer_source"] != "LATE_OFFLINE_RECONCILED"
                            )
                            if existing_attempt and existing_attempt["status"] == "completed" and not quiz.get("allow_retake") and not can_reconcile_late_timeout:
                                # Conflict: already completed/submitted
                                await conn.execute(
                                    """
                                    INSERT INTO sync_conflicts (
                                        operation_id, user_id, institution_id, resource_type,
                                        resource_id, client_payload, server_state, reason
                                    ) VALUES (
                                        $1, $2, $3, 'ASSESSMENT_SUBMISSION', $4, $5::jsonb, $6::jsonb,
                                        'Assessment has already been submitted and does not permit retakes.'
                                    )
                                    """,
                                    op_uuid,
                                    u_uuid,
                                    inst_uuid,
                                    quiz_id,
                                    json.dumps(payload),
                                    json.dumps({"existingAttemptScore": existing_attempt["score"]}),
                                )
                                results.append({
                                    "operationId": str(op_uuid),
                                    "status": "CONFLICT",
                                    "message": "Assessment already submitted.",
                                })
                                continue

                            # Autoritative Server-Side Grading: evaluate answers against true key
                            raw_questions = _parse_json(quiz["questions"])
                            answers_list = payload.get("answers") or []
                            # If an in_progress attempt (or auto-submitted timeout attempt eligible for late reconciliation) exists, update that exact attempt row
                            if existing_attempt and (existing_attempt["status"] == "in_progress" or can_reconcile_late_timeout):
                                attempt_id = existing_attempt["id"]
                            else:
                                attempt_id = _safe_uuid(op.get("attemptId")) or uuid.uuid4()

                            answers_map: dict[str, Any] = {}
                            if isinstance(answers_list, list):
                                for a in answers_list:
                                    val = a.get("optionIds") if a.get("optionIds") is not None else a.get("optionId")
                                    answers_map[str(a.get("questionId"))] = val
                            elif isinstance(answers_list, dict):
                                answers_map = {str(k): v for k, v in answers_list.items()}

                            # Check if attempt already exists with server-locked questions or server-saved drafts
                            existing_att = existing_attempt
                            if not existing_att:
                                existing_att = await conn.fetchrow(
                                    "SELECT id, answers, question_states FROM quiz_attempts WHERE id = $1",
                                    attempt_id,
                                )
                            if existing_att:
                                srv_answers = _parse_json_dict(existing_att["answers"]) if existing_att["answers"] else {}
                                # Preserve server drafts not present in offline payload
                                for qid, ans_val in srv_answers.items():
                                    if qid not in answers_map and ans_val not in (None, "", [], {}):
                                        answers_map[qid] = str(ans_val)
                                if existing_att["question_states"]:
                                    srv_q_states = _parse_json_dict(existing_att["question_states"])
                                    # Protect locked answers from being overwritten by stale offline drafts
                                    for qid, qst in srv_q_states.items():
                                        if qst.get("is_locked") and qid in srv_answers:
                                            answers_map[qid] = str(srv_answers[qid])

                            earned = 0.0
                            possible = 0.0
                            correct_count = 0
                            incorrect_count = 0
                            unattempted_count = 0
                            for q in raw_questions:
                                m = float(q.get("marks", 1))
                                neg = float(q.get("negative", 0))
                                possible += m
                                qid = str(q.get("id"))
                                raw_chosen = answers_map.get(qid)
                                q_type = q.get("question_type") or q.get("questionType") or "mcq_single"

                                if isinstance(raw_chosen, list):
                                    chosen_set = {str(c).strip().upper() for c in raw_chosen if str(c).strip()}
                                elif raw_chosen is not None and str(raw_chosen).strip():
                                    chosen_set = {str(raw_chosen).strip().upper()}
                                else:
                                    chosen_set = set()

                                if not chosen_set:
                                    unattempted_count += 1
                                    continue

                                correct_set = {
                                    str(opt.get("id")).strip().upper()
                                    for opt in q.get("options", [])
                                    if opt.get("correct")
                                }
                                if not correct_set and isinstance(q.get("correct"), list):
                                    correct_set = {str(c).strip().upper() for c in q.get("correct", []) if str(c).strip()}

                                if q_type == "mcq_multiple":
                                    is_corr = bool(chosen_set and chosen_set == correct_set)
                                else:
                                    is_corr = bool(len(chosen_set) == 1 and next(iter(chosen_set)) in correct_set)

                                if is_corr:
                                    earned += m
                                    correct_count += 1
                                else:
                                    earned += (neg if neg < 0 else (-abs(neg) if neg > 0 else 0.0))
                                    incorrect_count += 1

                            earned = max(0.0, earned)

                            official_score = round(earned / possible * 100, 1) if possible > 0 else 0.0
                            pct_score = round(earned / possible * 100, 2) if possible > 0 else 0.0
                            q_settings = _parse_json_dict(quiz["settings"]) if quiz["settings"] else {}
                            passing_marks = float(q_settings.get("passing_marks") or 0)
                            passed = official_score >= passing_marks if passing_marks > 0 else pct_score >= 40.0
                            duration_secs = int(payload.get("durationSeconds") or 0)
                            integrity_hash = payload.get("integrityHash") or payload.get("clientHash")
                            local_sub_str = payload.get("localSubmittedAt")
                            local_submitted_at = None
                            if local_sub_str:
                                try:
                                    local_submitted_at = datetime.fromisoformat(local_sub_str.replace("Z", "+00:00"))
                                except Exception:
                                    pass

                            # Persist attempt record matching quiz_attempts schema
                            await conn.execute(
                                """
                                INSERT INTO quiz_attempts (
                                    id, quiz_id, student_user_id, score, possible, percentage, passed,
                                    correct_count, incorrect_count, unattempted_count,
                                    answers, status, candidate_status, submission_source,
                                    submission_reason, offline_integrity_hash, time_taken_seconds,
                                    local_submitted_at, remaining_seconds, created_at, completed_at, answer_source
                                ) VALUES (
                                    $1, $2, $3, $4, $5, $6, $7,
                                    $8, $9, $10,
                                    $11::jsonb, 'completed', 'OFFLINE_SUBMITTED', 'OFFLINE_SYNC',
                                    'OFFLINE_SYNC_SUBMIT', $12, $13,
                                    $14, 0, NOW() - ($15 * INTERVAL '1 second'), NOW(), $16
                                ) ON CONFLICT (id) DO UPDATE SET
                                    score = EXCLUDED.score,
                                    possible = EXCLUDED.possible,
                                    percentage = EXCLUDED.percentage,
                                    passed = EXCLUDED.passed,
                                    correct_count = EXCLUDED.correct_count,
                                    incorrect_count = EXCLUDED.incorrect_count,
                                    unattempted_count = EXCLUDED.unattempted_count,
                                    answers = EXCLUDED.answers,
                                    status = 'completed',
                                    candidate_status = 'OFFLINE_SUBMITTED',
                                    submission_source = 'OFFLINE_SYNC',
                                    submission_reason = 'OFFLINE_SYNC_SUBMIT',
                                    offline_integrity_hash = EXCLUDED.offline_integrity_hash,
                                    time_taken_seconds = EXCLUDED.time_taken_seconds,
                                    local_submitted_at = EXCLUDED.local_submitted_at,
                                    remaining_seconds = 0,
                                    completed_at = COALESCE(quiz_attempts.completed_at, NOW()),
                                    answer_source = EXCLUDED.answer_source
                                """,
                                attempt_id,
                                quiz_id,
                                u_uuid,
                                int(official_score),
                                int(quiz["max_score"] or 100),
                                pct_score,
                                passed,
                                correct_count,
                                incorrect_count,
                                unattempted_count,
                                json.dumps(answers_map),
                                integrity_hash,
                                int(duration_secs),
                                local_submitted_at,
                                float(duration_secs),
                                "LATE_OFFLINE_RECONCILED" if can_reconcile_late_timeout else "OFFLINE_SYNC",
                            )

                            # Ingest offline camera snapshots if present in payload
                            # Only a few photos per attempt are kept (see app.services.snapshot_storage).
                            from app.services.snapshot_storage import select_offline_snapshots
                            raw_snapshots = [
                                s for s in (payload.get("snapshots") or [])
                                if isinstance(s, dict) and (s.get("imageData") or s.get("frame") or s.get("image"))
                            ]
                            already_saved = await conn.fetchval(
                                """
                                SELECT COUNT(*) FROM quiz_camera_snapshots
                                WHERE quiz_id = $1 AND student_user_id = $2
                                  AND attempt_id IS NOT DISTINCT FROM $3
                                """,
                                quiz_id, u_uuid, attempt_id,
                            )
                            for snap in select_offline_snapshots(raw_snapshots, already_saved=int(already_saved or 0)):
                                snap_data = snap.get("imageData") or snap.get("frame") or snap.get("image") or ""
                                evt_type = snap.get("eventType") or "PERIODIC"
                                if snap_data:
                                    await conn.execute(
                                        """
                                        INSERT INTO quiz_camera_snapshots (
                                            quiz_id, student_user_id, attempt_id, event_type, image_data, snapshot_timestamp, created_at
                                        ) VALUES ($1, $2, $3, $4, $5, NOW(), NOW())
                                        """,
                                        quiz_id,
                                        u_uuid,
                                        attempt_id,
                                        evt_type,
                                        snap_data,
                                    )

                            # Ingest offline proctoring events if present in payload
                            raw_events = payload.get("proctoringEvents") or payload.get("proctoringLogs") or payload.get("eventSequence") or []
                            for ev in raw_events:
                                ev_type = ev.get("eventType") or ev.get("type") or "UNKNOWN_VIOLATION"
                                ev_ts_str = ev.get("timestamp") or ev.get("clientTimestamp")
                                ev_ts = None
                                if ev_ts_str:
                                    try:
                                        ev_ts = datetime.fromisoformat(ev_ts_str.replace("Z", "+00:00"))
                                    except Exception:
                                        pass
                                ev_elapsed = int(ev.get("elapsedSeconds") or ev.get("elapsed") or 0)
                                await conn.execute(
                                    """
                                    INSERT INTO offline_proctoring_logs (
                                        attempt_id, quiz_id, user_id, event_type, client_timestamp, elapsed_seconds, metadata, created_at
                                    ) VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, NOW())
                                    """,
                                    attempt_id,
                                    quiz_id,
                                    u_uuid,
                                    ev_type,
                                    ev_ts or _now(),
                                    ev_elapsed,
                                    json.dumps(ev.get("metadata") or {}),
                                )

                            # Generate permanent assessment report snapshot
                            try:
                                from app.repositories.assessment_report_repo import AssessmentReportRepository
                                await AssessmentReportRepository.generate_and_persist_report(
                                    attempt_id,
                                    conn=conn,
                                    allow_refresh_recovered=can_reconcile_late_timeout,
                                )
                            except Exception as e:
                                import logging
                                logging.getLogger("app").error("offline_assessment_report_failed", extra={"error": str(e), "attempt_id": str(attempt_id)})

                            processed_at_iso = _now().isoformat()
                            receipt = generate_sync_receipt(
                                str(attempt_id), str(quiz_id), str(u_uuid), official_score, processed_at_iso
                            )

                            op_result = {
                                "attemptId": str(attempt_id),
                                "quizId": str(quiz_id),
                                "officialScore": official_score,
                                "passed": official_score >= 50.0,
                                "evaluatedAt": processed_at_iso,
                                "receipt": receipt,
                            }

                        # Operation 2: COMPLETE_LESSON
                        elif op_type == "COMPLETE_LESSON" or resource_type == "LESSON_COMPLETION":
                            course_id = _safe_uuid(payload.get("courseId") or resource_id)
                            lesson_id = _safe_uuid(payload.get("lessonId"))
                            if course_id:
                                # Ensure enrollment exists
                                await conn.execute(
                                    """
                                    INSERT INTO enrollments (
                                        course_id, participant_user_id, institution_id, department_id,
                                        enrollment_status, enrolled_at
                                    ) VALUES (
                                        $1, $2, $3, $4, 'ACTIVE', NOW()
                                    ) ON CONFLICT (course_id, participant_user_id) DO NOTHING
                                    """,
                                    course_id,
                                    u_uuid,
                                    inst_uuid,
                                    _safe_uuid(ctx.department_id),
                                )
                            op_result = {
                                "courseId": str(course_id) if course_id else None,
                                "lessonId": str(lesson_id) if lesson_id else None,
                                "completed": True,
                            }

                        # Operation 3: SUBMIT_GAME
                        elif op_type == "SUBMIT_GAME" or resource_type == "GAME_ATTEMPT":
                            game_id = _safe_uuid(payload.get("gameId") or resource_id)
                            g_score = float(payload.get("score") or 0.0)
                            attempt_id = _safe_uuid(op.get("attemptId")) or uuid.uuid4()
                            if game_id:
                                await conn.execute(
                                    """
                                    INSERT INTO game_attempts (
                                        id, game_id, participant_user_id, institution_id, department_id,
                                        score, accuracy_percentage, status, current_difficulty, highest_difficulty,
                                        completed_at
                                    ) VALUES (
                                        $1, $2, $3, $4, $5, $6, 85.0, 'COMPLETED', 'INTERMEDIATE', 'INTERMEDIATE', NOW()
                                    ) ON CONFLICT (id) DO NOTHING
                                    """,
                                    attempt_id,
                                    game_id,
                                    u_uuid,
                                    inst_uuid,
                                    _safe_uuid(ctx.department_id),
                                    Decimal(str(g_score)),
                                )
                            op_result = {
                                "attemptId": str(attempt_id),
                                "gameId": str(game_id) if game_id else None,
                                "score": g_score,
                            }

                        else:
                            op_result = {"acknowledged": True}

                        # Record in sync_operations table for idempotency
                        await conn.execute(
                            """
                            INSERT INTO sync_operations (
                                operation_id, user_id, institution_id, resource_type,
                                resource_id, operation_type, payload, client_timestamp,
                                server_received_at, status, result
                            ) VALUES (
                                $1, $2, $3, $4, $5, $6, $7::jsonb, $8, NOW(), 'PROCESSED', $9::jsonb
                            )
                            """,
                            op_uuid,
                            u_uuid,
                            inst_uuid,
                            resource_type or "GENERIC",
                            resource_id or op_uuid,
                            op_type or "SYNC",
                            json.dumps(payload),
                            client_ts,
                            json.dumps(op_result),
                        )

                        results.append({
                            "operationId": str(op_uuid),
                            "status": "PROCESSED",
                            "data": op_result,
                        })

                except Exception as err:
                    results.append({
                        "operationId": str(op_uuid),
                        "status": "FAILED",
                        "message": str(err),
                    })

        return results
