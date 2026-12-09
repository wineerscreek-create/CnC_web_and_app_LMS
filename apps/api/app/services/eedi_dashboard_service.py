"""Phase G: Aggregated EEDI Performance Dashboard Service for Admin & Super Admin."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection
from app.services.eedi_performance_service import EediPerformanceService
from app.services.scoring import PILLAR_CODES, PILLAR_LABELS, band_for


def _parse_uuid(val: str | None, field: str) -> uuid.UUID | None:
    if not val or str(val).lower() == "all":
        return None
    try:
        return uuid.UUID(str(val))
    except ValueError as exc:
        raise ValidationError(f"Invalid {field}") from exc


def _resolve_institution_scope(ctx: ScopeContext, requested_institution_id: str | None) -> uuid.UUID | None:
    req_uuid = _parse_uuid(requested_institution_id, "institutionId")
    if ctx.role is Role.SUPER_ADMIN:
        return req_uuid
    if ctx.role is Role.ADMIN:
        if not ctx.college_id:
            raise ScopeForbidden("Admin account is not bound to an institution.")
        admin_inst = uuid.UUID(str(ctx.college_id))
        if req_uuid and req_uuid != admin_inst:
            raise ScopeForbidden("Cross-institution EEDI access is forbidden.")
        return admin_inst
    raise ScopeForbidden("Only Admin or Super Admin can access this dashboard.")


async def get_eedi_dashboard_overview(
    ctx: ScopeContext,
    *,
    institution_id: str | None = None,
    batch_id: str | None = None,
    semester: int | None = None,
    evaluation_status: str | None = None,
    search: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    scoped_inst = _resolve_institution_scope(ctx, institution_id)
    b_uuid = _parse_uuid(batch_id, "batchId")

    dt_from = None
    dt_to = None
    if date_from:
        dt_from = datetime.fromisoformat(date_from.replace("Z", "+00:00"))
    if date_to:
        dt_to = datetime.fromisoformat(date_to.replace("Z", "+00:00"))

    async with get_pg_connection() as conn:
        if b_uuid and scoped_inst:
            b_inst = await conn.fetchval("SELECT institution_id FROM batches WHERE id = $1", b_uuid)
            if not b_inst or b_inst != scoped_inst:
                raise ScopeForbidden("Batch does not belong to your institution.")

        # Build student scope filter
        s_conds = ["u.role = 'STUDENT'", "u.deleted_at IS NULL"]
        s_params: list[Any] = []
        if scoped_inst:
            s_params.append(scoped_inst)
            s_conds.append(f"u.institution_id = ${len(s_params)}")
        if b_uuid:
            s_params.append(b_uuid)
            s_conds.append(f"COALESCE(sp.batch_id, enr.batch_id) = ${len(s_params)}")
        if semester is not None:
            s_params.append(int(semester))
            s_conds.append(f"COALESCE(sp.current_semester, b.semester, 3) = ${len(s_params)}")

        eval_date_conds = []
        if dt_from:
            s_params.append(dt_from)
            eval_date_conds.append(f"COALESCE(ev.submitted_at, ev.updated_at) >= ${len(s_params)}")
        if dt_to:
            s_params.append(dt_to)
            eval_date_conds.append(f"COALESCE(ev.submitted_at, ev.updated_at) <= ${len(s_params)}")
        eval_date_sql = ("WHERE " + " AND ".join(eval_date_conds)) if eval_date_conds else ""

        s_where = " AND ".join(s_conds)

        # 1. Aggregated summary + score source counts
        summary_row = await conn.fetchrow(
            f"""
            WITH scoped_students AS (
                SELECT DISTINCT ON (u.id)
                       u.id AS student_id,
                       COALESCE(sp.batch_id, enr.batch_id) AS batch_id,
                       COALESCE(sp.current_semester, b.semester, 3) AS semester
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN LATERAL (
                    SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
                ) enr ON TRUE
                LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
                WHERE {s_where}
            ),
            latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state, ev.eedi_score
                FROM eedi_evaluations ev
                {eval_date_sql}
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            ),
            eval_cov AS (
                SELECT evaluation_id, COUNT(*) AS cnt,
                       COUNT(*) FILTER (WHERE score_source = 'AUTOMATIC') AS auto_cnt,
                       COUNT(*) FILTER (WHERE score_source = 'MANUAL') AS man_cnt,
                       COUNT(*) FILTER (WHERE score_source = 'EXCEL_IMPORT') AS exc_cnt
                FROM evaluation_parameter_scores
                GROUP BY evaluation_id
            )
            SELECT
                COUNT(ss.student_id) AS total_students,
                COUNT(ss.student_id) FILTER (WHERE le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')) AS evaluated_students,
                COUNT(ss.student_id) FILTER (WHERE le.evaluation_state = 'DRAFT') AS draft_evaluations,
                COUNT(ss.student_id) FILTER (WHERE le.evaluation_state = 'REVISION_REQUESTED') AS revision_requested_evaluations,
                COUNT(ss.student_id) FILTER (WHERE le.id IS NULL) AS pending_evaluations,
                ROUND(AVG(le.eedi_score) FILTER (WHERE le.eedi_score IS NOT NULL AND le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')), 2) AS avg_eedi,
                ROUND(AVG(COALESCE(ec.cnt, 0)) / 102.0 * 100.0, 1) AS avg_coverage_pct,
                COALESCE(SUM(ec.auto_cnt), 0) AS total_auto_params,
                COALESCE(SUM(ec.man_cnt), 0) AS total_manual_params,
                COALESCE(SUM(ec.exc_cnt), 0) AS total_excel_params
            FROM scoped_students ss
            LEFT JOIN latest_eval le ON le.participant_user_id = ss.student_id
            LEFT JOIN eval_cov ec ON ec.evaluation_id = le.id
            """,
            *s_params,
        )

        # 2. Eight-pillar distribution
        pil_rows = await conn.fetch(
            f"""
            WITH scoped_students AS (
                SELECT DISTINCT ON (u.id) u.id AS student_id
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN LATERAL (
                    SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
                ) enr ON TRUE
                LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
                WHERE {s_where}
            ),
            latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id) ev.id, ev.participant_user_id, ev.evaluation_state
                FROM eedi_evaluations ev
                {eval_date_sql}
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            )
            SELECT eps.pillar, ROUND(AVG(eps.score), 2) AS avg_score, COUNT(*) AS cnt
            FROM scoped_students ss
            JOIN latest_eval le ON le.participant_user_id = ss.student_id
              AND le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')
            JOIN evaluation_pillar_scores eps ON eps.evaluation_id = le.id
            GROUP BY eps.pillar
            """,
            *s_params,
        )
        pil_map = {r["pillar"]: r for r in pil_rows}
        pillar_distribution = [
            {
                "pillar": p,
                "label": PILLAR_LABELS.get(p, p.replace("_", " ").title()),
                "averageScore": float(pil_map[p]["avg_score"]) if p in pil_map and pil_map[p]["avg_score"] is not None else None,
                "evaluatedCount": int(pil_map[p]["cnt"]) if p in pil_map else 0,
            }
            for p in PILLAR_CODES
        ]

        # 3. Batch-wise comparison
        batch_rows = await conn.fetch(
            f"""
            WITH scoped_students AS (
                SELECT DISTINCT ON (u.id)
                       u.id AS student_id,
                       COALESCE(sp.batch_id, enr.batch_id) AS batch_id
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN LATERAL (
                    SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
                ) enr ON TRUE
                LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
                WHERE {s_where}
            ),
            latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state, ev.eedi_score
                FROM eedi_evaluations ev
                {eval_date_sql}
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            ),
            eval_cov AS (
                SELECT evaluation_id, COUNT(*) AS cnt FROM evaluation_parameter_scores GROUP BY evaluation_id
            )
            SELECT b.id, b.name, b.code, b.semester,
                   COUNT(ss.student_id) AS total_students,
                   COUNT(ss.student_id) FILTER (WHERE le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')) AS evaluated_count,
                   COUNT(ss.student_id) FILTER (WHERE le.evaluation_state = 'DRAFT') AS draft_count,
                   COUNT(ss.student_id) FILTER (WHERE le.evaluation_state = 'REVISION_REQUESTED') AS revision_requested_count,
                   COUNT(ss.student_id) FILTER (WHERE le.id IS NULL) AS pending_count,
                   ROUND(AVG(le.eedi_score) FILTER (WHERE le.eedi_score IS NOT NULL AND le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')), 2) AS avg_eedi,
                   ROUND(AVG(COALESCE(ec.cnt, 0)) / 102.0 * 100.0, 1) AS avg_coverage_pct
            FROM scoped_students ss
            JOIN batches b ON b.id = ss.batch_id
            LEFT JOIN latest_eval le ON le.participant_user_id = ss.student_id
            LEFT JOIN eval_cov ec ON ec.evaluation_id = le.id
            GROUP BY b.id, b.name, b.code, b.semester
            ORDER BY b.semester, b.name
            """,
            *s_params,
        )

        # 4. Semester-wise comparison
        sem_rows = await conn.fetch(
            f"""
            WITH scoped_students AS (
                SELECT DISTINCT ON (u.id)
                       u.id AS student_id,
                       COALESCE(sp.current_semester, b.semester, 3) AS semester
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN LATERAL (
                    SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
                ) enr ON TRUE
                LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
                WHERE {s_where}
            ),
            latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state, ev.eedi_score
                FROM eedi_evaluations ev
                {eval_date_sql}
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            ),
            eval_cov AS (
                SELECT evaluation_id, COUNT(*) AS cnt FROM evaluation_parameter_scores GROUP BY evaluation_id
            )
            SELECT ss.semester,
                   COUNT(ss.student_id) AS total_students,
                   COUNT(ss.student_id) FILTER (WHERE le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')) AS evaluated_count,
                   ROUND(AVG(le.eedi_score) FILTER (WHERE le.eedi_score IS NOT NULL AND le.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')), 2) AS avg_eedi,
                   ROUND(AVG(COALESCE(ec.cnt, 0)) / 102.0 * 100.0, 1) AS avg_coverage_pct
            FROM scoped_students ss
            LEFT JOIN latest_eval le ON le.participant_user_id = ss.student_id
            LEFT JOIN eval_cov ec ON ec.evaluation_id = le.id
            GROUP BY ss.semester
            ORDER BY ss.semester
            """,
            *s_params,
        )

        # 5. Trainer-wise evaluation completion (scoped)
        t_conds = ["u.role = 'TRAINER'", "u.deleted_at IS NULL"]
        t_params: list[Any] = []
        if scoped_inst:
            t_params.append(scoped_inst)
            t_conds.append(f"u.institution_id = ${len(t_params)}")
        trainer_rows = await conn.fetch(
            f"""
            SELECT u.id, u.name, u.email,
                   COUNT(DISTINCT bt.batch_id) AS assigned_batches,
                   COUNT(DISTINCT ev.id) FILTER (WHERE ev.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')) AS completed_evals,
                   COUNT(DISTINCT ev.id) FILTER (WHERE ev.evaluation_state = 'DRAFT') AS draft_evals,
                   COUNT(DISTINCT ev.id) FILTER (WHERE ev.evaluation_state = 'REVISION_REQUESTED') AS revision_evals
            FROM users u
            LEFT JOIN batch_trainers bt ON bt.trainer_user_id = u.id
            LEFT JOIN eedi_evaluations ev ON ev.trainer_user_id = u.id
            WHERE {' AND '.join(t_conds)}
            GROUP BY u.id, u.name, u.email
            ORDER BY completed_evals DESC, u.name
            LIMIT 30
            """,
            *t_params,
        )

        # 6. Historical trends (monthly)
        trend_conds = ["ev.eedi_score IS NOT NULL", "ev.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')"]
        trend_params: list[Any] = []
        if scoped_inst:
            trend_params.append(scoped_inst)
            trend_conds.append(f"ev.institution_id = ${len(trend_params)}")
        if semester is not None:
            trend_params.append(int(semester))
            trend_conds.append(f"ev.semester = ${len(trend_params)}")
        trend_rows = await conn.fetch(
            f"""
            SELECT TO_CHAR(DATE_TRUNC('month', COALESCE(ev.submitted_at, ev.created_at)), 'YYYY-MM') AS period,
                   COUNT(*) AS evaluations_count,
                   ROUND(AVG(ev.eedi_score), 2) AS avg_eedi
            FROM eedi_evaluations ev
            WHERE {' AND '.join(trend_conds)}
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT 12
            """,
            *trend_params,
        )

        # 7. Sync failures (Super Admin only)
        sync_summary = None
        if ctx.role is Role.SUPER_ADMIN:
            sync_counts = await conn.fetchrow(
                """
                SELECT COUNT(*) FILTER (WHERE status = 'SUCCEEDED') AS succeeded_count,
                       COUNT(*) FILTER (WHERE status = 'FAILED') AS failed_count
                FROM eedi_sync_events
                """
            )
            failed_rows = await conn.fetch(
                """
                SELECT se.id, se.source_module, se.source_record_id, se.participant_user_id,
                       se.attempt_count, se.last_error, se.updated_at, u.name AS student_name
                FROM eedi_sync_events se
                LEFT JOIN users u ON u.id = se.participant_user_id
                WHERE se.status = 'FAILED'
                ORDER BY se.updated_at DESC
                LIMIT 20
                """
            )
            sync_summary = {
                "succeededCount": int(sync_counts["succeeded_count"] or 0),
                "failedCount": int(sync_counts["failed_count"] or 0),
                "recentFailures": [
                    {
                        "id": str(f["id"]),
                        "sourceModule": f["source_module"],
                        "sourceRecordId": f["source_record_id"],
                        "studentId": str(f["participant_user_id"]),
                        "studentName": f["student_name"],
                        "attemptCount": int(f["attempt_count"] or 1),
                        "lastError": f["last_error"],
                        "updatedAt": f["updated_at"].isoformat() if f["updated_at"] else None,
                    }
                    for f in failed_rows
                ],
            }

        # 8. Paginated Student Table
        st_conds = list(s_conds)
        st_params = list(s_params)
        if search and search.strip():
            st_params.append(f"%{search.strip()}%")
            st_conds.append(
                f"(u.name ILIKE ${len(st_params)} OR u.email ILIKE ${len(st_params)} OR COALESCE(sp.roll_number, '') ILIKE ${len(st_params)})"
            )
        st_filter = ""
        if evaluation_status and evaluation_status.upper() != "ALL":
            st_u = evaluation_status.upper()
            if st_u == "PENDING":
                st_filter = "AND le.id IS NULL"
            else:
                st_params.append(st_u)
                st_filter = f"AND le.evaluation_state = ${len(st_params)}"

        st_where = " AND ".join(st_conds)
        total_students_filtered = await conn.fetchval(
            f"""
            WITH latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.evaluation_state
                FROM eedi_evaluations ev
                {eval_date_sql}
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
            WHERE {st_where} {st_filter}
            """,
            *st_params,
        ) or 0

        offset = (page - 1) * page_size
        st_paged = [*st_params, page_size, offset]
        student_rows = await conn.fetch(
            f"""
            WITH latest_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.version_number, ev.evaluation_state,
                       ev.eedi_score, ev.submitted_at, ev.updated_at
                FROM eedi_evaluations ev
                {eval_date_sql}
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.updated_at DESC
            )
            SELECT DISTINCT ON (u.id)
                   u.id, u.name, u.email, sp.roll_number,
                   b.name AS batch_name, b.code AS batch_code,
                   COALESCE(sp.current_semester, b.semester, 3) AS semester,
                   le.id AS eval_id, le.version_number, le.evaluation_state,
                   le.eedi_score, le.submitted_at,
                   (SELECT COUNT(*) FROM evaluation_parameter_scores eps WHERE eps.evaluation_id = le.id) AS eval_cnt
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN LATERAL (
                SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
            ) enr ON TRUE
            LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
            LEFT JOIN latest_eval le ON le.participant_user_id = u.id
            WHERE {st_where} {st_filter}
            ORDER BY u.id, sp.roll_number NULLS LAST, u.name
            LIMIT ${len(st_params) + 1} OFFSET ${len(st_params) + 2}
            """,
            *st_paged,
        )

        avg_eedi_val = float(summary_row["avg_eedi"]) if summary_row and summary_row["avg_eedi"] is not None else None
        tot_st = int(summary_row["total_students"] or 0)
        ev_st = int(summary_row["evaluated_students"] or 0)
        return {
            "summary": {
                "totalStudents": tot_st,
                "evaluatedStudents": ev_st,
                "pendingEvaluations": int(summary_row["pending_evaluations"] or 0),
                "draftEvaluations": int(summary_row["draft_evaluations"] or 0),
                "revisionRequestedEvaluations": int(summary_row["revision_requested_evaluations"] or 0),
                "averageEedi": avg_eedi_val,
                "category": band_for(avg_eedi_val),
                "averageCoveragePct": float(summary_row["avg_coverage_pct"] or 0.0),
                "globalCompletionRate": round((ev_st / max(1, tot_st)) * 100.0, 1),
            },
            "scoreSourceDistribution": {
                "automatic": int(summary_row["total_auto_params"] or 0),
                "manual": int(summary_row["total_manual_params"] or 0),
                "excelImport": int(summary_row["total_excel_params"] or 0),
            },
            "pillarDistribution": pillar_distribution,
            "batchComparison": [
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
            "semesterComparison": [
                {
                    "semester": int(s["semester"]),
                    "totalStudents": int(s["total_students"] or 0),
                    "evaluatedCount": int(s["evaluated_count"] or 0),
                    "averageEedi": float(s["avg_eedi"]) if s["avg_eedi"] is not None else None,
                    "averageCoveragePct": float(s["avg_coverage_pct"] or 0.0),
                }
                for s in sem_rows
            ],
            "trainerCompletion": [
                {
                    "trainerId": str(t["id"]),
                    "trainerName": t["name"],
                    "trainerEmail": t["email"],
                    "assignedBatches": int(t["assigned_batches"] or 0),
                    "completedEvaluations": int(t["completed_evals"] or 0),
                    "draftEvaluations": int(t["draft_evals"] or 0),
                    "revisionRequestedEvaluations": int(t["revision_evals"] or 0),
                }
                for t in trainer_rows
            ],
            "historicalTrends": [
                {
                    "period": tr["period"],
                    "evaluationsCount": int(tr["evaluations_count"] or 0),
                    "averageEedi": float(tr["avg_eedi"]) if tr["avg_eedi"] is not None else None,
                }
                for tr in reversed(trend_rows)
            ],
            "syncStatus": sync_summary,
            "students": [
                {
                    "id": str(s["id"]),
                    "name": s["name"],
                    "email": s["email"],
                    "rollNumber": s["roll_number"],
                    "batchName": s["batch_name"] or s["batch_code"] or "—",
                    "semester": int(s["semester"] or 3),
                    "evaluationState": s["evaluation_state"] or "PENDING",
                    "versionNumber": int(s["version_number"]) if s["version_number"] else None,
                    "eediScore": float(s["eedi_score"]) if s["eedi_score"] is not None else None,
                    "category": band_for(float(s["eedi_score"])) if s["eedi_score"] is not None else "No data",
                    "coveragePct": round((int(s["eval_cnt"] or 0) / 102.0) * 100.0, 1),
                    "submittedAt": s["submitted_at"].isoformat() if s["submitted_at"] else None,
                }
                for s in student_rows
            ],
            "pagination": {
                "page": page,
                "pageSize": page_size,
                "total": total_students_filtered,
                "totalPages": max(1, (total_students_filtered + page_size - 1) // page_size),
            },
        }


async def get_eedi_student_detail(ctx: ScopeContext, student_id: str) -> dict[str, Any]:
    """Read-only student-level EEDI analysis strictly isolated by institution for Admin."""
    scoped_inst = _resolve_institution_scope(ctx, None)
    s_uuid = _parse_uuid(student_id, "studentId")
    if not s_uuid:
        raise ValidationError("Invalid studentId")

    async with get_pg_connection() as conn:
        student = await conn.fetchrow(
            """
            SELECT u.id, u.name, u.email, u.institution_id, u.department_id,
                   sp.roll_number, sp.current_semester,
                   b.name AS batch_name, b.code AS batch_code, b.semester AS batch_semester,
                   i.name AS institution_name
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN batches b ON b.id = sp.batch_id
            LEFT JOIN institutions i ON i.id = u.institution_id
            WHERE u.id = $1 AND u.role = 'STUDENT' AND u.deleted_at IS NULL
            """,
            s_uuid,
        )
        if not student:
            raise NotFound("Student not found.")
        if scoped_inst and student["institution_id"] != scoped_inst:
            raise ScopeForbidden("Student belongs to another institution.")

        registry = await EediPerformanceService.get_registered_parameters(conn)
        semester = int(student["current_semester"] or student["batch_semester"] or 3)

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
        latest_eval = dict(eval_rows[0]) if eval_rows else None

        ep_map: dict[str, dict[str, Any]] = {}
        if latest_eval:
            ep_rows = await conn.fetch(
                "SELECT * FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                latest_eval["id"],
            )
            for r in ep_rows:
                ep_map[r["parameter_code"]] = dict(r)

        ledger_rows = await conn.fetch(
            """
            SELECT DISTINCT ON (parameter_code)
                   parameter_code, raw_score, score_source, source_module, scored_at
            FROM eedi_score_ledger
            WHERE participant_user_id = $1 AND semester = $2
            ORDER BY parameter_code, scored_at DESC
            """,
            s_uuid, semester,
        )
        ledger_map = {r["parameter_code"]: dict(r) for r in ledger_rows}

        pillars_out: dict[str, dict[str, Any]] = {}
        auto_cnt = manual_cnt = excel_cnt = missing_cnt = 0
        populated_scores: dict[str, float] = {}

        for code, defn in registry.items():
            pil = defn["pillar"]
            if pil not in pillars_out:
                pillars_out[pil] = {
                    "pillar": pil,
                    "label": PILLAR_LABELS.get(pil, pil.replace("_", " ").title()),
                    "score": None,
                    "parameters": [],
                }
            ep = ep_map.get(code)
            led = ledger_map.get(code)
            if ep:
                src = str(ep.get("score_source") or "MANUAL").upper()
                val = float(ep["score"])
            elif led:
                src = str(led.get("score_source") or "AUTOMATIC").upper()
                val = float(led["raw_score"])
            else:
                src = "MISSING_EVIDENCE"
                val = None

            if val is not None:
                populated_scores[code] = val
            if src == "AUTOMATIC":
                auto_cnt += 1
            elif src == "MANUAL":
                manual_cnt += 1
            elif src == "EXCEL_IMPORT":
                excel_cnt += 1
            else:
                missing_cnt += 1

            pillars_out[pil]["parameters"].append({
                "code": code,
                "label": defn["label"],
                "maxScore": int(defn["max_score"] or 5),
                "weight": float(defn["weight"] or 1.0),
                "score": val,
                "scoreSource": src,
            })

        p_scores, overall_calc, category_calc = EediPerformanceService.compute_pillar_and_overall(
            populated_scores, registry
        )
        for pil_code, pil_obj in pillars_out.items():
            pil_obj["score"] = p_scores.get(pil_code)

        versions = []
        prev_sc = None
        for ev in reversed(eval_rows):
            sc = float(ev["eedi_score"]) if ev["eedi_score"] is not None else None
            delta = round(sc - prev_sc, 2) if (sc is not None and prev_sc is not None) else None
            if sc is not None:
                prev_sc = sc
            versions.append({
                "id": str(ev["id"]),
                "versionNumber": int(ev["version_number"] or 1),
                "evaluationState": ev["evaluation_state"] or "DRAFT",
                "eediScore": sc,
                "category": band_for(sc),
                "deltaFromPrevious": delta,
                "trainerName": ev["trainer_name"],
                "trainerNotes": ev["trainer_notes"],
                "submittedAt": ev["submitted_at"].isoformat() if ev["submitted_at"] else None,
            })
        versions.reverse()

        evaluated_cnt = auto_cnt + manual_cnt + excel_cnt
        return {
            "student": {
                "id": str(student["id"]),
                "name": student["name"],
                "email": student["email"],
                "rollNumber": student["roll_number"],
                "institutionName": student["institution_name"],
                "batchName": student["batch_name"] or student["batch_code"] or "—",
                "semester": semester,
            },
            "overallScore": float(latest_eval["eedi_score"]) if latest_eval and latest_eval["eedi_score"] is not None else overall_calc,
            "overallCategory": band_for(float(latest_eval["eedi_score"])) if latest_eval and latest_eval["eedi_score"] is not None else category_calc,
            "trainerFeedback": latest_eval["trainer_notes"] if latest_eval else None,
            "coverage": {
                "totalParameters": len(registry),
                "evaluatedCount": evaluated_cnt,
                "automaticCount": auto_cnt,
                "manualCount": manual_cnt,
                "excelImportCount": excel_cnt,
                "missingEvidenceCount": missing_cnt,
                "coveragePct": round((evaluated_cnt / max(1, len(registry))) * 100.0, 1),
            },
            "pillars": list(pillars_out.values()),
            "versions": versions,
        }
