import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import hash_password
from app.db.postgres import get_pg_connection
from app.main import app
from app.services.eedi_performance_service import EediPerformanceService


@pytest.mark.asyncio
async def test_phase_g_admin_isolation_and_super_admin_visibility(monkeypatch):
    """Tests Super Admin platform-wide EEDI dashboard, Admin tenant isolation, and missing-evidence NULL safety."""
    monkeypatch.setattr(settings, "USE_POSTGRES", True)

    inst1_id = uuid.uuid4()
    inst2_id = uuid.uuid4()
    dept1_id = uuid.uuid4()
    dept2_id = uuid.uuid4()
    course_id = uuid.uuid4()
    batch1_id = uuid.uuid4()
    batch2_id = uuid.uuid4()
    sa_id = uuid.uuid4()
    admin1_id = uuid.uuid4()
    trainer1_id = uuid.uuid4()
    s1_id = uuid.uuid4()
    s2_id = uuid.uuid4()
    pwd = "TestPassword@2026"
    pwd_hash = hash_password(pwd)

    sa_email = f"sa_g_{str(sa_id)[:8]}@test.com"
    a1_email = f"a1_g_{str(admin1_id)[:8]}@test.com"
    s1_email = f"s1_g_{str(s1_id)[:8]}@test.com"

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'G Inst 1', $2, NOW(), NOW())", inst1_id, f"GI1-{str(inst1_id)[:6]}")
        await conn.execute("INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'G Inst 2', $2, NOW(), NOW())", inst2_id, f"GI2-{str(inst2_id)[:6]}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())", dept1_id, inst1_id, f"GD1-{str(dept1_id)[:6]}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'IT', $3, NOW(), NOW())", dept2_id, inst2_id, f"GD2-{str(dept2_id)[:6]}")
        await conn.execute("INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'G Course', $2, $3, 'PUBLISHED', NOW(), NOW())", course_id, f"gc-{str(course_id)[:6]}", f"GC-{str(course_id)[:6]}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'G Batch 1', $4, 3, NOW(), NOW())", batch1_id, inst1_id, dept1_id, f"GB1-{str(batch1_id)[:6]}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'G Batch 2', $4, 5, NOW(), NOW())", batch2_id, inst2_id, dept2_id, f"GB2-{str(batch2_id)[:6]}")

        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'SA G', 'SUPER_ADMIN', 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", sa_id, sa_email, pwd_hash)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Admin1 G', 'ADMIN', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", admin1_id, a1_email, pwd_hash, inst1_id, dept1_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Trainer1 G', 'TRAINER', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", trainer1_id, f"tr_g_{str(trainer1_id)[:8]}@test.com", pwd_hash, inst1_id, dept1_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student Inst1', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s1_id, s1_email, pwd_hash, inst1_id, dept1_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student Inst2', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s2_id, f"s2_g_{str(s2_id)[:8]}@test.com", pwd_hash, inst2_id, dept2_id)

        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25G001', $2, $3, $4, 3)", s1_id, inst1_id, dept1_id, batch1_id)
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25G002', $2, $3, $4, 5)", s2_id, inst2_id, dept2_id, batch2_id)

    # Create draft + sync on Student 1, lock it
    draft = await EediPerformanceService.create_or_update_draft(
        participant_id=s1_id,
        trainer_id=trainer1_id,
        course_id=course_id,
        semester=3,
        manual_parameter_scores={"BEH01": 4.0},
        institution_id=inst1_id,
        department_id=dept1_id,
    )
    await EediPerformanceService.process_sync_event(
        idempotency_key=f"quiz_attempt:{uuid.uuid4()}",
        source_module="quiz",
        source_record_id="q-g-1",
        participant_user_id=s1_id,
        semester=3,
        parameter_evidence={"TEC01": 4.5},
        score_source="AUTOMATIC",
    )
    await EediPerformanceService.submit_and_lock_evaluation(evaluation_id=draft["id"], trainer_id=trainer1_id)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_sa = await client.post("/api/v1/auth/login", json={"identifier": sa_email, "password": pwd})
        r_a1 = await client.post("/api/v1/auth/login", json={"identifier": a1_email, "password": pwd})
        r_s1 = await client.post("/api/v1/auth/login", json={"identifier": s1_email, "password": pwd})
        sa_headers = {"Authorization": f"Bearer {r_sa.json()['data']['accessToken']}"}
        a1_headers = {"Authorization": f"Bearer {r_a1.json()['data']['accessToken']}"}
        s1_headers = {"Authorization": f"Bearer {r_s1.json()['data']['accessToken']}"}

        # 1. Unauthorized student cannot access Admin or Super Admin EEDI
        assert (await client.get("/api/v1/admin/eedi/overview", headers=s1_headers)).status_code == 403
        assert (await client.get("/api/v1/super-admin/eedi/overview", headers=s1_headers)).status_code == 403

        # 2. Admin 1 sees Inst 1 only, never Inst 2; cross-tenant query -> 403
        r_a1_ov = await client.get("/api/v1/admin/eedi/overview?search=25G", headers=a1_headers)
        assert r_a1_ov.status_code == 200, r_a1_ov.text
        a1_data = r_a1_ov.json()["data"]
        assert [s["rollNumber"] for s in a1_data["students"]] == ["25G001"]
        assert a1_data["syncStatus"] is None

        assert (await client.get(f"/api/v1/admin/eedi/overview?institutionId={inst2_id}", headers=a1_headers)).status_code == 403
        assert (await client.get(f"/api/v1/admin/eedi/students/{s2_id}", headers=a1_headers)).status_code == 403

        # 3. Admin 1 inspects Student 1 -> missing evidence is None (never 0)
        r_a1_s1 = await client.get(f"/api/v1/admin/eedi/students/{s1_id}", headers=a1_headers)
        assert r_a1_s1.status_code == 200
        det = r_a1_s1.json()["data"]
        assert det["coverage"]["automaticCount"] == 1
        assert det["coverage"]["manualCount"] == 1
        assert det["coverage"]["missingEvidenceCount"] == 100
        car_pil = [p for p in det["pillars"] if p["pillar"] == "career_readiness"][0]
        assert car_pil["score"] is None

        # 4. Super Admin sees both Inst 1 and Inst 2 + syncStatus
        r_sa_ov = await client.get("/api/v1/super-admin/eedi/overview?search=25G", headers=sa_headers)
        assert r_sa_ov.status_code == 200, r_sa_ov.text
        sa_data = r_sa_ov.json()["data"]
        rolls = sorted(s["rollNumber"] for s in sa_data["students"])
        assert rolls == ["25G001", "25G002"]
        assert sa_data["syncStatus"] is not None

    async with get_pg_connection() as conn:
        await conn.execute("DELETE FROM eedi_sync_events WHERE participant_user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM eedi_score_ledger WHERE participant_user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM eedi_evaluations WHERE participant_user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM student_profiles WHERE user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [sa_id, admin1_id, trainer1_id, s1_id, s2_id])
        await conn.execute("DELETE FROM batches WHERE id = ANY($1::uuid[])", [batch1_id, batch2_id])
        await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
        await conn.execute("DELETE FROM departments WHERE id = ANY($1::uuid[])", [dept1_id, dept2_id])
        await conn.execute("DELETE FROM institutions WHERE id = ANY($1::uuid[])", [inst1_id, inst2_id])
