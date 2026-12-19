"""Phase H: Self-Only Student EEDI Performance Service."""
from __future__ import annotations

import uuid
from typing import Any

from app.authz.context import ScopeContext
from app.core.errors import NotFound
from app.db.postgres import get_pg_connection
from app.services.eedi_performance_service import EediPerformanceService
from app.services.scoring import PILLAR_CODES, PILLAR_LABELS, band_for


def _recommendation_text(code: str, label: str, pillar: str, score: float, max_score: int) -> str:
    pct = round((score / max(1, max_score)) * 100.0, 1)
    if pillar == "communication":
        return f"Practice structured speaking & written exercises targeting {label} ({code}: {pct}%)."
    if pillar == "technical":
        return f"Review core concepts and practice MCQ/MSQ assessments for {label} ({code}: {pct}%)."
    if pillar == "behaviour":
        return f"Improve consistency and participation in scheduled sessions for {label} ({code}: {pct}%)."
    if pillar == "career_readiness":
        return f"Use Resume Analyzer and career workshops to strengthen {label} ({code}: {pct}%)."
    if pillar == "confidence":
        return f"Complete Presentation Coach & speaking drills for {label} ({code}: {pct}%)."
    if pillar == "interview":
        return f"Schedule mock interview practice focusing on {label} ({code}: {pct}%)."
    if pillar == "leadership":
        return f"Participate in group activities and peer collaboration for {label} ({code}: {pct}%)."
    return f"Solve analytical and scenario-based exercises for {label} ({code}: {pct}%)."


async def get_student_own_eedi_performance(
    ctx: ScopeContext,
    semester: int | None = None,
) -> dict[str, Any]:
    """Returns EEDI performance strictly for the authenticated student (ctx.user_id)."""
    s_uuid = uuid.UUID(str(ctx.user_id))

    async with get_pg_connection() as conn:
        student = await conn.fetchrow(
            """
            SELECT u.id, u.name, u.email,
                   sp.roll_number, sp.current_semester,
                   b.name AS batch_name, b.code AS batch_code, b.semester AS batch_semester
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN batches b ON b.id = sp.batch_id
            WHERE u.id = $1 AND u.deleted_at IS NULL
            """,
            s_uuid,
        )
        if not student:
            raise NotFound("Student account not found.")

        registry = await EediPerformanceService.get_registered_parameters(conn)
        requested_semester = semester
        target_semester = int(semester) if semester is not None else int(student["current_semester"] or student["batch_semester"] or 3)
        semester = target_semester

        # Excel assessment baseline (if imported for this student; strictly filtered when ?semester= is explicitly requested)
        from app.repositories.excel_assessment_repo import (
            get_student_latest_excel_assessment,
            map_excel_to_eedi_parameters,
        )
        excel_baseline = await get_student_latest_excel_assessment(
            conn,
            s_uuid,
            preferred_semester=semester,
            strict_semester=(requested_semester is not None),
        )
        excel_param_map = map_excel_to_eedi_parameters(excel_baseline)

        # Only finalized/submitted/locked versions for this semester are visible to the student
        submitted_evals = await conn.fetch(
            """
            SELECT id, version_number, evaluation_state, is_locked, eedi_score,
                   trainer_notes, submitted_at, locked_at, created_at
            FROM eedi_evaluations
            WHERE participant_user_id = $1
              AND semester = $2
              AND evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')
            ORDER BY version_number DESC, submitted_at DESC NULLS LAST, created_at DESC
            """,
            s_uuid,
            semester,
        )

        latest_eval = dict(submitted_evals[0]) if submitted_evals else None
        prev_eval = dict(submitted_evals[1]) if len(submitted_evals) > 1 else None

        latest_params: dict[str, dict[str, Any]] = {}
        if latest_eval:
            ep_rows = await conn.fetch(
                """
                SELECT parameter_code, score, score_source, updated_at, created_at
                FROM evaluation_parameter_scores
                WHERE evaluation_id = $1
                """,
                latest_eval["id"],
            )
            for r in ep_rows:
                latest_params[r["parameter_code"]] = dict(r)

        prev_params: dict[str, float] = {}
        if prev_eval:
            pep_rows = await conn.fetch(
                "SELECT parameter_code, score FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                prev_eval["id"],
            )
            for r in pep_rows:
                prev_params[r["parameter_code"]] = float(r["score"])

        # Also read automatic ledger evidence (for live automatic scores even before next trainer lock)
        ledger_rows = await conn.fetch(
            """
            SELECT DISTINCT ON (parameter_code)
                   parameter_code, raw_score, score_source, scored_at
            FROM eedi_score_ledger
            WHERE participant_user_id = $1 AND semester = $2
            ORDER BY parameter_code,
                     CASE UPPER(score_source) WHEN 'MANUAL' THEN 1 WHEN 'AUTOMATIC' THEN 2 ELSE 3 END,
                     scored_at DESC
            """,
            s_uuid, semester,
        )
        ledger_map = {r["parameter_code"]: dict(r) for r in ledger_rows}

        pillars_out: dict[str, dict[str, Any]] = {
            p: {
                "pillar": p,
                "label": PILLAR_LABELS.get(p, p.replace("_", " ").title()),
                "score": None,
                "evaluatedCount": 0,
                "totalParameters": 0,
                "coveragePct": 0.0,
                "parameters": [],
            }
            for p in PILLAR_CODES
        }

        auto_cnt = manual_cnt = excel_cnt = missing_cnt = 0
        populated_scores: dict[str, float] = {}
        param_changes: list[dict[str, Any]] = []
        recommendations: list[dict[str, Any]] = []

        for code, defn in registry.items():
            pil = defn["pillar"]
            if pil not in pillars_out:
                pillars_out[pil] = {
                    "pillar": pil,
                    "label": PILLAR_LABELS.get(pil, pil.replace("_", " ").title()),
                    "score": None,
                    "evaluatedCount": 0,
                    "totalParameters": 0,
                    "coveragePct": 0.0,
                    "parameters": [],
                }
            pillars_out[pil]["totalParameters"] += 1

            ep = latest_params.get(code)
            led = ledger_map.get(code)
            if ep:
                src = str(ep.get("score_source") or "MANUAL").upper()
                val = float(ep["score"])
                ev_dt = (ep.get("updated_at") or ep.get("created_at")).isoformat() if (ep.get("updated_at") or ep.get("created_at")) else None
            elif led:
                src = str(led.get("score_source") or "AUTOMATIC").upper()
                val = float(led["raw_score"])
                ev_dt = led["scored_at"].isoformat() if led.get("scored_at") else None
            elif code in excel_param_map:
                src = "EXCEL_IMPORT"
                val, ev_dt = excel_param_map[code]
            else:
                src = "MISSING_EVIDENCE"
                val = None
                ev_dt = None

            max_sc = int(defn["max_score"] or 5)
            if val is not None:
                populated_scores[code] = val
                pillars_out[pil]["evaluatedCount"] += 1
                if code in prev_params:
                    diff = round(val - prev_params[code], 2)
                    if diff != 0:
                        param_changes.append({
                            "parameterCode": code,
                            "label": defn["label"],
                            "pillar": pil,
                            "previousScore": prev_params[code],
                            "currentScore": val,
                            "delta": diff,
                        })
                if (val / max(1, max_sc)) < 0.70:
                    recommendations.append({
                        "parameterCode": code,
                        "label": defn["label"],
                        "pillar": pil,
                        "pillarLabel": pillars_out[pil]["label"],
                        "currentScore": val,
                        "maxScore": max_sc,
                        "scoreSource": src,
                        "suggestion": _recommendation_text(code, defn["label"], pil, val, max_sc),
                    })

            if src == "AUTOMATIC":
                auto_cnt += 1
            elif src == "MANUAL":
                manual_cnt += 1
            elif src == "EXCEL_IMPORT":
                excel_cnt += 1
            else:
                missing_cnt += 1

            if latest_eval and (latest_eval.get("evaluation_state") in ("LOCKED", "REVISED")):
                param_status_label = "Evaluation Finalized"
            elif latest_eval and latest_eval.get("evaluation_state") == "SUBMITTED":
                param_status_label = "Evaluation Submitted"
            elif val is not None and src == "AUTOMATIC":
                param_status_label = "Evidence Available"
            elif val is None and code in ("BEH01", "BEH02", "BEH03", "BEH04", "BEH05", "INT01", "INT02", "INT03", "INT04"):
                param_status_label = "Awaiting Trainer Evaluation"
            elif val is None:
                param_status_label = "Not Evaluated"
            else:
                param_status_label = "Evidence Available"

            pillars_out[pil]["parameters"].append({
                "code": code,
                "label": defn["label"],
                "description": defn["description"],
                "score": val,
                "maxScore": max_sc,
                "scoreSource": src,
                "evaluatedAt": ev_dt,
                "evidenceAvailable": val is not None,
                "statusLabel": param_status_label,
            })

        p_scores, overall_calc, category_calc = EediPerformanceService.compute_pillar_and_overall(
            populated_scores, registry
        )
        for pil_code, pil_obj in pillars_out.items():
            pil_obj["score"] = p_scores.get(pil_code)
            tot_p = max(1, pil_obj["totalParameters"])
            pil_obj["coveragePct"] = round((pil_obj["evaluatedCount"] / tot_p) * 100.0, 1)

        # Fetch pillar scores per historical submitted version for progression
        eval_ids = [ev["id"] for ev in submitted_evals]
        hist_pillars: dict[uuid.UUID, dict[str, float]] = {}
        if eval_ids:
            hp_rows = await conn.fetch(
                "SELECT evaluation_id, pillar, score FROM evaluation_pillar_scores WHERE evaluation_id = ANY($1::uuid[])",
                eval_ids,
            )
            for hp in hp_rows:
                hist_pillars.setdefault(hp["evaluation_id"], {})[hp["pillar"]] = float(hp["score"])

        history = []
        prev_sc = None
        for ev in reversed(submitted_evals):
            sc = float(ev["eedi_score"]) if ev["eedi_score"] is not None else None
            delta = round(sc - prev_sc, 2) if (sc is not None and prev_sc is not None) else None
            if sc is not None:
                prev_sc = sc
            history.append({
                "versionNumber": int(ev["version_number"] or 1),
                "evaluationState": ev["evaluation_state"] or "LOCKED",
                "eediScore": sc,
                "category": band_for(sc),
                "deltaFromPrevious": delta,
                "trainerFeedback": ev["trainer_notes"],
                "submittedAt": ev["submitted_at"].isoformat() if ev["submitted_at"] else None,
                "pillarScores": hist_pillars.get(ev["id"], {}),
            })
        history.reverse()

        overall_score = (
            float(latest_eval["eedi_score"])
            if latest_eval and latest_eval["eedi_score"] is not None
            else overall_calc
        )
        prev_score = float(prev_eval["eedi_score"]) if prev_eval and prev_eval["eedi_score"] is not None else None
        overall_delta = (
            round(overall_score - prev_score, 2)
            if (overall_score is not None and prev_score is not None)
            else None
        )
        evaluated_cnt = auto_cnt + manual_cnt + excel_cnt
        recommendations.sort(key=lambda r: r["currentScore"] / max(1, r["maxScore"]))

        overall_status_label = "Not Evaluated"
        if latest_eval:
            st_state = latest_eval.get("evaluation_state") or "LOCKED"
            overall_status_label = "Evaluation Finalized" if st_state in ("LOCKED", "REVISED") else "Evaluation Submitted"
        elif evaluated_cnt > 0:
            overall_status_label = "Evidence Available"

        return {
            "student": {
                "name": student["name"],
                "email": student["email"],
                "rollNumber": student["roll_number"],
                "batchName": student["batch_name"] or student["batch_code"] or "—",
                "semester": semester,
            },
            "overall": {
                "score": overall_score,
                "category": band_for(overall_score),
                "statusLabel": overall_status_label,
                "previousScore": prev_score,
                "delta": overall_delta,
                "lastEvaluatedAt": latest_eval["submitted_at"].isoformat() if latest_eval and latest_eval["submitted_at"] else None,
                "coveragePct": round((evaluated_cnt / max(1, len(registry))) * 100.0, 1),
                "evaluatedCount": evaluated_cnt,
                "totalParameters": len(registry),
                "automaticCount": auto_cnt,
                "manualCount": manual_cnt,
                "excelImportCount": excel_cnt,
                "missingEvidenceCount": missing_cnt,
            },
            "trainerFeedback": (
                latest_eval["trainer_notes"]
                if latest_eval and latest_eval.get("trainer_notes")
                else (excel_baseline.get("trainer_feedback") if excel_baseline else None)
            ),
            "excelBaseline": excel_baseline,
            "pillars": list(pillars_out.values()),
            "history": history,
            "parameterChanges": param_changes,
            "recommendations": recommendations[:12],
        }
