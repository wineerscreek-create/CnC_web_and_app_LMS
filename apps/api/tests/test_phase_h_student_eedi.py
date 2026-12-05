import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import hash_password
from app.db.postgres import get_pg_connection
from app.main import app
from app.services.eedi_performance_service import EediPerformanceService


@pytest.mark.asyncio
async def test_phase_h_student_self_only_eedi_and_recommendations(monkeypatch):
    """Tests student self-only EEDI, frozen block, 8 pillars, NULL missing evidence, and real-evidence recommendations."""
    monkeypatch.setattr(settings, "USE_POSTGRES", True)

    inst_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    course_id = uuid.uuid4()
    batch_id = uuid.uuid4()
    trainer_id = uuid.uuid4()
    s1_id = uuid.uuid4()
    s2_id = uuid.uuid4()
    frozen_id = uuid.uuid4()
    pwd = "TestPassword@2026"
    pwd_hash = hash_password(pwd)

    s1_email = f"s1_h_{str(s1_id)[:8]}@test.com"
    frozen_email = f"fr_h_{str(frozen_id)[:8]}@test.com"

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'H Inst', $2, NOW(), NOW())", inst_id, f"HI-{str(inst_id)[:6]}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())", dept_id, inst_id, f"HD-{str(dept_id)[:6]}")
        await conn.execute("INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'H Course', $2, $3, 'PUBLISHED', NOW(), NOW())", course_id, f"hc-{str(course_id)[:6]}", f"HC-{str(course_id)[:6]}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'H Batch', $4, 3, NOW(), NOW())", batch_id, inst_id, dept_id, f"HB-{str(batch_id)[:6]}")

        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Trainer H', 'TRAINER', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", trainer_id, f"tr_h_{str(trainer_id)[:8]}@test.com", pwd_hash, inst_id, dept_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student One H', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s1_id, s1_email, pwd_hash, inst_id, dept_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student Two H', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s2_id, f"s2_h_{str(s2_id)[:8]}@test.com", pwd_hash, inst_id, dept_id)
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Frozen H', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", frozen_id, frozen_email, pwd_hash, inst_id, dept_id)

        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25H001', $2, $3, $4, 3)", s1_id, inst_id, dept_id, batch_id)
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25H002', $2, $3, $4, 3)", s2_id, inst_id, dept_id, batch_id)

    # Submitted v1 for Student 1 with low COM01 (2.0/5) -> triggers recommendation; high BEH01 (4.5/5) -> no recommendation
    v1 = await EediPerformanceService.create_or_update_draft(
        participant_id=s1_id,
        trainer_id=trainer_id,
        course_id=course_id,
        semester=3,
        manual_parameter_scores={"COM01": 2.0, "BEH01": 4.5},
        trainer_notes="Great punctuality; practice verbal clarity.",
        institution_id=inst_id,
        department_id=dept_id,
    )
    await EediPerformanceService.submit_and_lock_evaluation(evaluation_id=v1["id"], trainer_id=trainer_id)

    # Also create an unsubmitted DRAFT v2 (must NOT leak to student history!)
    await EediPerformanceService.create_or_update_draft(
        participant_id=s1_id,
        trainer_id=trainer_id,
        course_id=course_id,
        semester=3,
        manual_parameter_scores={"BEH01": 1.0},
        trainer_notes="INTERNAL_UNSUBMITTED_DRAFT_NOTE",
        institution_id=inst_id,
        department_id=dept_id,
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_s1 = await client.post("/api/v1/auth/login", json={"identifier": s1_email, "password": pwd})
        s1_headers = {"Authorization": f"Bearer {r_s1.json()['data']['accessToken']}"}

        # Login frozen_id before freezing, then freeze in DB -> existing JWT must be blocked
        r_fr = await client.post("/api/v1/auth/login", json={"identifier": frozen_email, "password": pwd})
        fr_headers = {"Authorization": f"Bearer {r_fr.json()['data']['accessToken']}"}
        async with get_pg_connection() as conn:
            await conn.execute(
                "UPDATE users SET account_access_status = 'FROZEN', deactivation_reason = 'PAYMENT_UNPAID' WHERE id = $1",
                frozen_id,
            )
        assert (await client.get("/api/v1/student/eedi", headers=fr_headers)).status_code == 403

        # 1. IDOR attempt ?studentId=s2_id is blocked (403); own /student/eedi returns 200 for Student 1 only
        assert (await client.get(f"/api/v1/student/eedi?studentId={s2_id}", headers=s1_headers)).status_code == 403
        r_eedi = await client.get("/api/v1/student/eedi", headers=s1_headers)
        assert r_eedi.status_code == 200, r_eedi.text
        data = r_eedi.json()["data"]
        assert data["student"]["rollNumber"] == "25H001"
        assert len(data["pillars"]) == 8
        assert data["overall"]["totalParameters"] == 102
        assert data["overall"]["evaluatedCount"] == 2
        assert data["overall"]["missingEvidenceCount"] == 100

        # 2. Missing evidence remains None
        tec_pil = [p for p in data["pillars"] if p["pillar"] == "technical"][0]
        assert tec_pil["score"] is None
        assert tec_pil["parameters"][0]["score"] is None
        assert tec_pil["parameters"][0]["scoreSource"] == "MISSING_EVIDENCE"

        # 3. Unsubmitted draft note & internal audit logs must NOT appear
        assert data["trainerFeedback"] == "Great punctuality; practice verbal clarity."
        assert len(data["history"]) == 1
        assert "auditLogs" not in data

        # 4. Recommendations only reference COM01 (low score), never missing evidence
        rec_codes = [r["parameterCode"] for r in data["recommendations"]]
        assert rec_codes == ["COM01"]

        # 5. Student cannot access Trainer/Admin/SuperAdmin EEDI endpoints
        assert (await client.get(f"/api/v1/trainer/evaluations/workspace/student/{s2_id}", headers=s1_headers)).status_code == 403
        assert (await client.get(f"/api/v1/admin/eedi/students/{s2_id}", headers=s1_headers)).status_code == 403

    async with get_pg_connection() as conn:
        await conn.execute("DELETE FROM eedi_evaluations WHERE participant_user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM student_profiles WHERE user_id = ANY($1::uuid[])", [s1_id, s2_id])
        await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [trainer_id, s1_id, s2_id, frozen_id])
        await conn.execute("DELETE FROM batches WHERE id = $1", batch_id)
        await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
        await conn.execute("DELETE FROM departments WHERE id = $1", dept_id)
        await conn.execute("DELETE FROM institutions WHERE id = $1", inst_id)
