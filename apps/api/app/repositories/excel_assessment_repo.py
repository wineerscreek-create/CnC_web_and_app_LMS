"""Repository helpers for `student_excel_assessments` visibility across portals."""
from __future__ import annotations

import uuid
from typing import Any

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import ScopeForbidden


def _safe_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _num_or_none(val: Any) -> float | None:
    return float(val) if val is not None else None


async def get_student_latest_excel_assessment(
    conn: Any,
    user_id: uuid.UUID,
    preferred_semester: int | None = None,
    strict_semester: bool = False,
) -> dict[str, Any] | None:
    """Return the student's Excel assessment baseline, preferring `preferred_semester` (or strictly filtering when `strict_semester=True`)."""
    row = await conn.fetchrow(
        """
        SELECT snapshot_id, source_sheet, source_row, semester, roll_number, student_name,
               excel_fee_status, attendance_raw, attendance_out_of_10, mid_sem_out_of_15,
               mid_sem_out_of_10, written_assessment_100, soft_skill_notebook, cv_status,
               self_awareness, confidence_level, interpersonal_level, team_work, innovation,
               problem_solving, grooming, presentation_total, trainer_feedback,
               created_at, updated_at
        FROM student_excel_assessments
        WHERE user_id = $1
          AND ($3::bool = FALSE OR $2::int IS NULL OR semester = $2::int)
        ORDER BY ($2::int IS NOT NULL AND semester = $2::int) DESC,
                 semester DESC,
                 updated_at DESC
        LIMIT 1
        """,
        user_id,
        preferred_semester,
        strict_semester,
    )
    if not row:
        return None
    d = dict(row)
    for k in (
        "attendance_raw",
        "attendance_out_of_10",
        "mid_sem_out_of_15",
        "mid_sem_out_of_10",
        "written_assessment_100",
        "team_work",
        "innovation",
        "problem_solving",
        "grooming",
        "presentation_total",
    ):
        d[k] = _num_or_none(d.get(k))
    if d.get("snapshot_id") is not None:
        d["snapshot_id"] = str(d["snapshot_id"])
    for ts_k in ("created_at", "updated_at"):
        if d.get(ts_k) is not None:
            d[ts_k] = d[ts_k].isoformat()
    return d


async def list_scoped_excel_assessments(
    conn: Any,
    ctx: ScopeContext,
    *,
    institution_id: str | None = None,
    semester: int | None = None,
    sheet: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    """List `student_excel_assessments` scoped strictly by role and institution."""
    conds: list[str] = ["u.deleted_at IS NULL"]
    params: list[Any] = []

    if ctx.role == Role.ADMIN:
        inst_uuid = _safe_uuid(ctx.college_id)
        if not inst_uuid:
            raise ScopeForbidden("Institution context required.")
        params.append(inst_uuid)
        conds.append(f"COALESCE(sp.institution_id, u.institution_id) = ${len(params)}")
    elif ctx.role == Role.SUPER_ADMIN:
        if institution_id:
            inst_uuid = _safe_uuid(institution_id)
            if inst_uuid:
                params.append(inst_uuid)
                conds.append(f"COALESCE(sp.institution_id, u.institution_id) = ${len(params)}")
    else:
        raise ScopeForbidden("Not authorized to view institutional Excel assessments.")

    if semester is not None:
        params.append(int(semester))
        conds.append(f"sea.semester = ${len(params)}")

    if sheet and sheet.strip() and sheet.strip().upper() != "ALL":
        params.append(sheet.strip())
        conds.append(f"sea.source_sheet = ${len(params)}")

    if search and search.strip():
        params.append(f"%{search.strip()}%")
        conds.append(
            f"(sea.roll_number ILIKE ${len(params)} OR u.name ILIKE ${len(params)} OR COALESCE(sea.source_sheet, '') ILIKE ${len(params)})"
        )

    where_sql = " AND ".join(conds)

    summary_row = await conn.fetchrow(
        f"""
        SELECT COUNT(*) AS total_records,
               COUNT(DISTINCT sea.user_id) AS unique_students,
               COUNT(DISTINCT sea.source_sheet) AS distinct_sheets,
               AVG(sea.presentation_total) AS avg_presentation_total,
               AVG(sea.written_assessment_100) AS avg_written_100
        FROM student_excel_assessments sea
        JOIN users u ON u.id = sea.user_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        WHERE {where_sql}
        """,
        *params,
    )
    total = int(summary_row["total_records"] or 0) if summary_row else 0

    sheet_rows = await conn.fetch(
        f"""
        SELECT DISTINCT sea.source_sheet
        FROM student_excel_assessments sea
        JOIN users u ON u.id = sea.user_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        WHERE {where_sql} AND sea.source_sheet IS NOT NULL
        ORDER BY sea.source_sheet ASC
        """,
        *params,
    )

    offset = (max(1, page) - 1) * max(1, page_size)
    paged_params = [*params, page_size, offset]
    rows = await conn.fetch(
        f"""
        SELECT sea.id, sea.user_id, sea.roll_number, sea.semester,
               sea.source_sheet, sea.source_row, sea.excel_fee_status,
               sea.attendance_raw, sea.attendance_out_of_10,
               sea.mid_sem_out_of_15, sea.mid_sem_out_of_10,
               sea.written_assessment_100, sea.soft_skill_notebook,
               sea.cv_status, sea.self_awareness, sea.confidence_level,
               sea.interpersonal_level, sea.team_work, sea.innovation,
               sea.problem_solving, sea.grooming, sea.presentation_total,
               sea.trainer_feedback, sea.updated_at,
               u.name AS student_name, u.email AS student_email,
               i.name AS institution_name
        FROM student_excel_assessments sea
        JOIN users u ON u.id = sea.user_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        LEFT JOIN institutions i ON i.id = COALESCE(sp.institution_id, u.institution_id)
        WHERE {where_sql}
        ORDER BY sea.source_sheet ASC NULLS LAST, sea.roll_number ASC
        LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
        """,
        *paged_params,
    )

    items = [
        {
            "id": str(r["id"]),
            "studentId": str(r["user_id"]),
            "studentName": r["student_name"],
            "studentEmail": r["student_email"],
            "institutionName": r["institution_name"],
            "rollNumber": r["roll_number"],
            "semester": int(r["semester"]),
            "sourceSheet": r["source_sheet"],
            "sourceRow": r["source_row"],
            "feeStatus": r["excel_fee_status"],
            "attendanceRaw": _num_or_none(r["attendance_raw"]),
            "attendanceOutOf10": _num_or_none(r["attendance_out_of_10"]),
            "midSemOutOf15": _num_or_none(r["mid_sem_out_of_15"]),
            "midSemOutOf10": _num_or_none(r["mid_sem_out_of_10"]),
            "writtenAssessment100": _num_or_none(r["written_assessment_100"]),
            "softSkillNotebook": r["soft_skill_notebook"],
            "cvStatus": r["cv_status"],
            "selfAwareness": r["self_awareness"],
            "confidenceLevel": r["confidence_level"],
            "interpersonalLevel": r["interpersonal_level"],
            "teamWork": _num_or_none(r["team_work"]),
            "innovation": _num_or_none(r["innovation"]),
            "problemSolving": _num_or_none(r["problem_solving"]),
            "grooming": _num_or_none(r["grooming"]),
            "presentationTotal": _num_or_none(r["presentation_total"]),
            "trainerFeedback": r["trainer_feedback"],
            "updatedAt": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in rows
    ]

    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": items,
        "sheets": [r["source_sheet"] for r in sheet_rows],
        "summary": {
            "totalRecords": total,
            "uniqueStudents": int(summary_row["unique_students"] or 0) if summary_row else 0,
            "distinctSheets": int(summary_row["distinct_sheets"] or 0) if summary_row else 0,
            "averagePresentationTotal": (
                round(float(summary_row["avg_presentation_total"]), 2)
                if summary_row and summary_row["avg_presentation_total"] is not None
                else None
            ),
            "averageWritten100": (
                round(float(summary_row["avg_written_100"]), 2)
                if summary_row and summary_row["avg_written_100"] is not None
                else None
            ),
        },
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
        },
    }


def _map_categorical(val: str | None, table: dict[str, float]) -> float | None:
    if not val:
        return None
    norm = val.strip().lower()
    if not norm or norm == "-":
        return None
    return table.get(norm)


def _scale_rubric(val: float | None, max_raw: float = 3.0) -> float | None:
    if val is None:
        return None
    return round(min(5.0, max(0.0, (float(val) / max_raw) * 5.0)), 2)


def map_excel_to_eedi_parameters(excel_row: dict[str, Any] | None) -> dict[str, tuple[float, str | None]]:
    """Map non-null Excel academic/soft-skill fields onto registered 102 EEDI parameter codes (0-5 scale).

    Explicitly excludes hosteler status and fee status. Missing/NULL values are omitted (never coerced to 0).
    """
    if not excel_row:
        return {}
    ts = excel_row.get("updated_at") or excel_row.get("created_at")
    mapped: dict[str, float | None] = {
        "BEH02": round(min(5.0, max(0.0, float(excel_row["attendance_out_of_10"]) / 2.0)), 2)
        if excel_row.get("attendance_out_of_10") is not None
        else None,
        "BEH09": _map_categorical(
            excel_row.get("soft_skill_notebook"),
            {"complete": 5.0, "incomplete": 3.0, "doesn't have": 1.0, "doesnt have": 1.0},
        ),
        "CAR01": _map_categorical(
            excel_row.get("cv_status"),
            {"industrial ready": 5.0, "partial ready": 3.0, "not ready": 1.0},
        ),
        "CNF09": _map_categorical(
            excel_row.get("self_awareness"),
            {"aware and working": 5.0, "partially aware": 3.5, "need to be guided": 2.5, "no clue": 1.0},
        ),
        "CNF10": _map_categorical(
            excel_row.get("confidence_level"),
            {"confident": 5.0, "average": 3.0, "not confident": 1.0},
        ),
        "COM12": _map_categorical(
            excel_row.get("interpersonal_level"),
            {"convincing": 5.0, "average": 3.0, "not convincing": 1.0},
        ),
        "LDR01": _scale_rubric(excel_row.get("team_work"), 3.0),
        "PRB05": _scale_rubric(excel_row.get("innovation"), 3.0),
        "PRB01": _scale_rubric(excel_row.get("problem_solving"), 3.0),
        "BEH04": _scale_rubric(excel_row.get("grooming"), 3.0),
        "COM10": round(min(5.0, max(0.0, (float(excel_row["presentation_total"]) / 14.0) * 5.0)), 2)
        if excel_row.get("presentation_total") is not None
        else None,
    }
    return {k: (v, ts) for k, v in mapped.items() if v is not None}


def build_excel_attendance_summary(excel_row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Build normalized attendance metrics from Excel `Attendance (33)` and `Attendance (10)`."""
    if not excel_row:
        return None
    raw = excel_row.get("attendance_raw")
    out10 = excel_row.get("attendance_out_of_10")
    if raw is None and out10 is None:
        return None
    pct = round((float(raw) / 33.0) * 100.0, 1) if raw is not None else round(float(out10) * 10.0, 1)
    return {
        "semester": int(excel_row.get("semester") or 3),
        "sourceSheet": excel_row.get("source_sheet"),
        "attendedSessions": float(raw) if raw is not None else None,
        "totalSessions": 33,
        "outOf10": float(out10) if out10 is not None else None,
        "percent": pct,
        "source": "EXCEL_IMPORT",
        "updatedAt": excel_row.get("updated_at") or excel_row.get("created_at"),
    }


def build_excel_assessment_items(excel_row: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Convert non-null Excel assessment marks into normalized assessment items without fabricating missing scores."""
    if not excel_row:
        return []
    sem = int(excel_row.get("semester") or 3)
    ts = excel_row.get("updated_at") or excel_row.get("created_at")
    sheet = excel_row.get("source_sheet") or "Excel"
    items: list[dict[str, Any]] = []

    def _add(key: str, title: str, obtained: float | None, max_marks: float) -> None:
        if obtained is None:
            return
        pct = round((float(obtained) / max_marks) * 100.0, 2)
        passed = pct >= 40.0
        items.append({
            "reportId": f"excel-{sem}-{key}",
            "attemptId": None,
            "quizId": None,
            "title": f"Sem {sem} {title} ({sheet})",
            "marksObtained": float(obtained),
            "maxMarks": float(max_marks),
            "score": float(obtained),
            "percentage": pct,
            "resultStatus": "PASSED" if passed else "NEEDS_IMPROVEMENT",
            "passed": passed,
            "submittedAt": ts,
            "source": "EXCEL_IMPORT",
            "semester": sem,
        })

    if excel_row.get("mid_sem_out_of_15") is not None:
        _add("midsem15", "Mid-Sem Assessment", excel_row["mid_sem_out_of_15"], 15.0)
    elif excel_row.get("mid_sem_out_of_10") is not None:
        _add("midsem10", "Mid-Sem Assessment", excel_row["mid_sem_out_of_10"], 10.0)

    _add("written100", "Written Assessment", excel_row.get("written_assessment_100"), 100.0)
    _add("presentation14", "Presentation & Soft-Skills Assessment", excel_row.get("presentation_total"), 14.0)
    return items
