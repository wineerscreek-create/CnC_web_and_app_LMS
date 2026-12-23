"""PostgreSQL + Redis CI integration tests for Super Admin, Admin, and HOD restructuring.

Designed to run with ``-p tests.shared_fixtures`` against an isolated PostgreSQL 16 + Redis 7 database.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.db.postgres import get_pg_connection
from app.repositories.stats_repo import StatsRepository
from tests.shared_fixtures import _api_client, _session_token

settings.USE_POSTGRES = True


@pytest.mark.asyncio
async def test_hod_dashboard_real_sql_aggregations_and_alerts():
    """Verify HOD dashboard executes real SQL aggregations without hardcoded zeros or certificate alerts."""
    sfx = uuid.uuid4().hex[:6]
    inst_id, dept_id, batch_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    direct_tr, batch_tr, stu_low, stu_high, course_id = (
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    )
    sess_1, sess_2 = uuid.uuid4(), uuid.uuid4()
    quiz_id, att_1, att_2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(timezone.utc)
    today = date.today()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, $2, $3)", inst_id, f"HOD Inst {sfx}", f"HI_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CSE', $3)", dept_id, inst_id, f"HD_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code) VALUES ($1, $2, $3, $4)", course_id, f"Course {sfx}", f"hod-c-{sfx}", f"HC_{sfx}")
        await conn.execute(
            "INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) "
            "VALUES ($1, $2, $3, $4, $5, 'ACTIVE', 3, 60)",
            batch_id, inst_id, dept_id, f"Batch {sfx}", f"HB_{sfx}",
        )
        await conn.execute(
            "INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) "
            "VALUES ($1, $2, $3, $4, 'h', 'Direct Trainer', 'TRAINER', 'ACTIVE')",
            direct_tr, inst_id, dept_id, f"dtr_{sfx}@hod.test",
        )
        await conn.execute(
            "INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) "
            "VALUES ($1, $2, NULL, $3, 'h', 'Batch Trainer', 'TRAINER', 'ACTIVE')",
            batch_tr, inst_id, f"btr_{sfx}@hod.test",
        )
        await conn.execute(
            "INSERT INTO batch_trainers (id, batch_id, trainer_user_id, institution_id, status) "
            "VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE')",
            batch_id, batch_tr, inst_id,
        )
        await conn.execute(
            "INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) "
            "VALUES ($1, $2, $3, $4, 'h', 'Low Student', 'STUDENT', 'ACTIVE')",
            stu_low, inst_id, dept_id, f"sl_{sfx}@hod.test",
        )
        await conn.execute(
            "INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) "
            "VALUES ($1, $2, $3, $4, 'h', 'High Student', 'STUDENT', 'ACTIVE')",
            stu_high, inst_id, dept_id, f"sh_{sfx}@hod.test",
        )
        for sid, sdate, topic in ((sess_1, today - timedelta(days=7), "Comm 1"), (sess_2, today, "Comm 2")):
            await conn.execute(
                "INSERT INTO training_sessions (id, institution_id, department_id, batch_id, trainer_user_id, topic, session_date, starts_at, ends_at, status) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'COMPLETED')",
                sid, inst_id, dept_id, batch_id, direct_tr, topic, sdate, now - timedelta(hours=2), now - timedelta(hours=1),
            )
        # Attendance: stu_low 1/2 (50% -> defaulter), stu_high 2/2 (100%) => overall 3/4 (75.0%)
        await conn.execute(
            "INSERT INTO attendance_records (session_id, participant_user_id, status) VALUES ($1, $2, 'ABSENT'), ($3, $2, 'PRESENT'), ($1, $4, 'PRESENT'), ($3, $4, 'PRESENT')",
            sess_1, stu_low, sess_2, stu_high,
        )
        # EEDI evaluation (participant_user_id, NOT student_user_id)
        await conn.execute(
            "INSERT INTO eedi_evaluations (participant_user_id, trainer_user_id, institution_id, department_id, course_id, semester, status, eedi_score) "
            "VALUES ($1, $2, $3, $4, $5, 3, 'COMPLETED', 62.5), ($6, $2, $3, $4, $5, 3, 'COMPLETED', 87.5)",
            stu_low, direct_tr, inst_id, dept_id, course_id, stu_high,
        )
        # Assessment reports for moduleScores + low_assessment_scores alert
        await conn.execute(
            "INSERT INTO quizzes (id, institution_id, batch_id, title, duration_minutes, status) "
            "VALUES ($1, $2, $3, $4, 30, 'active')",
            quiz_id, inst_id, batch_id, f"Mid Quiz {sfx}",
        )
        await conn.execute(
            "INSERT INTO quiz_attempts (id, quiz_id, student_user_id, score, possible, completed_at) "
            "VALUES ($1, $3, $4, 55, 100, $6), ($2, $3, $5, 85, 100, $6)",
            att_1, att_2, quiz_id, stu_low, stu_high, now,
        )
        await conn.execute(
            "INSERT INTO assessment_reports (attempt_id, quiz_id, student_user_id, institution_id, batch_id, student_name, assessment_title, marks_obtained, max_marks, percentage, result_status, submitted_at) "
            "VALUES ($1, $3, $4, $6, $7, 'Low Student', $8, 55, 100, 55.0, 'FAILED', $9), "
            "       ($2, $3, $5, $6, $7, 'High Student', $8, 85, 100, 85.0, 'PASSED', $9)",
            att_1, att_2, quiz_id, stu_low, stu_high, inst_id, batch_id, f"Mid Quiz {sfx}", now,
        )

    data = await StatsRepository.get_hod_dashboard_data(inst_id, dept_id)
    assert data["kpis"]["participants"]["value"] == 2
    assert data["kpis"]["trainers"]["value"] == 2  # direct + batch_trainers
    assert data["kpis"]["averageSessionAttendance"]["value"] == 75.0
    assert data["kpis"]["averageSessionAttendance"]["hasData"] is True
    assert data["kpis"]["averageSkillScore"]["value"] == 75.0  # avg(62.5, 87.5)
    assert data["kpis"]["averageSkillScore"]["hasData"] is True
    assert len(data["attendanceTrend"]) >= 1
    assert data["moduleAttendance"][0]["key"] == f"Batch {sfx}"
    assert data["moduleScores"][0]["average"] == 70.0  # avg(55, 85)

    alert_map = {a["code"]: a for a in data["alerts"]}
    assert "/hod/certificates" not in [a["href"] for a in data["alerts"]]
    assert alert_map["attendance_defaulters"]["count"] == 1
    assert alert_map["low_assessment_scores"]["count"] == 1


@pytest.mark.asyncio
async def test_super_admin_staff_only_and_metrics_real_db():
    """Verify staffOnly=true excludes STUDENT records and metrics match staff counts & pending invitations."""
    sfx = uuid.uuid4().hex[:6]
    inst_id, course_id = uuid.uuid4(), uuid.uuid4()
    sup_id, tr_id, stu_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, $2, $3)", inst_id, f"SA Inst {sfx}", f"SI_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code) VALUES ($1, $2, $3, $4)", course_id, f"SA Course {sfx}", f"sa-c-{sfx}", f"SC_{sfx}")
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status) VALUES ($1, $2, 'h', 'SA Actor', 'SUPER_ADMIN', 'ACTIVE')", sup_id, f"sa_{sfx}@sa.test")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Staff Trainer', 'TRAINER', 'ACTIVE')", tr_id, inst_id, f"str_{sfx}@sa.test")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Must Exclude Student', 'STUDENT', 'ACTIVE')", stu_id, inst_id, f"sstu_{sfx}@sa.test")
        await conn.execute(
            "INSERT INTO course_invitations (course_id, trainer_user_id, institution_id, status) VALUES ($1, $2, $3, 'PENDING')",
            course_id, tr_id, inst_id,
        )

    tok = await _session_token(sup_id, "SUPER_ADMIN", None, None)
    async with await _api_client(tok) as c:
        r_staff = await c.get(f"/super-admin/users?staffOnly=true&college_id={inst_id}")
        assert r_staff.status_code == 200
        items = r_staff.json()["items"]
        assert len(items) == 1
        assert items[0]["role"] == "TRAINER"
        assert all(i["role"] != "STUDENT" for i in items)

        r_stu = await c.get(f"/super-admin/users?staffOnly=true&role=STUDENT&college_id={inst_id}")
        assert r_stu.status_code == 200
        assert r_stu.json()["items"] == []
        assert r_stu.json()["total"] == 0

        r_metrics = await c.get(f"/super-admin/staff/metrics?college_id={inst_id}")
        assert r_metrics.status_code == 200
        m = r_metrics.json()["data"]
        assert m["totalStaff"] == 1
        assert m["totalTrainers"] == 1
        assert m["activeStaff"] == 1
        assert m["pendingInvitations"] == 1


@pytest.mark.asyncio
async def test_admin_trainers_excludes_student_with_stray_profile():
    """Verify GET /admin/trainers filters strictly by u.role = 'TRAINER' and isolates institutions."""
    sfx = uuid.uuid4().hex[:6]
    inst_id, adm_id, tr_id, stu_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, $2, $3)", inst_id, f"Adm Inst {sfx}", f"AI_{sfx}")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Admin', 'ADMIN', 'ACTIVE')", adm_id, inst_id, f"adm_{sfx}@a.test")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Real Trainer', 'TRAINER', 'ACTIVE')", tr_id, inst_id, f"rtr_{sfx}@a.test")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Stray Student', 'STUDENT', 'ACTIVE')", stu_id, inst_id, f"rst_{sfx}@a.test")
        # Stray trainer_profiles row linked to a STUDENT user must NEVER leak into /admin/trainers
        await conn.execute(
            "INSERT INTO trainer_profiles (user_id, institution_id, title) VALUES ($1, $2, 'Stray Profile')",
            stu_id, inst_id,
        )

    tok = await _session_token(adm_id, "ADMIN", inst_id, None)
    async with await _api_client(tok) as c:
        res = await c.get("/admin/trainers")
        assert res.status_code == 200
        names = [x["name"] for x in res.json()["items"]]
        assert "Real Trainer" in names
        assert "Stray Student" not in names


@pytest.mark.asyncio
async def test_hod_enrollment_status_rbac_isolation():
    """Verify HOD cannot modify enrollments belonging to another department/institution."""
    sfx = uuid.uuid4().hex[:6]
    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, dept_b = uuid.uuid4(), uuid.uuid4()
    course_id, stu_b, hod_a, enr_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'IA', $2), ($3, 'IB', $4)", inst_a, f"IA_{sfx}", inst_b, f"IB_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'DA', $3), ($4, $5, 'DB', $6)", dept_a, inst_a, f"DA_{sfx}", dept_b, inst_b, f"DB_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code) VALUES ($1, $2, $3, $4)", course_id, f"EC {sfx}", f"ec-{sfx}", f"EC_{sfx}")
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'HOD A', 'HOD', 'ACTIVE')", hod_a, inst_a, dept_a, f"hoda_{sfx}@t.test")
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Stu B', 'STUDENT', 'ACTIVE')", stu_b, inst_b, dept_b, f"stub_{sfx}@t.test")
        await conn.execute(
            "INSERT INTO enrollments (id, participant_user_id, course_id, institution_id, department_id, enrollment_status, access_status) "
            "VALUES ($1, $2, $3, $4, $5, 'ACTIVE', 'ACTIVE')",
            enr_b, stu_b, course_id, inst_b, dept_b,
        )

    tok = await _session_token(hod_a, "HOD", inst_a, dept_a)
    async with await _api_client(tok) as c:
        res = await c.patch(f"/hod/enrollments/{enr_b}/status", json={"status": "on_hold", "reason": "Unauthorized cross-tenant"})
        assert res.status_code == 403
