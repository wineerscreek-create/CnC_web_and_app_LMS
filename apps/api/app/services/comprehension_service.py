"""Phase 2 (Closing): Reading & Audiobook/Listening Comprehension Assessment Service -> EEDI."""
from __future__ import annotations

import json
import uuid
from typing import Any

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import BusinessRuleViolation, NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection
from app.services.eedi_performance_service import EediPerformanceService
from app.services.trainer_evaluation_workspace import _get_trainer_batch_ids


def _parse_uuid(val: str | uuid.UUID | None, field: str) -> uuid.UUID | None:
    if val is None or val == "":
        return None
    try:
        return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))
    except ValueError as exc:
        raise ValidationError(f"Invalid {field}") from exc


async def create_comprehension_assessment(ctx: ScopeContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Trainer/Admin/SuperAdmin creates & assigns a READING or LISTENING comprehension assessment."""
    if ctx.role not in (Role.TRAINER, Role.ADMIN, Role.SUPER_ADMIN):
        raise ScopeForbidden("Only Trainers, Admins, or Super Admins can create comprehension assessments.")

    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValidationError("title is required")

    a_type = str(payload.get("assessmentType") or "READING").strip().upper()
    if a_type not in ("READING", "LISTENING"):
        raise ValidationError("assessmentType must be READING or LISTENING")

    default_param = "COM06" if a_type == "LISTENING" else "PRB01"
    target_param = str(payload.get("targetParameterCode") or default_param).strip().upper()

    questions = payload.get("questions") or []
    if not isinstance(questions, list) or len(questions) == 0:
        raise ValidationError("At least one comprehension question is required")

    norm_questions: list[dict[str, Any]] = []
    for idx, q in enumerate(questions):
        prompt = str(q.get("prompt") or "").strip()
        options = q.get("options") or []
        correct_idx = q.get("correctIndex")
        if not prompt or not isinstance(options, list) or len(options) < 2 or correct_idx is None:
            raise ValidationError(f"Question {idx + 1} must include prompt, >=2 options, and correctIndex")
        q_param = str(q.get("parameterCode") or target_param).strip().upper()
        norm_questions.append({
            "id": str(q.get("id") or f"q{idx + 1}"),
            "prompt": prompt,
            "options": [str(o) for o in options],
            "correctIndex": int(correct_idx),
            "parameterCode": q_param,
            "maxMarks": float(q.get("maxMarks") or 1.0),
        })

    ebook_id = _parse_uuid(payload.get("ebookId"), "ebookId")
    batch_id = _parse_uuid(payload.get("batchId"), "batchId")
    req_inst_id = _parse_uuid(payload.get("institutionId"), "institutionId")
    if ctx.role is Role.ADMIN:
        if not ctx.college_id:
            raise ScopeForbidden("Admin must belong to an institution.")
        if req_inst_id and req_inst_id != uuid.UUID(str(ctx.college_id)):
            raise ScopeForbidden("Admin cannot create assessments for another institution.")
        inst_id = uuid.UUID(str(ctx.college_id))
    else:
        inst_id = _parse_uuid(ctx.college_id, "institutionId") if ctx.college_id else req_inst_id

    async with get_pg_connection() as conn:
        registry = await EediPerformanceService.get_registered_parameters(conn)
        if target_param not in registry:
            raise ValidationError(f"Unknown targetParameterCode: {target_param}")
        for q in norm_questions:
            if q["parameterCode"] not in registry:
                raise ValidationError(f"Unknown question parameterCode: {q['parameterCode']}")

        if batch_id:
            b_inst = await conn.fetchval("SELECT institution_id FROM batches WHERE id = $1 AND deleted_at IS NULL", batch_id)
            if not b_inst:
                raise NotFound("Batch not found.")
            if ctx.role is Role.ADMIN and b_inst != inst_id:
                raise ScopeForbidden("Batch belongs to another institution.")
            if ctx.role is Role.TRAINER:
                allowed_batches = await _get_trainer_batch_ids(conn, ctx)
                if batch_id not in allowed_batches:
                    raise ScopeForbidden("You are not assigned to this batch.")

        aid = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO comprehension_assessments (
                id, ebook_id, institution_id, batch_id, created_by_user_id,
                title, assessment_type, audio_url, reading_passage, questions,
                target_parameter_code, pass_percentage, is_published, created_at, updated_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, $11, $12, $13, NOW(), NOW())
            """,
            aid,
            ebook_id,
            inst_id,
            batch_id,
            uuid.UUID(str(ctx.user_id)),
            title,
            a_type,
            payload.get("audioUrl"),
            payload.get("readingPassage"),
            json.dumps(norm_questions),
            target_param,
            float(payload.get("passPercentage") or 60.0),
            bool(payload.get("isPublished", True)),
        )
    return {
        "id": str(aid),
        "title": title,
        "assessmentType": a_type,
        "targetParameterCode": target_param,
        "questionCount": len(norm_questions),
    }


async def list_comprehension_assessments(ctx: ScopeContext, assessment_type: str | None = None) -> list[dict[str, Any]]:
    """Lists comprehension assessments scoped to the caller's role."""
    async with get_pg_connection() as conn:
        conds = ["ca.is_published = TRUE"] if ctx.role is Role.STUDENT else ["1=1"]
        params: list[Any] = []
        if assessment_type:
            params.append(assessment_type.strip().upper())
            conds.append(f"ca.assessment_type = ${len(params)}")

        if ctx.role is Role.STUDENT:
            uid = uuid.UUID(str(ctx.user_id))
            sp = await conn.fetchrow("SELECT batch_id, institution_id FROM student_profiles WHERE user_id = $1", uid)
            s_batch = sp["batch_id"] if sp else None
            s_inst = sp["institution_id"] if sp else (_parse_uuid(ctx.college_id, "collegeId") if ctx.college_id else None)
            params.append(s_batch)
            b_idx = len(params)
            params.append(s_inst)
            i_idx = len(params)
            conds.append(f"(ca.batch_id IS NULL OR ca.batch_id = ${b_idx})")
            conds.append(f"(ca.institution_id IS NULL OR ca.institution_id = ${i_idx})")
        elif ctx.role is Role.TRAINER:
            allowed_batches = await _get_trainer_batch_ids(conn, ctx)
            params.append(allowed_batches)
            b_idx = len(params)
            params.append(uuid.UUID(str(ctx.user_id)))
            u_idx = len(params)
            conds.append(f"(ca.created_by_user_id = ${u_idx} OR ca.batch_id = ANY(${b_idx}::uuid[]))")
        elif ctx.role is Role.ADMIN and ctx.college_id:
            params.append(uuid.UUID(str(ctx.college_id)))
            conds.append(f"ca.institution_id = ${len(params)}")

        rows = await conn.fetch(
            f"""
            SELECT ca.id, ca.ebook_id, ca.batch_id, ca.title, ca.assessment_type,
                   ca.audio_url, ca.reading_passage, ca.questions,
                   ca.target_parameter_code, ca.pass_percentage, ca.is_published, ca.created_at
            FROM comprehension_assessments ca
            WHERE {' AND '.join(conds)}
            ORDER BY ca.created_at DESC
            LIMIT 100
            """,
            *params,
        )

        attempt_map: dict[uuid.UUID, dict[str, Any]] = {}
        if ctx.role is Role.STUDENT and rows:
            aids = [r["id"] for r in rows]
            at_rows = await conn.fetch(
                """
                SELECT assessment_id, consumed_content, percentage, passed, eedi_synced, submitted_at
                FROM comprehension_attempts
                WHERE participant_user_id = $1 AND assessment_id = ANY($2::uuid[])
                """,
                uuid.UUID(str(ctx.user_id)),
                aids,
            )
            attempt_map = {r["assessment_id"]: dict(r) for r in at_rows}

        out: list[dict[str, Any]] = []
        for r in rows:
            qs = json.loads(r["questions"]) if isinstance(r["questions"], str) else (r["questions"] or [])
            safe_qs = [
                {
                    "id": q["id"],
                    "prompt": q["prompt"],
                    "options": q["options"],
                    "parameterCode": q.get("parameterCode"),
                    "maxMarks": q.get("maxMarks", 1.0),
                    **({"correctIndex": q["correctIndex"]} if ctx.role is not Role.STUDENT else {}),
                }
                for q in qs
            ]
            att = attempt_map.get(r["id"])
            out.append({
                "id": str(r["id"]),
                "ebookId": str(r["ebook_id"]) if r["ebook_id"] else None,
                "batchId": str(r["batch_id"]) if r["batch_id"] else None,
                "title": r["title"],
                "assessmentType": r["assessment_type"],
                "audioUrl": r["audio_url"],
                "readingPassage": r["reading_passage"],
                "targetParameterCode": r["target_parameter_code"],
                "passPercentage": float(r["pass_percentage"]),
                "questions": safe_qs,
                "studentProgress": {
                    "consumedContent": bool(att["consumed_content"]) if att else False,
                    "percentage": float(att["percentage"]) if att and att["percentage"] is not None else None,
                    "passed": att["passed"] if att else None,
                    "eediSynced": bool(att["eedi_synced"]) if att else False,
                    "submittedAt": att["submitted_at"].isoformat() if att and att["submitted_at"] else None,
                } if ctx.role is Role.STUDENT else None,
            })
        return out


async def mark_content_consumed(ctx: ScopeContext, assessment_id: str) -> dict[str, Any]:
    """Marks reading/audio content consumed. NEVER awards an EEDI score without comprehension submission."""
    if ctx.role is not Role.STUDENT:
        raise ScopeForbidden("Only students can record content consumption.")
    a_uuid = _parse_uuid(assessment_id, "assessmentId")
    uid = uuid.UUID(str(ctx.user_id))

    async with get_pg_connection() as conn:
        ca = await conn.fetchrow("SELECT id, batch_id, institution_id, is_published FROM comprehension_assessments WHERE id = $1", a_uuid)
        if not ca or not ca["is_published"]:
            raise NotFound("Comprehension assessment not found.")
        sp = await conn.fetchrow("SELECT batch_id, institution_id, current_semester FROM student_profiles WHERE user_id = $1", uid)
        if ca["batch_id"] and (not sp or sp["batch_id"] != ca["batch_id"]):
            raise ScopeForbidden("Assessment not assigned to your batch.")
        semester = int(sp["current_semester"] or 3) if sp else 3

        await conn.execute(
            """
            INSERT INTO comprehension_attempts (id, assessment_id, participant_user_id, semester, consumed_content, consumed_at, created_at, updated_at)
            VALUES ($1, $2, $3, $4, TRUE, NOW(), NOW(), NOW())
            ON CONFLICT (assessment_id, participant_user_id)
            DO UPDATE SET consumed_content = TRUE, consumed_at = COALESCE(comprehension_attempts.consumed_at, NOW()), updated_at = NOW()
            """,
            uuid.uuid4(), a_uuid, uid, semester,
        )
    return {"assessmentId": str(a_uuid), "consumedContent": True, "eediSynced": False}


async def submit_comprehension_attempt(
    ctx: ScopeContext,
    assessment_id: str,
    answers: dict[str, int],
) -> dict[str, Any]:
    """Grades comprehension answers, writes evidence, and idempotently syncs to EEDI."""
    if ctx.role is not Role.STUDENT:
        raise ScopeForbidden("Only students can submit comprehension assessments.")
    a_uuid = _parse_uuid(assessment_id, "assessmentId")
    uid = uuid.UUID(str(ctx.user_id))

    async with get_pg_connection() as conn:
        ca = await conn.fetchrow("SELECT * FROM comprehension_assessments WHERE id = $1", a_uuid)
        if not ca or not ca["is_published"]:
            raise NotFound("Comprehension assessment not found.")

        att = await conn.fetchrow(
            "SELECT * FROM comprehension_attempts WHERE assessment_id = $1 AND participant_user_id = $2",
            a_uuid, uid,
        )
        if not att or not att["consumed_content"]:
            raise BusinessRuleViolation("You must complete reading/listening to the assigned content before submitting.")
        if att["submitted_at"] is not None:
            raise BusinessRuleViolation("Comprehension assessment has already been submitted.")

        qs = json.loads(ca["questions"]) if isinstance(ca["questions"], str) else (ca["questions"] or [])
        registry = await EediPerformanceService.get_registered_parameters(conn)

        earned = 0.0
        possible = 0.0
        param_acc: dict[str, dict[str, float]] = {}
        ev_details: list[dict[str, Any]] = []

        for q in qs:
            qid = str(q["id"])
            max_m = float(q.get("maxMarks") or 1.0)
            correct_idx = int(q["correctIndex"])
            chosen = answers.get(qid)
            is_correct = chosen is not None and int(chosen) == correct_idx
            score_m = max_m if is_correct else 0.0
            earned += score_m
            possible += max_m

            p_code = str(q.get("parameterCode") or ca["target_parameter_code"]).upper()
            bucket = param_acc.setdefault(p_code, {"earned": 0.0, "possible": 0.0})
            bucket["earned"] += score_m
            bucket["possible"] += max_m
            ev_details.append({"questionId": qid, "parameterCode": p_code, "correct": is_correct, "earned": score_m, "possible": max_m})

        pct = round((earned / possible) * 100.0, 2) if possible > 0 else 0.0
        passed = pct >= float(ca["pass_percentage"])
        evidence = {"assessmentType": ca["assessment_type"], "questions": ev_details, "percentage": pct}

        await conn.execute(
            """
            UPDATE comprehension_attempts
            SET answers = $2::jsonb,
                earned_marks = $3,
                possible_marks = $4,
                percentage = $5,
                passed = $6,
                evidence_summary = $7::jsonb,
                submitted_at = NOW(),
                updated_at = NOW()
            WHERE id = $1
            """,
            att["id"],
            json.dumps(answers),
            earned,
            possible,
            pct,
            passed,
            json.dumps(evidence),
        )

        # Sync idempotently to EediPerformanceService
        source_module = "LISTENING_COMPREHENSION" if ca["assessment_type"] == "LISTENING" else "READING_COMPREHENSION"
        synced_params: list[dict[str, Any]] = []
        param_evidence: dict[str, float] = {}
        for p_code, p_vals in param_acc.items():
            if p_code not in registry:
                continue
            p_max = float(registry[p_code]["max_score"] or 5.0)
            p_pct = (p_vals["earned"] / p_vals["possible"]) * 100.0 if p_vals["possible"] > 0 else 0.0
            raw_score = round((p_pct / 100.0) * p_max, 2)
            param_evidence[p_code] = raw_score
            synced_params.append({"parameterCode": p_code, "rawScore": raw_score, "maxScore": p_max, "percentage": round(p_pct, 2)})

        if param_evidence:
            await EediPerformanceService.process_sync_event(
                idempotency_key=f"comp:{att['id']}",
                source_module=source_module,
                source_record_id=str(att["id"]),
                participant_user_id=uid,
                semester=int(att["semester"] or 3),
                parameter_evidence=param_evidence,
                score_source="AUTOMATIC",
                payload={"assessmentId": str(a_uuid), "title": ca["title"], "percentage": pct},
                conn=conn,
            )

        await conn.execute("UPDATE comprehension_attempts SET eedi_synced = TRUE, updated_at = NOW() WHERE id = $1", att["id"])

    return {
        "attemptId": str(att["id"]),
        "assessmentId": str(a_uuid),
        "assessmentType": ca["assessment_type"],
        "earnedMarks": earned,
        "possibleMarks": possible,
        "percentage": pct,
        "passed": passed,
        "eediSynced": True,
        "syncedParameters": synced_params,
    }


async def list_trainer_comprehension_overview(ctx: ScopeContext, batch_id: str | None = None) -> list[dict[str, Any]]:
    """Trainer/Admin/SuperAdmin visibility into comprehension attempts and EEDI evidence."""
    if ctx.role not in (Role.TRAINER, Role.ADMIN, Role.SUPER_ADMIN):
        raise ScopeForbidden("Not authorized.")
    async with get_pg_connection() as conn:
        conds = ["1=1"]
        params: list[Any] = []
        if ctx.role is Role.TRAINER:
            allowed_batches = await _get_trainer_batch_ids(conn, ctx)
            if batch_id:
                b_uuid = _parse_uuid(batch_id, "batchId")
                if b_uuid not in allowed_batches:
                    raise ScopeForbidden("You are not assigned to this batch.")
                allowed_batches = [b_uuid]
            params.append(allowed_batches)
            conds.append(f"sp.batch_id = ANY(${len(params)}::uuid[])")
        elif ctx.role is Role.ADMIN and ctx.college_id:
            admin_inst = uuid.UUID(str(ctx.college_id))
            if batch_id:
                b_uuid = _parse_uuid(batch_id, "batchId")
                b_inst = await conn.fetchval("SELECT institution_id FROM batches WHERE id = $1", b_uuid)
                if not b_inst or b_inst != admin_inst:
                    raise ScopeForbidden("Batch belongs to another institution.")
                params.append(b_uuid)
                conds.append(f"sp.batch_id = ${len(params)}")
            params.append(admin_inst)
            conds.append(f"u.institution_id = ${len(params)}")
        elif batch_id:
            params.append(_parse_uuid(batch_id, "batchId"))
            conds.append(f"sp.batch_id = ${len(params)}")

        rows = await conn.fetch(
            f"""
            SELECT att.id AS attempt_id, ca.id AS assessment_id, ca.title, ca.assessment_type,
                   ca.target_parameter_code, u.id AS student_id, u.name AS student_name,
                   sp.roll_number, att.consumed_content, att.percentage, att.passed,
                   att.eedi_synced, att.submitted_at
            FROM comprehension_attempts att
            JOIN comprehension_assessments ca ON ca.id = att.assessment_id
            JOIN users u ON u.id = att.participant_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            WHERE {' AND '.join(conds)}
            ORDER BY att.submitted_at DESC NULLS LAST, att.created_at DESC
            LIMIT 200
            """,
            *params,
        )
        return [
            {
                "attemptId": str(r["attempt_id"]),
                "assessmentId": str(r["assessment_id"]),
                "title": r["title"],
                "assessmentType": r["assessment_type"],
                "targetParameterCode": r["target_parameter_code"],
                "studentId": str(r["student_id"]),
                "studentName": r["student_name"],
                "rollNumber": r["roll_number"],
                "consumedContent": bool(r["consumed_content"]),
                "percentage": float(r["percentage"]) if r["percentage"] is not None else None,
                "passed": r["passed"],
                "eediSynced": bool(r["eedi_synced"]),
                "submittedAt": r["submitted_at"].isoformat() if r["submitted_at"] else None,
            }
            for r in rows
        ]
