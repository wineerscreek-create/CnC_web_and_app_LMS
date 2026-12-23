"""Regression tests for Super Admin staff filtering, metrics, and Excel assessment mapping."""
from __future__ import annotations

import pytest

from app.repositories.excel_assessment_repo import (
    build_excel_assessment_items,
    build_excel_attendance_summary,
    map_excel_to_eedi_parameters,
)
from app.routers.super_admin import STAFF_ROLES


def test_staff_roles_excludes_student():
    assert "STUDENT" not in STAFF_ROLES
    assert set(STAFF_ROLES) == {"TRAINER", "HOD", "ADMIN", "SUPER_ADMIN"}


def test_excel_assessment_mapping_preserves_provenance_and_skips_nulls():
    row = {
        "semester": 3,
        "source_sheet": "CSE-A",
        "attendance_raw": 27,
        "attendance_out_of_10": 8.2,
        "mid_sem_out_of_15": 12.0,
        "mid_sem_out_of_10": None,
        "written_assessment_100": 78.0,
        "soft_skill_notebook": "Complete",
        "cv_status": "Industrial Ready",
        "self_awareness": None,
        "confidence_level": "Confident",
        "interpersonal_level": "Average",
        "team_work": 3.0,
        "innovation": None,
        "problem_solving": 2.0,
        "grooming": 3.0,
        "presentation_total": 11.0,
        "updated_at": "2026-12-01T10:00:00+00:00",
    }

    att = build_excel_attendance_summary(row)
    assert att is not None
    assert att["source"] == "EXCEL_IMPORT"
    assert att["sourceSheet"] == "CSE-A"
    assert att["attendedSessions"] == 27.0

    items = build_excel_assessment_items(row)
    assert len(items) == 3
    assert all(item["source"] == "EXCEL_IMPORT" for item in items)

    params = map_excel_to_eedi_parameters(row)
    assert "CAR01" in params and params["CAR01"][0] == 5.0
    assert "COM10" in params
    assert "CNF09" not in params  # NULL skipped, never coerced to 0
    assert "PRB05" not in params  # NULL skipped, never coerced to 0


@pytest.mark.asyncio
async def test_staff_only_rejects_student_role_query():
    from app.authz.context import ScopeContext
    from app.authz.roles import Role
    from app.routers.super_admin import super_admin_list_users

    ctx = ScopeContext(
        user_id="00000000-0000-0000-0000-000000000001",
        role=Role.SUPER_ADMIN,
        college_id=None,
        department_id=None,
        session_id="test-session",
    )
    res = await super_admin_list_users(
        role="STUDENT",
        staffOnly=True,
        college_id=None,
        search=None,
        status=None,
        accountAccessStatus=None,
        affiliation_type=None,
        page=1,
        pageSize=20,
        ctx=ctx,
    )
    assert res["success"] is True
    assert res["items"] == []
    assert res["total"] == 0
