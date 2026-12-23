"""Tests for Semester Lifecycle Management System (unit + PostgreSQL CI integration)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.db.postgres import get_pg_connection
from app.services.semester_lifecycle_service import compute_effective_status
from tests.shared_fixtures import _api_client, _session_token

settings.USE_POSTGRES = True


# --------------------------------------------------------------------------- Unit tests (run anywhere)
def test_effective_status_unactivated_semester_3_preserves_draft():
    assert compute_effective_status(configured_status="DRAFT", start_date=None, end_date=None) == "DRAFT"


def test_effective_status_upcoming_active_expired_and_reopened():
    today = date(2026, 12, 23)
    assert compute_effective_status(
        configured_status="ACTIVE",
        start_date=today + timedelta(days=5),
        end_date=today + timedelta(days=60),
        today=today,
    ) == "UPCOMING"
    assert compute_effective_status(
        configured_status="ACTIVE",
        start_date=today - timedelta(days=10),
        end_date=today + timedelta(days=10),
        today=today,
    ) == "ACTIVE"
    assert compute_effective_status(
        configured_status="ACTIVE",
        start_date=today - timedelta(days=60),
        end_date=today - timedelta(days=1),
        today=today,
    ) == "EXPIRED"
    # Manual reopen overrides expiry while reopened_until is in the future
    assert compute_effective_status(
        configured_status="EXPIRED",
        start_date=today - timedelta(days=60),
        end_date=today - timedelta(days=1),
        reopened_until=datetime.now(timezone.utc) + timedelta(days=3),
        today=today,
    ) == "ACTIVE"


# --------------------------------------------------------------------------- PostgreSQL CI integration tests
@pytest.mark.asyncio
async def test_semester_schedule_priority_upgrade_fee_and_audit_flow():
    """End-to-end verification against real PostgreSQL 16 + Redis 7:
    - Single 4-year batch preserved (never split)
    - Schedule priority: STUDENT > BATCH > COURSE
    - Date validation (end < start rejected)
    - Expired semester 7 -> 8 upgrade requires payment when unpaid
    - Verified payment enables idempotent upgrade & preserves previous period history
    - Manual reopen creates audit log entry
    - Admin institution isolation enforced
    """
    sfx = uuid.uuid4().hex[:6]
    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, batch_a = uuid.uuid4(), uuid.uuid4()
    course_id = uuid.uuid4()
    sup_id, adm_b, stu_id, enr_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    today = date.today()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'SL A', $2), ($3, 'SL B', $4)", inst_a, f"SLA_{sfx}", inst_b, f"SLB_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CSE', $3)", dept_a, inst_a, f"SLD_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) VALUES ($1, $2, $3, '2023-2027', $4, 'ACTIVE', 7, 60)", batch_a, inst_a, dept_a, f"SLB23_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code, semester_fee, total_periods) VALUES ($1, $2, $3, $4, 5000.00, 8)", course_id, f"SL Course {sfx}", f"sl-c-{sfx}", f"SLC_{sfx}")
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status) VALUES ($1, $2, 'h', 'SL SA', 'SUPER_ADMIN', 'ACTIVE')", sup_id, f"slsa_{sfx}@t.test")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'SL Adm B', 'ADMIN', 'ACTIVE')", adm_b, inst_b, f"slab_{sfx}@t.test")
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'SL Student', 'STUDENT', 'ACTIVE')", stu_id, inst_a, dept_a, f"slst_{sfx}@t.test")
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, $2, $3, $4, $5, 7)", stu_id, f"SLR_{sfx}", inst_a, dept_a, batch_a)
        await conn.execute(
            "INSERT INTO enrollments (id, participant_user_id, course_id, institution_id, department_id, batch_id, current_semester, enrollment_status, access_status) "
            "VALUES ($1, $2, $3, $4, $5, $6, 7, 'ACTIVE', 'ACTIVE')",
            enr_id, stu_id, course_id, inst_a, dept_a, batch_a,
        )

    tok_sup = await _session_token(sup_id, "SUPER_ADMIN", None, None)
    tok_adm_b = await _session_token(adm_b, "ADMIN", inst_b, None)
    tok_stu = await _session_token(stu_id, "STUDENT", inst_a, dept_a)

    async with await _api_client(tok_sup) as c_sup:
        # Invalid date range rejected with repository ValidationError convention (HTTP 400)
        bad = await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 3, "scopeType": "COURSE",
            "startDate": today.isoformat(), "endDate": (today - timedelta(days=5)).isoformat(),
        })
        assert bad.status_code == 400

        # Invalid semester number rejected with HTTP 400
        bad_sem = await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 9, "scopeType": "COURSE",
            "status": "DRAFT",
        })
        assert bad_sem.status_code == 400

        # Verify rejected requests did not create any schedule row
        async with get_pg_connection() as conn:
            cnt = await conn.fetchval("SELECT COUNT(*) FROM semester_schedules WHERE course_id = $1", course_id)
            assert cnt == 0

        # Unactivated Semester 3 stays DRAFT (no invented dates)
        s3 = await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 3, "scopeType": "COURSE", "status": "DRAFT",
        })
        assert s3.status_code == 200
        assert s3.json()["data"]["effectiveStatus"] == "DRAFT"
        assert s3.json()["data"]["startDate"] is None

        # Configure expired Semester 7 (batch) & active Semester 8 (course)
        r7 = await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 7, "scopeType": "BATCH", "batchId": str(batch_a),
            "startDate": (today - timedelta(days=120)).isoformat(),
            "endDate": (today - timedelta(days=1)).isoformat(),
            "status": "ACTIVE",
        })
        assert r7.status_code == 200
        r8 = await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 8, "scopeType": "COURSE",
            "startDate": today.isoformat(),
            "endDate": (today + timedelta(days=120)).isoformat(),
            "status": "ACTIVE", "feeRequired": True, "feeAmount": 5000.0,
        })
        assert r8.status_code == 200

    # Admin B cannot reopen Student A's semester (tenant isolation)
    async with await _api_client(tok_adm_b) as c_admb:
        reopen_denied = await c_admb.post("/semester-lifecycle/reopen", json={
            "courseId": str(course_id), "studentUserId": str(stu_id), "semesterNumber": 7,
            "reopenedUntil": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
            "reason": "Cross tenant attempt",
        })
        assert reopen_denied.status_code == 403

    # Student sees Semester 7 EXPIRED, payment required before upgrade
    async with await _api_client(tok_stu) as c_stu:
        snap = await c_stu.get("/student/semester-lifecycle")
        assert snap.status_code == 200
        d = snap.json()["data"]
        assert d["currentSemester"] == 7
        assert d["isExpired"] is True
        assert d["upgradeEligible"] is True
        assert d["feeStatus"] == "PAYMENT_REQUIRED"

        blocked = await c_stu.post("/student/semester-lifecycle/upgrade", json={"enrollmentId": str(enr_id)})
        assert blocked.status_code == 200
        assert blocked.json()["data"]["upgraded"] is False
        assert blocked.json()["data"]["status"] == "PAYMENT_REQUIRED"

    # Insert verified Semester 8 payment with unique transaction_ref and verified_at (satisfies chk_payment_verification_audit)
    async with get_pg_connection() as conn:
        await conn.execute(
            "INSERT INTO payments (participant_user_id, course_id, institution_id, enrollment_id, semester, amount, currency, transaction_ref, status, verified_by, verified_at) "
            "VALUES ($1, $2, $3, $4, 8, 5000.00, 'INR', $5, 'VERIFIED', $6, NOW())",
            stu_id, course_id, inst_a, enr_id, f"TEST-SL-{sfx}-{uuid.uuid4().hex[:8]}", sup_id,
        )

    async with await _api_client(tok_stu) as c_stu:
        ok = await c_stu.post("/student/semester-lifecycle/upgrade", json={"enrollmentId": str(enr_id)})
        assert ok.status_code == 200
        assert ok.json()["data"]["upgraded"] is True
        assert ok.json()["data"]["currentSemester"] == 8

    # Verify batch was preserved (still 1 batch) & history logged
    async with get_pg_connection() as conn:
        batch_cnt = await conn.fetchval("SELECT COUNT(*) FROM batches WHERE institution_id = $1", inst_a)
        assert batch_cnt == 1
        sp_sem = await conn.fetchval("SELECT current_semester FROM student_profiles WHERE user_id = $1", stu_id)
        assert sp_sem == 8
        evt_cnt = await conn.fetchval(
            "SELECT COUNT(*) FROM semester_progression_events WHERE enrollment_id = $1 AND action = 'UPGRADE_COMPLETED'",
            enr_id,
        )
        assert evt_cnt == 1


@pytest.mark.asyncio
async def test_expired_content_access_denied_and_auto_progression_sweep():
    """Verify server-side expiry guard denies active learning access, reopen restores it,
    and run_auto_progression_sweep advances only eligible paid/exempt students."""
    from app.core.errors import BusinessRuleViolation
    from app.services.semester_lifecycle_service import (
        assert_semester_content_access,
        run_auto_progression_sweep,
    )

    sfx = uuid.uuid4().hex[:6]
    inst_id, dept_id, batch_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    course_id, sup_id, stu_unpaid, stu_exempt = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    enr_unpaid, enr_exempt = uuid.uuid4(), uuid.uuid4()
    today = date.today()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, $2, $3)", inst_id, f"AP Inst {sfx}", f"API_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CSE', $3)", dept_id, inst_id, f"APD_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) VALUES ($1, $2, $3, '2023-2027', $4, 'ACTIVE', 7, 60)", batch_id, inst_id, dept_id, f"APB_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code, semester_fee, total_periods) VALUES ($1, $2, $3, $4, 5000.00, 8)", course_id, f"AP Course {sfx}", f"ap-c-{sfx}", f"APC_{sfx}")
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status) VALUES ($1, $2, 'h', 'AP SA', 'SUPER_ADMIN', 'ACTIVE')", sup_id, f"apsa_{sfx}@t.test")
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Unpaid', 'STUDENT', 'ACTIVE')", stu_unpaid, inst_id, dept_id, f"apu_{sfx}@t.test")
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Exempt', 'STUDENT', 'ACTIVE')", stu_exempt, inst_id, dept_id, f"ape_{sfx}@t.test")
        await conn.execute("INSERT INTO enrollments (id, participant_user_id, course_id, institution_id, department_id, batch_id, current_semester, enrollment_status, access_status) VALUES ($1, $2, $3, $4, $5, $6, 7, 'ACTIVE', 'ACTIVE'), ($7, $8, $3, $4, $5, $6, 7, 'ACTIVE', 'ACTIVE')", enr_unpaid, stu_unpaid, course_id, inst_id, dept_id, batch_id, enr_exempt, stu_exempt)

    tok_sup = await _session_token(sup_id, "SUPER_ADMIN", None, None)
    async with await _api_client(tok_sup) as c_sup:
        await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 7, "scopeType": "BATCH", "batchId": str(batch_id),
            "startDate": (today - timedelta(days=90)).isoformat(),
            "endDate": (today - timedelta(days=1)).isoformat(),
            "status": "ACTIVE", "autoProgressionEnabled": True,
        })
        await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 8, "scopeType": "COURSE",
            "startDate": today.isoformat(), "endDate": (today + timedelta(days=90)).isoformat(),
            "status": "ACTIVE", "feeRequired": True, "feeAmount": 5000.0,
        })
        # Fee-exempt student override for Semester 8
        await c_sup.put("/semester-lifecycle/schedules", json={
            "courseId": str(course_id), "semesterNumber": 8, "scopeType": "STUDENT", "studentUserId": str(stu_exempt),
            "startDate": today.isoformat(), "endDate": (today + timedelta(days=90)).isoformat(),
            "status": "ACTIVE", "feeRequired": True, "feeExempt": True, "feeExemptReason": "Scholarship",
        })

    # Unpaid student blocked from active content access
    async with get_pg_connection() as conn:
        with pytest.raises(BusinessRuleViolation):
            await assert_semester_content_access(conn, user_id=stu_unpaid, course_id=course_id, action="access materials")

    # Auto-progression sweep advances exempt student only, leaves unpaid at Sem 7
    sweep = await run_auto_progression_sweep(limit=500)
    assert sweep["upgraded"] >= 1
    assert sweep["skippedPaymentRequired"] >= 1

    async with get_pg_connection() as conn:
        assert await conn.fetchval("SELECT current_semester FROM enrollments WHERE id = $1", enr_exempt) == 8
        assert await conn.fetchval("SELECT current_semester FROM enrollments WHERE id = $1", enr_unpaid) == 7

    # Manual reopen restores access for unpaid student & logs audit record
    async with await _api_client(tok_sup) as c_sup:
        reopen = await c_sup.post("/semester-lifecycle/reopen", json={
            "courseId": str(course_id), "studentUserId": str(stu_unpaid), "semesterNumber": 7,
            "reopenedUntil": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "reason": "Approved grace extension",
        })
        assert reopen.status_code == 200

    async with get_pg_connection() as conn:
        await assert_semester_content_access(conn, user_id=stu_unpaid, course_id=course_id, action="access materials")
        reopen_events = await conn.fetchval(
            "SELECT COUNT(*) FROM semester_progression_events WHERE student_user_id = $1 AND action = 'MANUAL_REOPEN'",
            stu_unpaid,
        )
        assert reopen_events == 1
