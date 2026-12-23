"""Regression tests for Admin & HOD portal restructuring and data integrity."""
from __future__ import annotations

import inspect

from app.repositories.stats_repo import StatsRepository
from app.routers import admin as admin_router
from app.routers import hod as hod_router


def test_admin_trainers_query_filters_strictly_by_trainer_role():
    src = inspect.getsource(admin_router.trainers)
    assert "u.role::text = 'TRAINER'" in src
    assert "OR tp.id IS NOT NULL" not in src


def test_hod_dashboard_queries_real_metrics_without_certificate_alert():
    src = inspect.getsource(StatsRepository.get_hod_dashboard_data)
    assert "batch_trainers" in src
    assert "attendance_records" in src
    assert "assessment_reports" in src
    assert "ee.participant_user_id" in src
    assert "ee.student_user_id" not in src
    assert "s.session_date::timestamptz" in src
    assert "/hod/certificates" not in src
    assert '"delta": "+0%"' not in src


def test_hod_enrollment_status_update_enforces_institution_and_department_scope():
    src = inspect.getsource(hod_router.update_enrollment_status)
    assert "ScopeForbidden" in src
    assert "institution_id" in src
    assert "department_id" in src
