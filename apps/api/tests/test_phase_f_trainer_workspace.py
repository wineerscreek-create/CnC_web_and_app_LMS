import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import hash_password
from app.db.postgres import get_pg_connection
from app.main import app
from app.services.eedi_performance_service import EediPerformanceService


@pytest.mark.asyncio
async def test_phase_f_trainer_workspace_isolation_and_lifecycle(monkeypatch):
    """Tests trainer batch isolation, search/filters, 8-pillar coverage, automatic read-only, and versioning."""
    monkeypatch.setattr(settings, "USE_POSTGRES", True)

    inst_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    course_id = uuid.uuid4()
    batch1_id = uuid.uuid4()
    batch2_id = uuid.uuid4()
    trainer1_id = uuid.uuid4()
    student1_id = uuid.uuid4()
    student2_id = uuid.uuid4()
    pwd = "TestPassword@2026"
    pwd_hash = hash_password(pwd)
    t1_email = f"tr1_{str(trainer1_id)[:8]}@test.com"

    async with get_pg_connection() as conn:
        await conn.execute(
            "INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'WS Inst', $2, NOW(), NOW())",
            inst_id, f"WI-{str(inst_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())",
            dept_id, inst_id, f"WD-{str(dept_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'WS Course', $2, $3, 'PUBLISHED', NOW(), NOW())",
            course_id, f"ws-c-{str(course_id)[:6]}", f"WC-{str(course_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'Batch One', $4, 3, NOW(), NOW())",
            batch1_id, inst_id, dept_id, f"B1-{str(batch1_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'Batch Two', $4, 3, NOW(), NOW())",
            batch2_id, inst_id, dept_id, f"B2-{str(batch2_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Trainer One', 'TRAINER', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())",
            trainer1_id, t1_email, pwd_hash, inst_id, dept_id,
        )
        await conn.execute(
            "INSERT INTO batch_trainers (batch_id, trainer_user_id, institution_id) VALUES ($1, $2, $3)",
            batch1_id, trainer1_id, inst_id,
        )
        await conn.execute(
            "INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Alice Batch1', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())",
            student1_id, f"s1_{str(student1_id)[:8]}@test.com", pwd_hash, inst_id, dept_id,
        )
        await conn.execute(
            "INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Bob Batch2', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())",
            student2_id, f"s2_{str(student2_id)[:8]}@test.com", pwd_hash, inst_id, dept_id,
        )
        await conn.execute(
            "INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25WS001', $2, $3, $4, 3)",
            student1_id, inst_id, dept_id, batch1_id,
        )
        await conn.execute(
            "INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25WS002', $2, $3, $4, 3)",
            student2_id, inst_id, dept_id, batch2_id,
        )
        await conn.execute(
            "INSERT INTO enrollments (participant_user_id, course_id, institution_id, department_id, batch_id, current_semester, enrollment_status, payment_status, access_status) VALUES ($1, $2, $3, $4, $5, 3, 'ACTIVE', 'VERIFIED', 'ACTIVE')",
            student1_id, course_id, inst_id, dept_id, batch1_id,
        )

    # Record 1 AUTOMATIC parameter on student1
    await EediPerformanceService.process_sync_event(
        idempotency_key=f"quiz_attempt:{uuid.uuid4()}",
        source_module="quiz",
        source_record_id="q-ws-1",
        participant_user_id=student1_id,
        semester=3,
        parameter_evidence={"TEC01": 4.0},
        score_source="AUTOMATIC",
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_login = await client.post("/api/v1/auth/login", json={"identifier": t1_email, "password": pwd})
        assert r_login.status_code == 200, r_login.text
        headers = {"Authorization": f"Bearer {r_login.json()['data']['accessToken']}"}

        # 1. Overview only shows Batch 1 & Student 1, never Student 2
        r_ov = await client.get("/api/v1/trainer/evaluations/workspace/overview?search=25WS", headers=headers)
        assert r_ov.status_code == 200, r_ov.text
        ov = r_ov.json()["data"]
        assert len(ov["batches"]) == 1
        assert ov["batches"][0]["id"] == str(batch1_id)
        assert [s["rollNumber"] for s in ov["students"]] == ["25WS001"]

        # 2. Batch 2 filter & Student 2 access are strictly forbidden (403)
        r_b2 = await client.get(f"/api/v1/trainer/evaluations/workspace/overview?batchId={batch2_id}", headers=headers)
        assert r_b2.status_code == 403
        r_s2 = await client.get(f"/api/v1/trainer/evaluations/workspace/student/{student2_id}", headers=headers)
        assert r_s2.status_code == 403

        # 3. Student 1 workspace: 8 pillars, 102 parameters, missing evidence = None, TEC01 = AUTOMATIC (read-only)
        r_s1 = await client.get(f"/api/v1/trainer/evaluations/workspace/student/{student1_id}", headers=headers)
        assert r_s1.status_code == 200, r_s1.text
        ws = r_s1.json()["data"]
        assert len(ws["pillars"]) == 8
        assert ws["coverage"]["totalParameters"] == 102
        assert ws["coverage"]["automaticCount"] == 1
        assert ws["coverage"]["missingEvidenceCount"] == 101
        tec_params = [p for pil in ws["pillars"] for p in pil["parameters"] if p["code"] == "TEC01"]
        assert tec_params[0]["scoreSource"] == "AUTOMATIC"
        assert tec_params[0]["isEditable"] is False

        # 4. Attempt to manually overwrite AUTOMATIC TEC01 is rejected
        r_bad = await client.post(
            f"/api/v1/trainer/evaluations/workspace/student/{student1_id}/draft",
            json={"parameterScores": {"TEC01": 1.0}, "reason": "try overwrite"},
            headers=headers,
        )
        assert r_bad.status_code == 422

        # 5. Save draft on manual parameter BEH01 -> Submit & Lock -> Request Revision -> Reuse
        r_draft = await client.post(
            f"/api/v1/trainer/evaluations/workspace/student/{student1_id}/draft",
            json={"parameterScores": {"BEH01": 4.5}, "trainerNotes": "Strong punctuality", "reason": "week 10 check"},
            headers=headers,
        )
        assert r_draft.status_code == 200, r_draft.text
        eval_id = r_draft.json()["data"]["id"]

        r_sub = await client.post(f"/api/v1/trainer/evaluations/workspace/{eval_id}/submit", headers=headers)
        assert r_sub.status_code == 200
        assert r_sub.json()["data"]["is_locked"] is True

        r_rev = await client.post(
            f"/api/v1/trainer/evaluations/workspace/{eval_id}/request-revision",
            json={"reason": "Add communication score"},
            headers=headers,
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["data"]["version_number"] == 2

    async with get_pg_connection() as conn:
        await conn.execute("DELETE FROM eedi_sync_events WHERE participant_user_id = $1", student1_id)
        await conn.execute("DELETE FROM eedi_score_ledger WHERE participant_user_id = $1", student1_id)
        await conn.execute("DELETE FROM eedi_evaluations WHERE participant_user_id = $1", student1_id)
        await conn.execute("DELETE FROM enrollments WHERE participant_user_id = $1", student1_id)
        await conn.execute("DELETE FROM student_profiles WHERE user_id = ANY($1::uuid[])", [student1_id, student2_id])
        await conn.execute("DELETE FROM batch_trainers WHERE trainer_user_id = $1", trainer1_id)
        await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [trainer1_id, student1_id, student2_id])
        await conn.execute("DELETE FROM batches WHERE id = ANY($1::uuid[])", [batch1_id, batch2_id])
        await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
        await conn.execute("DELETE FROM departments WHERE id = $1", dept_id)
        await conn.execute("DELETE FROM institutions WHERE id = $1", inst_id)
