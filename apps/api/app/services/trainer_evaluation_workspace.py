"""Phase F: Batch-Isolated Trainer Evaluation Workspace Service."""
from __future__ import annotations

import uuid
from typing import Any

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import BusinessRuleViolation, NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection
from app.services.eedi_performance_service import EediPerformanceService
from app.services.scoring import PILLAR_LABELS, band_for


async def _get_trainer_batch_ids(conn: Any, ctx: ScopeContext) -> list[uuid.UUID]:
    if ctx.role is Role.SUPER_ADMIN:
        rows = await conn.fetch("SELECT id FROM batches WHERE deleted_at IS NULL")
        return [r["id"] for r in rows]
    t_uuid = uuid.UUID(str(ctx.user_id))
    rows = await conn.fetch(
        """
        SELECT DISTINCT batch_id
        FROM batch_trainers
        WHERE trainer_user_id = $1 AND (status IS NULL OR status = 'ACTIVE')
        """,
        t_uuid,
    )
    return [r["batch_id"] for r in rows]


async def _assert_student_in_trainer_batches(
    conn: Any, ctx: ScopeContext, student_id: uuid.UUID
) -> tuple[dict[str, Any], list[uuid.UUID]]:
    allowed_batches = await _get_trainer_batch_ids(conn, ctx)
    if not allowed_batches and ctx.role is not Role.SUPER_ADMIN:
        raise ScopeForbidden("No batches assigned to this trainer.")

    student = await conn.fetchrow(
        """
        SELECT u.id, u.name, u.email, u.institution_id, u.department_id,
               u.account_access_status,
               sp.roll_number, sp.is_hosteler, sp.current_semester,
               COALESCE(sp.batch_id, enr.batch_id) AS batch_id,
               b.name AS batch_name, b.code AS batch_code, b.semester AS batch_semester,
               enr.course_id, enr.payment_status::text AS payment_status
        FROM users u
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        LEFT JOIN LATERAL (
            SELECT e.batch_id, e.course_id, e.payment_status
            FROM enrollments e
            WHERE e.participant_user_id = u.id
            ORDER BY e.updated_at DESC NULLS LAST
            LIMIT 1
        ) enr ON TRUE
        LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
        WHERE u.id = $1 AND u.role = 'STUDENT' AND u.deleted_at IS NULL
        """,
        student_id,
    )
    if not student:
        raise NotFound("Student not found.")

    if ctx.role is not Role.SUPER_ADMIN:
        if not student["batch_id"] or student["batch_id"] not in allowed_batches:
            raise ScopeForbidden("Student does not belong to your assigned batches.")

    return dict(student), allowed_batches


async def _assert_evaluation_access(
    conn: Any, ctx: ScopeContext, evaluation_id: uuid.UUID
) -> dict[str, Any]:
    ev = await conn.fetchrow("SELECT * FROM eedi_evaluations WHERE id = $1", evaluation_id)
    if not ev:
        raise NotFound("Evaluation not found.")
    await _assert_student_in_trainer_batches(conn, ctx, ev["participant_user_id"])
    return dict(ev)


async def get_workspace_overview(
    ctx: ScopeContext,
    *,
    batch_id: str | None = None,
    semester: int | None = None,
    evaluation_status: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    async with get_pg_connection() as conn:
        allowed_batches = await _get_trainer_batch_ids(conn, ctx)
        if not allowed_batches:
            return {
                "batches": [],
                "students": [],
                "pagination": {"page": 1, "pageSize": page_size, "total": 0, "totalPages": 1},
            }

        target_batches = allowed_batches
        if batch_id and batch_id.lower() != "all":
            try:
                b_uuid = uuid.UUID(str(batch_id))
            except ValueError as exc:
                raise ValidationError("Invalid batchId") from exc
            if ctx.role is not Role.SUPER_ADMIN and b_uuid not in allowed_batches:
                raise ScopeForbidden("You are not assigned to this batch.")
            target_batches = [b_uuid]

        # Batch overview stats
        batch_rows = await conn.fetch(
            """
            WITH batch_students AS (
                SELECT DISTINCT ON (u.id)
                       u.id AS student_id,
                       COALESCE(sp.batch_id, e.batch_id) AS batch_id
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN enrollments e ON e.participant_user_id = u.id
                WHERE u.role = 'STUDENT' AND u.deleted_at IS NULL
                  AND COALESCE(sp.batch_id, e.batch_id) = ANY($1::uuid[])
            ),
            latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state, ev.eedi_score
                FROM eedi_evaluations ev
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            ),
            eval_param_counts AS (
                SELECT evaluation_id, COUNT(*) AS cnt
                FROM evaluation_parameter_scores
                GROUP BY evaluation_id
            )
            SELECT b.id, b.name, b.code, b.semester,
                   COUNT(bs.student_id) AS total_students,
                   COUNT(bs.student_id) FILTER (WHERE le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')) AS evaluated_count,
                   COUNT(bs.student_id) FILTER (WHERE le.evaluation_state = 'DRAFT') AS draft_count,
                   COUNT(bs.student_id) FILTER (WHERE le.evaluation_state = 'REVISION_REQUESTED') AS revision_requested_count,
                   COUNT(bs.student_id) FILTER (WHERE le.id IS NULL) AS pending_count,
                   ROUND(AVG(le.eedi_score) FILTER (WHERE le.eedi_score IS NOT NULL AND le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')), 2) AS avg_eedi,
                   ROUND(AVG(COALESCE(epc.cnt, 0)) / 102.0 * 100.0, 1) AS avg_coverage_pct
            FROM batches b
            LEFT JOIN batch_students bs ON bs.batch_id = b.id
            LEFT JOIN latest_eval le ON le.participant_user_id = bs.student_id
            LEFT JOIN eval_param_counts epc ON epc.evaluation_id = le.id
            WHERE b.id = ANY($1::uuid[]) AND b.deleted_at IS NULL
            GROUP BY b.id, b.name, b.code, b.semester
            ORDER BY b.semester, b.name
            """,
            allowed_batches,
        )

        # Student listing with search/filter/pagination
        conds = [
            "u.role = 'STUDENT'",
            "u.deleted_at IS NULL",
            "COALESCE(sp.batch_id, enr.batch_id) = ANY($1::uuid[])",
        ]
        params: list[Any] = [target_batches]

        if semester is not None:
            params.append(int(semester))
            conds.append(f"COALESCE(sp.current_semester, b.semester, 3) = ${len(params)}")

        if search and search.strip():
            params.append(f"%{search.strip()}%")
            conds.append(
                f"(u.name ILIKE ${len(params)} OR u.email ILIKE ${len(params)} OR COALESCE(sp.roll_number, '') ILIKE ${len(params)})"
            )

        status_filter_clause = ""
        if evaluation_status and evaluation_status.upper() != "ALL":
            st = evaluation_status.upper()
            if st == "PENDING":
                status_filter_clause = "AND le.id IS NULL"
            else:
                params.append(st)
                status_filter_clause = f"AND le.evaluation_state = ${len(params)}"

        where_sql = " AND ".join(conds)
        total = await conn.fetchval(
            f"""
            WITH latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state
                FROM eedi_evaluations ev
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            )
            SELECT COUNT(DISTINCT u.id)
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN LATERAL (
                SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
            ) enr ON TRUE
            LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
            LEFT JOIN latest_eval le ON le.participant_user_id = u.id
            WHERE {where_sql} {status_filter_clause}
            """,
            *params,
        ) or 0

        offset = (page - 1) * page_size
        params_paged = [*params, page_size, offset]
        rows = await conn.fetch(
            f"""
            WITH latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.version_number, ev.evaluation_state,
                       ev.is_locked, ev.eedi_score, ev.submitted_at, ev.updated_at
                FROM eedi_evaluations ev
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            )
            SELECT DISTINCT ON (u.id)
                   u.id, u.name, u.email, u.account_access_status,
                   sp.roll_number,
                   COALESCE(sp.batch_id, enr.batch_id) AS batch_id,
                   b.name AS batch_name, b.code AS batch_code,
                   COALESCE(sp.current_semester, b.semester, 3) AS semester,
                   enr.payment_status::text AS payment_status,
                   le.id AS latest_eval_id, le.version_number, le.evaluation_state,
                   le.is_locked, le.eedi_score, le.submitted_at,
                   (SELECT COUNT(*) FROM evaluation_parameter_scores eps WHERE eps.evaluation_id = le.id) AS eval_param_count,
                   (SELECT COUNT(*) FROM evaluation_parameter_scores eps WHERE eps.evaluation_id = le.id AND eps.score_source = 'AUTOMATIC') AS auto_count,
                   (SELECT COUNT(*) FROM evaluation_parameter_scores eps WHERE eps.evaluation_id = le.id AND eps.score_source = 'MANUAL') AS manual_count
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN LATERAL (
                SELECT e.batch_id, e.payment_status FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
            ) enr ON TRUE
            LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
            LEFT JOIN latest_eval le ON le.participant_user_id = u.id
            WHERE {where_sql} {status_filter_clause}
            ORDER BY u.id, sp.roll_number NULLS LAST, u.name
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params_paged,
        )

        students = []
        for r in rows:
            score_val = float(r["eedi_score"]) if r["eedi_score"] is not None else None
            ev_cnt = int(r["eval_param_count"] or 0)
            students.append({
                "id": str(r["id"]),
                "name": r["name"],
                "email": r["email"],
                "rollNumber": r["roll_number"],
                "batchId": str(r["batch_id"]) if r["batch_id"] else None,
                "batchName": r["batch_name"],
                "batchCode": r["batch_code"],
                "semester": int(r["semester"] or 3),
                "accountAccessStatus": r["account_access_status"] or "ACTIVE",
                "paymentStatus": r["payment_status"] or "PENDING",
                "latestEvaluationId": str(r["latest_eval_id"]) if r["latest_eval_id"] else None,
                "versionNumber": int(r["version_number"]) if r["version_number"] else None,
                "evaluationState": r["evaluation_state"] or "PENDING",
                "isLocked": bool(r["is_locked"]),
                "eediScore": score_val,
                "category": band_for(score_val),
                "coveragePct": round((ev_cnt / 102.0) * 100.0, 1),
                "evaluatedCount": ev_cnt,
                "automaticCount": int(r["auto_count"] or 0),
                "manualCount": int(r["manual_count"] or 0),
                "submittedAt": r["submitted_at"].isoformat() if r["submitted_at"] else None,
            })

        total_pages = max(1, (total + page_size - 1) // page_size)
        return {
            "batches": [
                {
                    "id": str(b["id"]),
                    "name": b["name"],
                    "code": b["code"],
                    "semester": int(b["semester"] or 3),
                    "totalStudents": int(b["total_students"] or 0),
                    "evaluatedCount": int(b["evaluated_count"] or 0),
                    "draftCount": int(b["draft_count"] or 0),
                    "revisionRequestedCount": int(b["revision_requested_count"] or 0),
                    "pendingCount": int(b["pending_count"] or 0),
                    "averageEedi": float(b["avg_eedi"]) if b["avg_eedi"] is not None else None,
                    "averageCoveragePct": float(b["avg_coverage_pct"] or 0.0),
                }
                for b in batch_rows
            ],
            "students": students,
            "pagination": {
                "page": page,
                "pageSize": page_size,
                "total": total,
                "totalPages": total_pages,
            },
        }


async def get_student_workspace(ctx: ScopeContext, student_id: str) -> dict[str, Any]:
    s_uuid = uuid.UUID(str(student_id))
    async with get_pg_connection() as conn:
        student, _ = await _assert_student_in_trainer_batches(conn, ctx, s_uuid)
        registry = await EediPerformanceService.get_registered_parameters(conn)
        semester = int(student.get("current_semester") or student.get("batch_semester") or 3)

        # Excel baseline (if present)
        excel_row = await conn.fetchrow(
            """
            SELECT source_sheet, roll_number, excel_fee_status, attendance_raw, attendance_out_of_10,
                   mid_sem_out_of_15, mid_sem_out_of_10, written_assessment_100,
                   soft_skill_notebook, cv_status, self_awareness, confidence_level, interpersonal_level,
                   team_work, innovation, problem_solving, grooming, presentation_total, trainer_feedback
            FROM student_excel_assessments
            WHERE user_id = $1 AND semester = $2
            ORDER BY updated_at DESC LIMIT 1
            """,
            s_uuid, semester,
        )

        # All evaluation versions for this student (immutable history)
        eval_rows = await conn.fetch(
            """
            SELECT ev.*, u_t.name AS trainer_name
            FROM eedi_evaluations ev
            LEFT JOIN users u_t ON u_t.id = ev.trainer_user_id
            WHERE ev.participant_user_id = $1
            ORDER BY ev.version_number DESC, ev.created_at DESC
            """,
            s_uuid,
        )
        active_eval = None
        for ev in eval_rows:
            if not ev["is_locked"] and ev["evaluation_state"] == "DRAFT":
                active_eval = dict(ev)
                break
        if active_eval is None and eval_rows:
            active_eval = dict(eval_rows[0])

        # Load parameter scores for active_eval
        eval_param_map: dict[str, dict[str, Any]] = {}
        if active_eval:
            ep_rows = await conn.fetch(
                """
                SELECT eps.*, u_e.name AS evaluator_name
                FROM evaluation_parameter_scores eps
                LEFT JOIN users u_e ON u_e.id = eps.entered_by
                WHERE eps.evaluation_id = $1
                """,
                active_eval["id"],
            )
            for ep in ep_rows:
                eval_param_map[ep["parameter_code"]] = dict(ep)

        # Load latest automatic ledger evidence per parameter
        ledger_rows = await conn.fetch(
            """
            SELECT DISTINCT ON (parameter_code)
                   parameter_code, raw_score, max_score, normalized_pct,
                   score_source, source_module, source_record_id, scored_at
            FROM eedi_score_ledger
            WHERE participant_user_id = $1 AND semester = $2
            ORDER BY parameter_code, scored_at DESC
            """,
            s_uuid, semester,
        )
        ledger_map = {r["parameter_code"]: dict(r) for r in ledger_rows}

        # Merge all 102 parameters across 8 pillars
        pillars_out: dict[str, dict[str, Any]] = {}
        auto_cnt = manual_cnt = excel_cnt = missing_cnt = 0

        for code, defn in registry.items():
            pil = defn["pillar"]
            if pil not in pillars_out:
                pillars_out[pil] = {
                    "pillar": pil,
                    "label": PILLAR_LABELS.get(pil, pil.replace("_", " ").title()),
                    "parameters": [],
                    "score": None,
                }
            ep = eval_param_map.get(code)
            led = ledger_map.get(code)

            if ep:
                src = str(ep.get("score_source") or "MANUAL").upper()
                val = float(ep["score"])
                updated_at = (ep.get("updated_at") or ep.get("created_at")).isoformat() if (ep.get("updated_at") or ep.get("created_at")) else None
                evaluator_name = ep.get("evaluator_name")
                src_mod = ep.get("source_module")
                src_rec = ep.get("source_record_id")
            elif led:
                src = str(led.get("score_source") or "AUTOMATIC").upper()
                val = float(led["raw_score"])
                updated_at = led["scored_at"].isoformat() if led.get("scored_at") else None
                evaluator_name = None
                src_mod = led.get("source_module")
                src_rec = led.get("source_record_id")
            else:
                src = "MISSING_EVIDENCE"
                val = None
                updated_at = None
                evaluator_name = None
                src_mod = None
                src_rec = None

            if src == "AUTOMATIC":
                auto_cnt += 1
            elif src == "MANUAL":
                manual_cnt += 1
            elif src == "EXCEL_IMPORT":
                excel_cnt += 1
            else:
                missing_cnt += 1

            is_eval_locked = bool(active_eval and active_eval.get("is_locked"))
            is_editable = (src != "AUTOMATIC") and (not is_eval_locked)

            pillars_out[pil]["parameters"].append({
                "code": code,
                "pillar": pil,
                "label": defn["label"],
                "description": defn["description"],
                "maxScore": int(defn["max_score"] or 5),
                "weight": float(defn["weight"] or 1.0),
                "score": val,
                "scoreSource": src,
                "isEditable": is_editable,
                "evaluatorName": evaluator_name,
                "sourceModule": src_mod,
                "sourceRecordId": src_rec,
                "updatedAt": updated_at,
                "automaticEvidence": (
                    {
                        "score": float(led["raw_score"]),
                        "sourceModule": led["source_module"],
                        "sourceRecordId": led["source_record_id"],
                        "scoredAt": led["scored_at"].isoformat() if led.get("scored_at") else None,
                    }
                    if led
                    else None
                ),
            })

        # Compute pillar scores from populated parameters only (never treat missing as 0)
        populated_scores = {
            p["code"]: p["score"]
            for pil in pillars_out.values()
            for p in pil["parameters"]
            if p["score"] is not None
        }
        p_scores, overall_calc, category_calc = EediPerformanceService.compute_pillar_and_overall(
            populated_scores, registry
        )
        for pil_code, pil_obj in pillars_out.items():
            pil_obj["score"] = p_scores.get(pil_code)

        # Build version history with deltas
        versions = []
        ordered_oldest = list(reversed(eval_rows))
        prev_score = None
        for ev in ordered_oldest:
            sc = float(ev["eedi_score"]) if ev["eedi_score"] is not None else None
            delta = round(sc - prev_score, 2) if (sc is not None and prev_score is not None) else None
            if sc is not None:
                prev_score = sc
            versions.append({
                "id": str(ev["id"]),
                "versionNumber": int(ev["version_number"] or 1),
                "evaluationState": ev["evaluation_state"] or ("LOCKED" if ev["status"] == "COMPLETED" else "DRAFT"),
                "isLocked": bool(ev["is_locked"]),
                "eediScore": sc,
                "category": band_for(sc),
                "deltaFromPrevious": delta,
                "trainerName": ev["trainer_name"],
                "trainerNotes": ev["trainer_notes"],
                "revisionReason": ev["revision_reason"],
                "parentEvaluationId": str(ev["parent_evaluation_id"]) if ev["parent_evaluation_id"] else None,
                "reusedFromEvaluationId": str(ev["reused_from_evaluation_id"]) if ev["reused_from_evaluation_id"] else None,
                "submittedAt": ev["submitted_at"].isoformat() if ev["submitted_at"] else None,
                "lockedAt": ev["locked_at"].isoformat() if ev["locked_at"] else None,
                "createdAt": ev["created_at"].isoformat() if ev["created_at"] else None,
            })
        versions.reverse()

        audit_rows = await conn.fetch(
            """
            SELECT l.id, l.parameter_code, l.old_score, l.new_score, l.score_source, l.reason, l.created_at,
                   u.name AS performed_by_name
            FROM evaluation_score_audit_logs l
            LEFT JOIN users u ON u.id = l.performed_by
            WHERE l.participant_user_id = $1
            ORDER BY l.created_at DESC
            LIMIT 30
            """,
            s_uuid,
        )

        evaluated_cnt = auto_cnt + manual_cnt + excel_cnt
        return {
            "student": {
                "id": str(student["id"]),
                "name": student["name"],
                "email": student["email"],
                "rollNumber": student["roll_number"],
                "batchId": str(student["batch_id"]) if student["batch_id"] else None,
                "batchName": student["batch_name"],
                "batchCode": student["batch_code"],
                "semester": semester,
                "courseId": str(student["course_id"]) if student["course_id"] else None,
                "isHosteler": bool(student["is_hosteler"]),
                "accountAccessStatus": student["account_access_status"] or "ACTIVE",
                "paymentStatus": student["payment_status"] or "PENDING",
            },
            "excelBaseline": (
                {k: (float(v) if hasattr(v, "quantize") else v) for k, v in dict(excel_row).items()}
                if excel_row
                else None
            ),
            "activeEvaluation": (
                {
                    "id": str(active_eval["id"]),
                    "versionNumber": int(active_eval["version_number"] or 1),
                    "evaluationState": active_eval["evaluation_state"],
                    "isLocked": bool(active_eval["is_locked"]),
                    "eediScore": float(active_eval["eedi_score"]) if active_eval["eedi_score"] is not None else overall_calc,
                    "category": band_for(float(active_eval["eedi_score"])) if active_eval["eedi_score"] is not None else category_calc,
                    "trainerNotes": active_eval["trainer_notes"],
                    "calculationVersion": active_eval["calculation_version"],
                    "reusedFromEvaluationId": str(active_eval["reused_from_evaluation_id"]) if active_eval["reused_from_evaluation_id"] else None,
                    "parentEvaluationId": str(active_eval["parent_evaluation_id"]) if active_eval["parent_evaluation_id"] else None,
                    "submittedAt": active_eval["submitted_at"].isoformat() if active_eval["submitted_at"] else None,
                    "lockedAt": active_eval["locked_at"].isoformat() if active_eval["locked_at"] else None,
                }
                if active_eval
                else None
            ),
            "overallScore": overall_calc,
            "overallCategory": category_calc,
            "coverage": {
                "totalParameters": len(registry),
                "evaluatedCount": evaluated_cnt,
                "automaticCount": auto_cnt,
                "manualCount": manual_cnt,
                "excelImportCount": excel_cnt,
                "missingEvidenceCount": missing_cnt,
                "coveragePct": round((evaluated_cnt / max(1, len(registry))) * 100.0, 1),
                "unsupportedModules": ["listening_audiobooks", "ebook_reading_comprehension"],
            },
            "pillars": list(pillars_out.values()),
            "versions": versions,
            "auditLogs": [
                {
                    "id": str(a["id"]),
                    "parameterCode": a["parameter_code"],
                    "oldScore": float(a["old_score"]) if a["old_score"] is not None else None,
                    "newScore": float(a["new_score"]),
                    "scoreSource": a["score_source"],
                    "reason": a["reason"],
                    "performedByName": a["performed_by_name"],
                    "createdAt": a["created_at"].isoformat() if a["created_at"] else None,
                }
                for a in audit_rows
            ],
        }


async def save_student_draft(
    ctx: ScopeContext,
    student_id: str,
    *,
    parameter_scores: dict[str, float],
    trainer_notes: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    s_uuid = uuid.UUID(str(student_id))
    t_uuid = uuid.UUID(str(ctx.user_id))
    async with get_pg_connection() as conn:
        student, _ = await _assert_student_in_trainer_batches(conn, ctx, s_uuid)
        semester = int(student.get("current_semester") or student.get("batch_semester") or 3)

        # Enforce read-only AUTOMATIC scores: reject manual edits to parameters backed by AUTOMATIC ledger
        if parameter_scores:
            auto_codes = await conn.fetch(
                """
                SELECT DISTINCT parameter_code
                FROM eedi_score_ledger
                WHERE participant_user_id = $1 AND semester = $2 AND score_source = 'AUTOMATIC'
                  AND parameter_code = ANY($3::text[])
                """,
                s_uuid, semester, list(parameter_scores.keys()),
            )
            if auto_codes:
                blocked = [r["parameter_code"] for r in auto_codes]
                raise BusinessRuleViolation(
                    f"Automatic EEDI parameters are read-only and cannot be overwritten manually: {', '.join(blocked)}"
                )

    return await EediPerformanceService.create_or_update_draft(
        participant_id=s_uuid,
        trainer_id=t_uuid,
        course_id=student.get("course_id"),
        semester=semester,
        manual_parameter_scores=parameter_scores,
        trainer_notes=trainer_notes,
        institution_id=student.get("institution_id"),
        department_id=student.get("department_id"),
        reason=reason or "trainer_workspace_draft",
    )


async def submit_workspace_evaluation(ctx: ScopeContext, evaluation_id: str) -> dict[str, Any]:
    e_uuid = uuid.UUID(str(evaluation_id))
    async with get_pg_connection() as conn:
        await _assert_evaluation_access(conn, ctx, e_uuid)
    return await EediPerformanceService.submit_and_lock_evaluation(
        evaluation_id=e_uuid,
        trainer_id=uuid.UUID(str(ctx.user_id)),
    )


async def request_workspace_revision(
    ctx: ScopeContext, evaluation_id: str, reason: str
) -> dict[str, Any]:
    if not reason or not reason.strip():
        raise ValidationError("A revision reason is required.")
    e_uuid = uuid.UUID(str(evaluation_id))
    async with get_pg_connection() as conn:
        await _assert_evaluation_access(conn, ctx, e_uuid)
    return await EediPerformanceService.request_revision(
        evaluation_id=e_uuid,
        trainer_id=uuid.UUID(str(ctx.user_id)),
        reason=reason.strip(),
    )


async def reuse_workspace_evaluation(ctx: ScopeContext, evaluation_id: str) -> dict[str, Any]:
    e_uuid = uuid.UUID(str(evaluation_id))
    async with get_pg_connection() as conn:
        await _assert_evaluation_access(conn, ctx, e_uuid)
    return await EediPerformanceService.reuse_evaluation_as_draft(
        source_evaluation_id=e_uuid,
        trainer_id=uuid.UUID(str(ctx.user_id)),
    )
