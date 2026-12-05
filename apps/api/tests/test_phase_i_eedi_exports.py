import io
import uuid
import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.security import hash_password
from app.db.postgres import get_pg_connection
from app.main import app
from app.services.eedi_performance_service import EediPerformanceService


@pytest.mark.asyncio
async def test_phase_i_pdf_and_excel_exports_rbac_and_consistency(monkeypatch):
    """Tests Student, Trainer, Admin, and Super Admin PDF/Excel exports, DRAFT exclusion, and RBAC isolation."""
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

    sa_email = f"sa_i_{str(sa_id)[:8]}@test.com"
    a1_email = f"a1_i_{str(admin1_id)[:8]}@test.com"
    t1_email = f"t1_i_{str(trainer1_id)[:8]}@test.com"
    s1_email = f"s1_i_{str(s1_id)[:8]}@test.com"

    try:
        async with get_pg_connection() as conn:
            await conn.execute("INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'I Inst 1', $2, NOW(), NOW())", inst1_id, f"II1-{str(inst1_id)[:6]}")
            await conn.execute("INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'I Inst 2', $2, NOW(), NOW())", inst2_id, f"II2-{str(inst2_id)[:6]}")
            await conn.execute("INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())", dept1_id, inst1_id, f"ID1-{str(dept1_id)[:6]}")
            await conn.execute("INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'IT', $3, NOW(), NOW())", dept2_id, inst2_id, f"ID2-{str(dept2_id)[:6]}")
            await conn.execute("INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'I Course', $2, $3, 'PUBLISHED', NOW(), NOW())", course_id, f"ic-{str(course_id)[:6]}", f"IC-{str(course_id)[:6]}")
            await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'I Batch 1', $4, 3, NOW(), NOW())", batch1_id, inst1_id, dept1_id, f"IB1-{str(batch1_id)[:6]}")
            await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, semester, created_at, updated_at) VALUES ($1, $2, $3, 'I Batch 2', $4, 3, NOW(), NOW())", batch2_id, inst2_id, dept2_id, f"IB2-{str(batch2_id)[:6]}")

            await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'SA I', 'SUPER_ADMIN', 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", sa_id, sa_email, pwd_hash)
            await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Admin I', 'ADMIN', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", admin1_id, a1_email, pwd_hash, inst1_id, dept1_id)
            await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Trainer I', 'TRAINER', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", trainer1_id, t1_email, pwd_hash, inst1_id, dept1_id)
            await conn.execute("INSERT INTO batch_trainers (batch_id, trainer_user_id, institution_id) VALUES ($1, $2, $3)", batch1_id, trainer1_id, inst1_id)
            await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student I1', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s1_id, s1_email, pwd_hash, inst1_id, dept1_id)
            await conn.execute("INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, created_at, updated_at) VALUES ($1, $2, $3, 'Student I2', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())", s2_id, f"s2_i_{str(s2_id)[:8]}@test.com", pwd_hash, inst2_id, dept2_id)

            await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25I001', $2, $3, $4, 3)", s1_id, inst1_id, dept1_id, batch1_id)
            await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, '25I002', $2, $3, $4, 3)", s2_id, inst2_id, dept2_id, batch2_id)

        # Official locked v1 for Student 1 + unsubmitted DRAFT v2 (DRAFT must be excluded from official reports!)
        v1 = await EediPerformanceService.create_or_update_draft(
            participant_id=s1_id,
            trainer_id=trainer1_id,
            course_id=course_id,
            semester=3,
            manual_parameter_scores={"BEH01": 4.0, "COM01": 2.5},
            trainer_notes="Official locked feedback",
            institution_id=inst1_id,
            department_id=dept1_id,
        )
        await EediPerformanceService.submit_and_lock_evaluation(evaluation_id=v1["id"], trainer_id=trainer1_id)
        await EediPerformanceService.create_or_update_draft(
            participant_id=s1_id,
            trainer_id=trainer1_id,
            course_id=course_id,
            semester=3,
            manual_parameter_scores={"BEH01": 1.0},
            trainer_notes="UNSUBMITTED_DRAFT_SHOULD_NOT_EXPORT",
            institution_id=inst1_id,
            department_id=dept1_id,
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            sa_tok = (await client.post("/api/v1/auth/login", json={"identifier": sa_email, "password": pwd})).json()["data"]["accessToken"]
            a1_tok = (await client.post("/api/v1/auth/login", json={"identifier": a1_email, "password": pwd})).json()["data"]["accessToken"]
            t1_tok = (await client.post("/api/v1/auth/login", json={"identifier": t1_email, "password": pwd})).json()["data"]["accessToken"]
            s1_tok = (await client.post("/api/v1/auth/login", json={"identifier": s1_email, "password": pwd})).json()["data"]["accessToken"]

            sa_h = {"Authorization": f"Bearer {sa_tok}"}
            a1_h = {"Authorization": f"Bearer {a1_tok}"}
            t1_h = {"Authorization": f"Bearer {t1_tok}"}
            s1_h = {"Authorization": f"Bearer {s1_tok}"}

            # 1. Student PDF & Excel export + IDOR check
            r_pdf = await client.get("/api/v1/student/eedi/export/pdf", headers=s1_h)
            assert r_pdf.status_code == 200
            assert r_pdf.content[:4] == b"%PDF"

            r_xlsx = await client.get("/api/v1/student/eedi/export/excel", headers=s1_h)
            assert r_xlsx.status_code == 200
            wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
            assert wb.sheetnames == [
                "Student Overview",
                "Eight Pillars",
                "Parameter Scores",
                "Evaluation History",
                "Trainer Feedback",
                "Evidence Coverage",
            ]
            # Verify official score matches Student Dashboard & DRAFT is excluded
            r_dash = (await client.get("/api/v1/student/eedi", headers=s1_h)).json()["data"]
            ov_rows = list(wb["Student Overview"].iter_rows(values_only=True))
            ov_map = {r[0]: r[1] for r in ov_rows}
            assert float(ov_map["Overall EEDI Score"]) == float(r_dash["overall"]["score"])
            assert wb["Trainer Feedback"].cell(2, 3).value == "Official locked feedback"
            assert wb["Eight Pillars"].cell(6, 3).value == "Not Evaluated"  # Interview has no evidence

            # Student cannot export another student's or batch report
            assert (await client.get(f"/api/v1/student/eedi/export/pdf?studentId={s2_id}", headers=s1_h)).status_code == 403
            assert (await client.get("/api/v1/trainer/evaluations/workspace/export/batch-excel", headers=s1_h)).status_code == 403

            # 2. Trainer batch Excel export + unauthorized batch/student rejection
            r_tb = await client.get("/api/v1/trainer/evaluations/workspace/export/batch-excel?search=25I", headers=t1_h)
            assert r_tb.status_code == 200
            wb_tb = openpyxl.load_workbook(io.BytesIO(r_tb.content))
            rolls_tb = [r[1] for r in list(wb_tb["Student EEDI Matrix"].iter_rows(min_row=2, values_only=True))]
            assert rolls_tb == ["25I001"]
            assert (await client.get(f"/api/v1/trainer/evaluations/workspace/export/batch-excel?batchId={batch2_id}", headers=t1_h)).status_code == 403
            assert (await client.get(f"/api/v1/trainer/evaluations/workspace/student/{s2_id}/export/pdf", headers=t1_h)).status_code == 403

            # 3. Admin institution isolation
            r_ad = await client.get("/api/v1/admin/eedi/export/excel?search=25I", headers=a1_h)
            assert r_ad.status_code == 200
            wb_ad = openpyxl.load_workbook(io.BytesIO(r_ad.content))
            rolls_ad = [r[1] for r in list(wb_ad["Student EEDI Matrix"].iter_rows(min_row=2, values_only=True))]
            assert rolls_ad == ["25I001"]
            assert (await client.get(f"/api/v1/admin/eedi/export/excel?institutionId={inst2_id}", headers=a1_h)).status_code == 403
            assert (await client.get(f"/api/v1/admin/eedi/students/{s2_id}/export/pdf", headers=a1_h)).status_code == 403

            # 4. Super Admin institution-wide export
            r_sa = await client.get("/api/v1/super-admin/eedi/export/excel?search=25I", headers=sa_h)
            assert r_sa.status_code == 200
            wb_sa = openpyxl.load_workbook(io.BytesIO(r_sa.content))
            rolls_sa = set(r[1] for r in list(wb_sa["Student EEDI Matrix"].iter_rows(min_row=2, values_only=True)))
            assert "25I001" in rolls_sa and "25I002" in rolls_sa
    finally:
        async with get_pg_connection() as conn:
            await conn.execute("DELETE FROM audit_logs WHERE actor_user_id = ANY($1::uuid[])", [sa_id, admin1_id, trainer1_id, s1_id, s2_id])
            await conn.execute("DELETE FROM eedi_evaluations WHERE participant_user_id = ANY($1::uuid[])", [s1_id, s2_id])
            await conn.execute("DELETE FROM student_profiles WHERE user_id = ANY($1::uuid[])", [s1_id, s2_id])
            await conn.execute("DELETE FROM batch_trainers WHERE trainer_user_id = $1", trainer1_id)
            await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [sa_id, admin1_id, trainer1_id, s1_id, s2_id])
            await conn.execute("DELETE FROM batches WHERE id = ANY($1::uuid[])", [batch1_id, batch2_id])
            await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
            await conn.execute("DELETE FROM departments WHERE id = ANY($1::uuid[])", [dept1_id, dept2_id])
            await conn.execute("DELETE FROM institutions WHERE id = ANY($1::uuid[])", [inst1_id, inst2_id])
