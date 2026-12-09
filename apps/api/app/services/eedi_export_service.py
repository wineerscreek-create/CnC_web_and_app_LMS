"""Phase I: Centralized EEDI PDF & Excel Export Service."""
from __future__ import annotations

import io
import re
import uuid
from datetime import datetime
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection
from app.services.eedi_performance_service import EediPerformanceService
from app.services.scoring import PILLAR_CODES, PILLAR_LABELS, band_for
from app.services.student_eedi_service import _recommendation_text
from app.services.trainer_evaluation_workspace import (
    _assert_student_in_trainer_batches,
    _get_trainer_batch_ids,
)

OFFICIAL_STATES = ("LOCKED", "SUBMITTED", "REVISED")


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "report").strip())
    return cleaned.strip("_") or "eedi_report"


async def build_official_student_report_data(
    ctx: ScopeContext,
    student_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Builds authoritative official-only (non-DRAFT) student EEDI report data."""
    if ctx.role is Role.STUDENT:
        target_uuid = uuid.UUID(str(ctx.user_id))
    else:
        if not student_id:
            raise ValidationError("studentId is required")
        target_uuid = student_id

    async with get_pg_connection() as conn:
        if ctx.role is Role.TRAINER:
            await _assert_student_in_trainer_batches(conn, ctx, target_uuid)
        elif ctx.role is Role.ADMIN:
            inst = await conn.fetchval(
                "SELECT institution_id FROM users WHERE id = $1 AND role = 'STUDENT' AND deleted_at IS NULL",
                target_uuid,
            )
            if not inst or not ctx.college_id or inst != uuid.UUID(str(ctx.college_id)):
                raise ScopeForbidden("Student belongs to another institution.")

        student = await conn.fetchrow(
            """
            SELECT u.id, u.name, u.email,
                   sp.roll_number, sp.current_semester,
                   b.name AS batch_name, b.code AS batch_code, b.semester AS batch_semester,
                   i.name AS institution_name
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN batches b ON b.id = sp.batch_id
            LEFT JOIN institutions i ON i.id = u.institution_id
            WHERE u.id = $1 AND u.deleted_at IS NULL
            """,
            target_uuid,
        )
        if not student:
            raise NotFound("Student not found.")

        registry = await EediPerformanceService.get_registered_parameters(conn)
        semester = int(student["current_semester"] or student["batch_semester"] or 3)

        # Exclude DRAFTs from official reports
        official_evals = await conn.fetch(
            """
            SELECT ev.id, ev.version_number, ev.evaluation_state, ev.eedi_score,
                   ev.trainer_notes, ev.calculation_version, ev.submitted_at, ev.locked_at,
                   u_t.name AS trainer_name
            FROM eedi_evaluations ev
            LEFT JOIN users u_t ON u_t.id = ev.trainer_user_id
            WHERE ev.participant_user_id = $1
              AND ev.evaluation_state = ANY($2::text[])
            ORDER BY ev.version_number DESC, ev.submitted_at DESC NULLS LAST
            """,
            target_uuid,
            list(OFFICIAL_STATES),
        )

        latest_eval = dict(official_evals[0]) if official_evals else None
        prev_eval = dict(official_evals[1]) if len(official_evals) > 1 else None

        ep_map: dict[str, dict[str, Any]] = {}
        if latest_eval:
            ep_rows = await conn.fetch(
                "SELECT parameter_code, score, score_source, updated_at, created_at FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                latest_eval["id"],
            )
            for r in ep_rows:
                ep_map[r["parameter_code"]] = dict(r)

        ledger_rows = await conn.fetch(
            """
            SELECT DISTINCT ON (parameter_code)
                   parameter_code, raw_score, score_source, scored_at
            FROM eedi_score_ledger
            WHERE participant_user_id = $1 AND semester = $2
            ORDER BY parameter_code, scored_at DESC
            """,
            target_uuid,
            semester,
        )
        ledger_map = {r["parameter_code"]: dict(r) for r in ledger_rows}

        all_pillars = list(dict.fromkeys([*PILLAR_CODES, "interview"]))
        pillars_out: dict[str, dict[str, Any]] = {
            p: {
                "pillar": p,
                "label": PILLAR_LABELS.get(p, p.replace("_", " ").title()),
                "score": None,
                "evaluatedCount": 0,
                "totalParameters": 0,
                "parameters": [],
            }
            for p in all_pillars
        }

        auto_cnt = manual_cnt = excel_cnt = missing_cnt = 0
        populated_scores: dict[str, float] = {}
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
                    "parameters": [],
                }
            pillars_out[pil]["totalParameters"] += 1
            ep = ep_map.get(code)
            led = ledger_map.get(code)

            if ep:
                src = str(ep.get("score_source") or "MANUAL").upper()
                val = float(ep["score"])
                ev_dt = (ep.get("updated_at") or ep.get("created_at")).isoformat() if (ep.get("updated_at") or ep.get("created_at")) else None
            elif led:
                src = str(led.get("score_source") or "AUTOMATIC").upper()
                val = float(led["raw_score"])
                ev_dt = led["scored_at"].isoformat() if led.get("scored_at") else None
            else:
                src = "MISSING_EVIDENCE"
                val = None
                ev_dt = None

            max_sc = int(defn["max_score"] or 5)
            if val is not None:
                populated_scores[code] = val
                pillars_out[pil]["evaluatedCount"] += 1
                if (val / max(1, max_sc)) < 0.70:
                    recommendations.append({
                        "parameterCode": code,
                        "label": defn["label"],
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

            pillars_out[pil]["parameters"].append({
                "code": code,
                "pillar": pil,
                "pillarLabel": pillars_out[pil]["label"],
                "label": defn["label"],
                "maxScore": max_sc,
                "weight": float(defn["weight"] or 1.0),
                "score": val,
                "scoreSource": src,
                "evaluatedAt": ev_dt,
            })

        p_scores, overall_calc, _ = EediPerformanceService.compute_pillar_and_overall(
            populated_scores, registry
        )
        for pil_code, pil_obj in pillars_out.items():
            pil_obj["score"] = p_scores.get(pil_code)

        overall_score = (
            float(latest_eval["eedi_score"])
            if latest_eval and latest_eval["eedi_score"] is not None
            else overall_calc
        )
        prev_score = float(prev_eval["eedi_score"]) if prev_eval and prev_eval["eedi_score"] is not None else None
        evaluated_cnt = auto_cnt + manual_cnt + excel_cnt
        recommendations.sort(key=lambda r: r["currentScore"] / max(1, r["maxScore"]))

        history = []
        p_prev = None
        for ev in reversed(official_evals):
            sc = float(ev["eedi_score"]) if ev["eedi_score"] is not None else None
            delta = round(sc - p_prev, 2) if (sc is not None and p_prev is not None) else None
            if sc is not None:
                p_prev = sc
            history.append({
                "versionNumber": int(ev["version_number"] or 1),
                "evaluationState": ev["evaluation_state"],
                "eediScore": sc,
                "category": band_for(sc),
                "delta": delta,
                "trainerName": ev["trainer_name"],
                "trainerFeedback": ev["trainer_notes"],
                "calculationVersion": ev["calculation_version"] or "eedi-v1",
                "submittedAt": ev["submitted_at"].isoformat() if ev["submitted_at"] else None,
            })
        history.reverse()

        return {
            "student": {
                "id": str(student["id"]),
                "name": student["name"],
                "email": student["email"],
                "rollNumber": student["roll_number"] or "N/A",
                "institutionName": student["institution_name"] or "Winners Creek",
                "batchName": student["batch_name"] or student["batch_code"] or "N/A",
                "semester": semester,
            },
            "overall": {
                "score": overall_score,
                "category": band_for(overall_score),
                "previousScore": prev_score,
                "calculationVersion": (latest_eval["calculation_version"] if latest_eval else None) or "eedi-v1",
                "lastEvaluatedAt": latest_eval["submitted_at"].isoformat() if latest_eval and latest_eval["submitted_at"] else None,
                "coveragePct": round((evaluated_cnt / max(1, len(registry))) * 100.0, 1),
                "evaluatedCount": evaluated_cnt,
                "totalParameters": len(registry),
                "automaticCount": auto_cnt,
                "manualCount": manual_cnt,
                "excelImportCount": excel_cnt,
                "missingEvidenceCount": missing_cnt,
            },
            "trainerFeedback": latest_eval["trainer_notes"] if latest_eval else None,
            "pillars": list(pillars_out.values()),
            "history": history,
            "recommendations": recommendations[:10],
        }


def render_student_pdf_bytes(data: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    st = data["student"]
    ov = data["overall"]

    story.append(Paragraph("Winners Creek LMS — Official EEDI Performance Report", styles["Title"]))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            f"<b>Student:</b> {st['name']} ({st['rollNumber']}) &nbsp;|&nbsp; "
            f"<b>Batch:</b> {st['batchName']} &nbsp;|&nbsp; <b>Semester:</b> {st['semester']}",
            styles["Normal"],
        )
    )
    story.append(
        Paragraph(
            f"<b>Overall EEDI:</b> {ov['score'] if ov['score'] is not None else 'Not Evaluated'} / 100 "
            f"({ov['category']}) &nbsp;|&nbsp; <b>Coverage:</b> {ov['coveragePct']}% "
            f"({ov['evaluatedCount']}/{ov['totalParameters']}) &nbsp;|&nbsp; "
            f"<b>Calculation:</b> {ov['calculationVersion']}",
            styles["Normal"],
        )
    )
    story.append(
        Paragraph(
            f"<b>Score Sources:</b> Automatic={ov['automaticCount']}, Manual={ov['manualCount']}, "
            f"Excel Import={ov['excelImportCount']}, Not Evaluated={ov['missingEvidenceCount']} &nbsp;|&nbsp; "
            f"<b>Evaluation Date:</b> {ov['lastEvaluatedAt'] or 'Not Evaluated'}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    # Eight Pillars Table
    story.append(Paragraph("Eight EEDI Pillars", styles["Heading2"]))
    pillar_rows = [["Pillar", "Score (%)", "Evaluated Parameters"]]
    for p in data["pillars"]:
        sc_txt = f"{p['score']}%" if p["score"] is not None else "Not Evaluated"
        pillar_rows.append([p["label"], sc_txt, f"{p['evaluatedCount']} / {p['totalParameters']}"])
    t_pil = Table(pillar_rows, colWidths=[220, 120, 160])
    t_pil.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    story.append(t_pil)
    story.append(Spacer(1, 12))

    # Trainer Feedback & Recommendations
    story.append(Paragraph("Trainer Feedback", styles["Heading2"]))
    story.append(Paragraph(data.get("trainerFeedback") or "No submitted trainer feedback yet.", styles["Normal"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Evidence-Based Recommendations", styles["Heading2"]))
    if data["recommendations"]:
        for rec in data["recommendations"][:8]:
            story.append(
                Paragraph(
                    f"• <b>{rec['parameterCode']} ({rec['label']})</b> [{rec['currentScore']}/{rec['maxScore']}]: {rec['suggestion']}",
                    styles["Normal"],
                )
            )
    else:
        story.append(Paragraph("No below-threshold evaluated parameters recorded.", styles["Normal"]))
    story.append(Spacer(1, 12))

    # History
    story.append(Paragraph("Submitted Evaluation History", styles["Heading2"]))
    hist_rows = [["Version", "State", "Score", "Category", "Trainer", "Submitted At"]]
    for h in data["history"]:
        hist_rows.append([
            f"v{h['versionNumber']}",
            h["evaluationState"],
            str(h["eediScore"]) if h["eediScore"] is not None else "Not Evaluated",
            h["category"],
            h["trainerName"] or "—",
            h["submittedAt"] or "—",
        ])
    if len(hist_rows) == 1:
        hist_rows.append(["—", "No submitted versions", "Not Evaluated", "—", "—", "—"])
    t_hist = Table(hist_rows, colWidths=[50, 90, 65, 80, 100, 115])
    t_hist.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
    ]))
    story.append(t_hist)
    story.append(Spacer(1, 12))

    # Parameter-Level Table (all 102)
    story.append(Paragraph("Parameter-Level Performance (102 Parameters)", styles["Heading2"]))
    param_rows = [["Code", "Pillar", "Parameter", "Score", "Source"]]
    for pil in data["pillars"]:
        for prm in pil["parameters"]:
            sc_str = f"{prm['score']}/{prm['maxScore']}" if prm["score"] is not None else "Not Evaluated"
            param_rows.append([prm["code"], pil["label"], prm["label"][:38], sc_str, prm["scoreSource"]])
    t_prm = Table(param_rows, colWidths=[55, 105, 195, 75, 70])
    t_prm.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
    ]))
    story.append(t_prm)

    doc.build(story)
    return buf.getvalue()


def _style_sheet(ws: Any) -> None:
    ws.freeze_panes = "A2"
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
    sample_limit = min(ws.max_row, 100)
    col_widths: dict[int, int] = {}
    for row in ws.iter_rows(min_row=1, max_row=sample_limit, values_only=True):
        for idx, val in enumerate(row, start=1):
            ln = len(str(val or ""))
            if ln > col_widths.get(idx, 10):
                col_widths[idx] = ln
    for idx, max_len in col_widths.items():
        col_letter = openpyxl.utils.get_column_letter(idx)
        ws.column_dimensions[col_letter].width = min(45, max(12, max_len + 3))


def render_student_excel_bytes(data: dict[str, Any]) -> bytes:
    wb = openpyxl.Workbook()
    st = data["student"]
    ov = data["overall"]

    # 1. Student Overview
    ws1 = wb.active
    ws1.title = "Student Overview"
    ws1.append(["Field", "Value"])
    ws1.append(["Student Name", st["name"]])
    ws1.append(["Roll Number", st["rollNumber"]])
    ws1.append(["Email", st["email"]])
    ws1.append(["Institution", st["institutionName"]])
    ws1.append(["Batch", st["batchName"]])
    ws1.append(["Semester", st["semester"]])
    ws1.append(["Overall EEDI Score", ov["score"] if ov["score"] is not None else "Not Evaluated"])
    ws1.append(["Proficiency Category", ov["category"]])
    ws1.append(["Previous Score", ov["previousScore"] if ov["previousScore"] is not None else "Not Evaluated"])
    ws1.append(["Evaluation Coverage (%)", ov["coveragePct"]])
    ws1.append(["Calculation Version", ov["calculationVersion"]])
    ws1.append(["Last Evaluation Date", ov["lastEvaluatedAt"] or "Not Evaluated"])
    _style_sheet(ws1)

    # 2. Eight Pillars
    ws2 = wb.create_sheet("Eight Pillars")
    ws2.append(["Pillar Code", "Pillar Name", "Score (%)", "Evaluated Parameters", "Total Parameters"])
    for p in data["pillars"]:
        ws2.append([
            p["pillar"],
            p["label"],
            p["score"] if p["score"] is not None else "Not Evaluated",
            p["evaluatedCount"],
            p["totalParameters"],
        ])
    _style_sheet(ws2)

    # 3. Parameter Scores
    ws3 = wb.create_sheet("Parameter Scores")
    ws3.append(["Code", "Pillar", "Parameter Name", "Score", "Max Score", "Weight", "Score Source", "Calculation Version", "Evaluated At"])
    for p in data["pillars"]:
        for prm in p["parameters"]:
            ws3.append([
                prm["code"],
                p["label"],
                prm["label"],
                prm["score"] if prm["score"] is not None else "Not Evaluated",
                prm["maxScore"],
                prm["weight"],
                prm["scoreSource"],
                ov["calculationVersion"],
                prm["evaluatedAt"] or "Not Evaluated",
            ])
    _style_sheet(ws3)

    # 4. Evaluation History
    ws4 = wb.create_sheet("Evaluation History")
    ws4.append(["Version", "State", "Overall Score", "Category", "Delta", "Trainer", "Calculation Version", "Submitted At"])
    for h in data["history"]:
        ws4.append([
            h["versionNumber"],
            h["evaluationState"],
            h["eediScore"] if h["eediScore"] is not None else "Not Evaluated",
            h["category"],
            h["delta"] if h["delta"] is not None else "—",
            h["trainerName"] or "—",
            h["calculationVersion"],
            h["submittedAt"] or "—",
        ])
    _style_sheet(ws4)

    # 5. Trainer Feedback
    ws5 = wb.create_sheet("Trainer Feedback")
    ws5.append(["Source", "Reference", "Content"])
    ws5.append(["Trainer Feedback", f"Latest Official Evaluation", data.get("trainerFeedback") or "No submitted trainer feedback"])
    for rec in data["recommendations"]:
        ws5.append(["System Recommendation", f"{rec['parameterCode']} ({rec['label']})", rec["suggestion"]])
    _style_sheet(ws5)

    # 6. Evidence Coverage
    ws6 = wb.create_sheet("Evidence Coverage")
    ws6.append(["Metric", "Count"])
    ws6.append(["Total Registered Parameters", ov["totalParameters"]])
    ws6.append(["Evaluated Parameters", ov["evaluatedCount"]])
    ws6.append(["AUTOMATIC Parameters", ov["automaticCount"]])
    ws6.append(["MANUAL Parameters", ov["manualCount"]])
    ws6.append(["EXCEL_IMPORT Parameters", ov["excelImportCount"]])
    ws6.append(["Not Evaluated (Missing Evidence)", ov["missingEvidenceCount"]])
    ws6.append(["Coverage (%)", ov["coveragePct"]])
    _style_sheet(ws6)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def generate_batch_or_institution_excel(
    ctx: ScopeContext,
    *,
    institution_id: str | None = None,
    batch_id: str | None = None,
    semester: int | None = None,
    evaluation_status: str | None = None,
    search: str | None = None,
) -> bytes:
    """Authoritative batch/institution Excel export respecting Trainer, Admin, and Super Admin scopes."""
    async with get_pg_connection() as conn:
        conds = ["u.role = 'STUDENT'", "u.deleted_at IS NULL"]
        params: list[Any] = []

        if ctx.role is Role.SUPER_ADMIN:
            if institution_id and institution_id.lower() != "all":
                params.append(uuid.UUID(str(institution_id)))
                conds.append(f"u.institution_id = ${len(params)}")
        elif ctx.role is Role.ADMIN:
            if not ctx.college_id:
                raise ScopeForbidden("Admin account is not bound to an institution.")
            admin_inst = uuid.UUID(str(ctx.college_id))
            if institution_id and institution_id.lower() != "all" and uuid.UUID(str(institution_id)) != admin_inst:
                raise ScopeForbidden("Cross-institution export is forbidden.")
            params.append(admin_inst)
            conds.append(f"u.institution_id = ${len(params)}")
        elif ctx.role is Role.TRAINER:
            allowed_batches = await _get_trainer_batch_ids(conn, ctx)
            if not allowed_batches:
                raise ScopeForbidden("No batches assigned to this trainer.")
            params.append(allowed_batches)
            conds.append(f"COALESCE(sp.batch_id, enr.batch_id) = ANY(${len(params)}::uuid[])")
            if batch_id and batch_id.lower() != "all":
                b_uuid = uuid.UUID(str(batch_id))
                if b_uuid not in allowed_batches:
                    raise ScopeForbidden("You are not assigned to export this batch.")
        else:
            raise ScopeForbidden("Insufficient permissions for batch export.")

        if batch_id and batch_id.lower() != "all":
            params.append(uuid.UUID(str(batch_id)))
            conds.append(f"COALESCE(sp.batch_id, enr.batch_id) = ${len(params)}")
        if semester is not None:
            params.append(int(semester))
            conds.append(f"COALESCE(sp.current_semester, b.semester, 3) = ${len(params)}")
        if search and search.strip():
            params.append(f"%{search.strip()}%")
            conds.append(
                f"(u.name ILIKE ${len(params)} OR u.email ILIKE ${len(params)} OR COALESCE(sp.roll_number, '') ILIKE ${len(params)})"
            )

        status_clause = ""
        if evaluation_status and evaluation_status.upper() != "ALL":
            st_u = evaluation_status.upper()
            if st_u == "PENDING":
                status_clause = "AND loe.id IS NULL"
            else:
                params.append(st_u)
                status_clause = f"AND loe.evaluation_state = ${len(params)}"

        where_sql = " AND ".join(conds)
        official_idx = len(params) + 1
        params.append(list(OFFICIAL_STATES))

        # Official evaluations ONLY (excludes DRAFT!) and 1 row per student (latest official version)
        rows = await conn.fetch(
            f"""
            WITH latest_official_eval AS (
                SELECT DISTINCT ON (ev.participant_user_id)
                       ev.participant_user_id, ev.id, ev.version_number, ev.evaluation_state,
                       ev.eedi_score, ev.submitted_at, ev.calculation_version
                FROM eedi_evaluations ev
                WHERE ev.evaluation_state = ANY(${official_idx}::text[])
                ORDER BY ev.participant_user_id, ev.version_number DESC, ev.submitted_at DESC NULLS LAST
            )
            SELECT DISTINCT ON (u.id)
                   u.id, u.name, u.email, sp.roll_number,
                   b.id AS batch_id, b.name AS batch_name, b.code AS batch_code,
                   COALESCE(sp.current_semester, b.semester, 3) AS semester,
                   loe.id AS eval_id, loe.version_number, loe.evaluation_state,
                   loe.eedi_score, loe.submitted_at, loe.calculation_version,
                   COALESCE(eps_cnt.eval_cnt, 0) AS eval_cnt
            FROM users u
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN LATERAL (
                SELECT e.batch_id FROM enrollments e WHERE e.participant_user_id = u.id ORDER BY e.updated_at DESC LIMIT 1
            ) enr ON TRUE
            LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
            LEFT JOIN latest_official_eval loe ON loe.participant_user_id = u.id
            LEFT JOIN (
                SELECT evaluation_id, COUNT(*) AS eval_cnt
                FROM evaluation_parameter_scores
                GROUP BY evaluation_id
            ) eps_cnt ON eps_cnt.evaluation_id = loe.id
            WHERE {where_sql} {status_clause}
            ORDER BY u.id, sp.roll_number NULLS LAST, u.name
            """,
            *params,
        )

        eval_ids = [r["eval_id"] for r in rows if r["eval_id"]]
        pillar_by_eval: dict[uuid.UUID, dict[str, float]] = {}
        if eval_ids:
            p_rows = await conn.fetch(
                "SELECT evaluation_id, pillar, score FROM evaluation_pillar_scores WHERE evaluation_id = ANY($1::uuid[])",
                eval_ids,
            )
            for pr in p_rows:
                pillar_by_eval.setdefault(pr["evaluation_id"], {})[pr["pillar"]] = float(pr["score"])

    wb = openpyxl.Workbook(write_only=True)
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    header_align = Alignment(horizontal="left", vertical="center")

    def _make_wo_sheet(title: str, headers: list[str], col_width: int = 20) -> Any:
        ws = wb.create_sheet(title)
        ws.freeze_panes = "A2"
        for idx, h in enumerate(headers, start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = max(col_width, min(42, len(h) + 6))
        styled_hdr = []
        for h in headers:
            c = openpyxl.cell.WriteOnlyCell(ws, value=h)
            c.fill = header_fill
            c.font = header_font
            c.alignment = header_align
            styled_hdr.append(c)
        ws.append(styled_hdr)
        return ws

    # Sheet 1: Summary & Overview
    ws_sum = _make_wo_sheet("Summary & Overview", ["Metric", "Value"], col_width=32)
    total_students = len(rows)
    eval_students = sum(1 for r in rows if r["eval_id"] is not None)
    scored_vals = [float(r["eedi_score"]) for r in rows if r["eedi_score"] is not None]
    avg_eedi = round(sum(scored_vals) / len(scored_vals), 2) if scored_vals else None
    avg_cov = round(sum((int(r["eval_cnt"] or 0) / 102.0) * 100.0 for r in rows) / max(1, total_students), 1)
    ws_sum.append(["Total Students", total_students])
    ws_sum.append(["Official Evaluated Students (Excl. DRAFT)", eval_students])
    ws_sum.append(["Pending Official Evaluation", total_students - eval_students])
    ws_sum.append(["Overall Average EEDI", avg_eedi if avg_eedi is not None else "Not Evaluated"])
    ws_sum.append(["Overall Proficiency Category", band_for(avg_eedi)])
    ws_sum.append(["Average Coverage (%)", avg_cov])
    ws_sum.append(["Exported At (UTC)", datetime.utcnow().isoformat()])

    # Sheet 2: Student EEDI Matrix
    all_pillars = list(dict.fromkeys([*PILLAR_CODES, "interview"]))
    ws_stu = _make_wo_sheet(
        "Student EEDI Matrix",
        [
            "Student Name", "Roll Number", "Batch", "Semester",
            "Overall EEDI Score", "Category", "Coverage (%)",
            "Evaluation Status", "Version", "Calculation Version", "Last Evaluation Date",
            *[PILLAR_LABELS.get(p, p.replace("_", " ").title()) for p in all_pillars],
        ],
        col_width=18,
    )
    pillar_acc: dict[str, list[float]] = {p: [] for p in all_pillars}
    batch_acc: dict[str, dict[str, Any]] = {}
    sem_acc: dict[int, dict[str, Any]] = {}

    for r in rows:
        eid = r["eval_id"]
        pmap = pillar_by_eval.get(eid, {}) if eid else {}
        sc = float(r["eedi_score"]) if r["eedi_score"] is not None else None
        cov = round((int(r["eval_cnt"] or 0) / 102.0) * 100.0, 1)
        bname = r["batch_name"] or r["batch_code"] or "N/A"
        sem = int(r["semester"] or 3)

        ws_stu.append([
            r["name"],
            r["roll_number"] or "N/A",
            bname,
            sem,
            sc if sc is not None else "Not Evaluated",
            band_for(sc),
            cov,
            r["evaluation_state"] or "PENDING",
            int(r["version_number"]) if r["version_number"] else "—",
            r["calculation_version"] or "eedi-v1",
            r["submitted_at"].isoformat() if r["submitted_at"] else "Not Evaluated",
            *[pmap[p] if p in pmap else "Not Evaluated" for p in all_pillars],
        ])

        for p in all_pillars:
            if p in pmap:
                pillar_acc[p].append(pmap[p])

        b_entry = batch_acc.setdefault(bname, {"total": 0, "eval": 0, "scores": [], "covs": []})
        b_entry["total"] += 1
        if eid:
            b_entry["eval"] += 1
        if sc is not None:
            b_entry["scores"].append(sc)
        b_entry["covs"].append(cov)

        s_entry = sem_acc.setdefault(sem, {"total": 0, "eval": 0, "scores": [], "covs": []})
        s_entry["total"] += 1
        if eid:
            s_entry["eval"] += 1
        if sc is not None:
            s_entry["scores"].append(sc)
        s_entry["covs"].append(cov)

    # Sheet 3: Eight-Pillar Distribution
    ws_pil = _make_wo_sheet("Eight-Pillar Distribution", ["Pillar Code", "Pillar Name", "Average Score (%)", "Evaluated Count"], col_width=22)
    for p in all_pillars:
        vals = pillar_acc[p]
        ws_pil.append([
            p,
            PILLAR_LABELS.get(p, p.replace("_", " ").title()),
            round(sum(vals) / len(vals), 2) if vals else "Not Evaluated",
            len(vals),
        ])

    # Sheet 4: Batch Comparison
    ws_bat = _make_wo_sheet("Batch Comparison", ["Batch", "Total Students", "Evaluated Students", "Average EEDI", "Average Coverage (%)"], col_width=20)
    for bname, info in sorted(batch_acc.items()):
        ws_bat.append([
            bname,
            info["total"],
            info["eval"],
            round(sum(info["scores"]) / len(info["scores"]), 2) if info["scores"] else "Not Evaluated",
            round(sum(info["covs"]) / len(info["covs"]), 1) if info["covs"] else 0.0,
        ])

    # Sheet 5: Semester Comparison
    ws_sem = _make_wo_sheet("Semester Comparison", ["Semester", "Total Students", "Evaluated Students", "Average EEDI", "Average Coverage (%)"], col_width=20)
    for sem, info in sorted(sem_acc.items()):
        ws_sem.append([
            sem,
            info["total"],
            info["eval"],
            round(sum(info["scores"]) / len(info["scores"]), 2) if info["scores"] else "Not Evaluated",
            round(sum(info["covs"]) / len(info["covs"]), 1) if info["covs"] else 0.0,
        ])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
