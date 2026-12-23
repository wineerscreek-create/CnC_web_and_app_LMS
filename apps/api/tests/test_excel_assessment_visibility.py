"""Regression tests for `student_excel_assessments` end-to-end visibility & isolation."""
from __future__ import annotations

import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
settings.USE_POSTGRES = True

from app.core.redis_client import K, get_redis
from app.core.security import create_access_token
from app.db.postgres import get_pg_connection
from app.main import app


async def _token(user_id: str, role: str, college_id: str | None = None, dept_id: str | None = None) -> str:
    redis = get_redis()
    sid = uuid.uuid4().hex
    await redis.set(K.session(str(user_id), sid), "active", ex=3600)
    tok, _ = create_access_token(
        user_id=str(user_id),
        role=role,
        college_id=college_id,
        department_id=dept_id,
        session_id=sid,
    )
    return tok


@pytest.mark.asyncio
async def test_excel_assessment_visibility_across_roles_and_tenant_isolation():
    """Verifies:
    1. Student `/api/v1/student/eedi` returns `excelBaseline` with NULL marks preserved (not 0).
    2. Trainer workspace preserves Sem 3 Excel baseline even if student `current_semester` is promoted (e.g. 5),
       and `list_trainer_students` sets `hasExcelBaseline=True`.
    3. Admin `/api/v1/admin/excel-assessments` enforces strict institution isolation.
    4. Super Admin `/api/v1/super-admin/excel-assessments` supports filtering and pagination.
    """
    sfx = uuid.uuid4().hex[:6]
    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, dept_b = uuid.uuid4(), uuid.uuid4()
    batch_a, batch_b = uuid.uuid4(), uuid.uuid4()
    stu_a, stu_b = uuid.uuid4(), uuid.uuid4()
    trainer_a, admin_a, admin_b, super_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'Inst A', $2)", inst_a, f"EXA_{sfx}")
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'Inst B', $2)", inst_b, f"EXB_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CS', $3)", dept_a, inst_a, f"DCA_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'AI', $3)", dept_b, inst_b, f"DCB_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) VALUES ($1, $2, $3, 'Batch A', $4, 'ACTIVE', 5, 60)", batch_a, inst_a, dept_a, f"BA_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) VALUES ($1, $2, $3, 'Batch B', $4, 'ACTIVE', 3, 60)", batch_b, inst_b, dept_b, f"BB_{sfx}")

        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Trainer A', 'TRAINER', 'ACTIVE')", trainer_a, inst_a, dept_a, f"tr_{sfx}@a.edu")
        await conn.execute("INSERT INTO batch_trainers (id, batch_id, trainer_user_id, institution_id, status) VALUES (gen_random_uuid(), $1, $2, $3, 'ACTIVE')", batch_a, trainer_a, inst_a)
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Admin A', 'ADMIN', 'ACTIVE')", admin_a, inst_a, f"adma_{sfx}@a.edu")
        await conn.execute("INSERT INTO users (id, institution_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, 'h', 'Admin B', 'ADMIN', 'ACTIVE')", admin_b, inst_b, f"admb_{sfx}@b.edu")
        await conn.execute("INSERT INTO users (id, email, password_hash, name, role, status) VALUES ($1, $2, 'h', 'Super Admin', 'SUPER_ADMIN', 'ACTIVE')", super_id, f"sup_{sfx}@sys.edu")

        # Student A promoted to semester 5, still has Semester 3 Excel record with NULL written_assessment_100
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Student A', 'STUDENT', 'ACTIVE')", stu_a, inst_a, dept_a, f"sa_{sfx}@a.edu")
        await conn.execute("INSERT INTO student_profiles (id, user_id, institution_id, department_id, batch_id, roll_number, current_semester) VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, 5)", stu_a, inst_a, dept_a, batch_a, f"25EARCS_{sfx}")

        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Student B', 'STUDENT', 'ACTIVE')", stu_b, inst_b, dept_b, f"sb_{sfx}@b.edu")
        await conn.execute("INSERT INTO student_profiles (id, user_id, institution_id, department_id, batch_id, roll_number, current_semester) VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, 3)", stu_b, inst_b, dept_b, batch_b, f"25EARAI_{sfx}")

        await conn.execute(
            """
            INSERT INTO student_excel_assessments (
                id, user_id, roll_number, student_name, semester, source_sheet, source_row,
                is_hosteler, excel_fee_status, attendance_raw, attendance_out_of_10, mid_sem_out_of_15,
                mid_sem_out_of_10, written_assessment_100, soft_skill_notebook, cv_status,
                self_awareness, confidence_level, interpersonal_level,
                team_work, innovation, problem_solving, grooming, presentation_total, trainer_feedback
            ) VALUES (
                gen_random_uuid(), $1, $2, 'Student A', 3, 'CS A', 10,
                true, 'PAID', 29.0, 8.79, 12.0, 8.0, NULL, 'Complete', 'Partial Ready',
                'Aware and Working', 'Confident', 'Convincing',
                3.0, 2.0, 2.0, 2.0, 9.0, 'Good participation'
            )
            """,
            stu_a, f"25EARCS_{sfx}",
        )
        # Seed one AUTOMATIC ledger entry for CAR01 to verify website AUTOMATIC priority over EXCEL_IMPORT
        await conn.execute(
            """
            INSERT INTO eedi_score_ledger (
                id, participant_user_id, semester, parameter_code, pillar,
                raw_score, max_score, normalized_pct, score_source, source_module,
                source_record_id, idempotency_key, calculation_version, metadata, scored_at
            ) VALUES (
                gen_random_uuid(), $1, 5, 'CAR01', 'career_readiness',
                4.5, 5, 90.0, 'AUTOMATIC', 'resume_analyzer',
                $2, $3, 'v1', '{}'::jsonb, NOW()
            )
            """,
            stu_a, f"res-{sfx}", f"idem-car01-{sfx}",
        )
        await conn.execute(
            """
            INSERT INTO student_excel_assessments (
                id, user_id, roll_number, student_name, semester, source_sheet, source_row,
                excel_fee_status, attendance_raw, attendance_out_of_10, presentation_total
            ) VALUES (
                gen_random_uuid(), $1, $2, 'Student B', 3, 'AI B', 12,
                'PAID', 25.0, 7.58, 7.0
            )
            """,
            stu_b, f"25EARAI_{sfx}",
        )

    t_stu_a = await _token(str(stu_a), "STUDENT", str(inst_a), str(dept_a))
    t_tr_a = await _token(str(trainer_a), "TRAINER", str(inst_a), str(dept_a))
    t_adm_a = await _token(str(admin_a), "ADMIN", str(inst_a))
    t_adm_b = await _token(str(admin_b), "ADMIN", str(inst_b))
    t_sup = await _token(str(super_id), "SUPER_ADMIN")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Student EEDI includes excelBaseline, maps missing params from EXCEL_IMPORT, and keeps AUTOMATIC priority
        s_res = await client.get("/api/v1/student/eedi", headers={"Authorization": f"Bearer {t_stu_a}"})
        assert s_res.status_code == 200
        s_data = s_res.json()["data"]
        assert s_data["excelBaseline"] is not None
        assert "is_hosteler" not in s_data["excelBaseline"]
        assert s_data["excelBaseline"]["source_sheet"] == "CS A"
        assert s_data["excelBaseline"]["presentation_total"] == 9.0
        assert s_data["excelBaseline"]["written_assessment_100"] is None
        assert s_data["trainerFeedback"] == "Good participation"
        assert s_data["overall"]["excelImportCount"] >= 8
        all_params = {p["code"]: p for pil in s_data["pillars"] for p in pil["parameters"]}
        # CAR01 has AUTOMATIC (4.5), which MUST take priority over EXCEL_IMPORT ('Partial Ready' -> 3.0)
        assert all_params["CAR01"]["scoreSource"] == "AUTOMATIC"
        assert all_params["CAR01"]["score"] == 4.5
        # BEH02 comes from Attendance (10) = 8.79 -> round(8.79/2, 2) = 4.39
        assert all_params["BEH02"]["scoreSource"] == "EXCEL_IMPORT"
        assert all_params["BEH02"]["score"] == 4.39

        # 1b. Student Attendance integrates Attendance (33) & Attendance (10)
        att_res = await client.get("/api/v1/student/attendance", headers={"Authorization": f"Bearer {t_stu_a}"})
        assert att_res.status_code == 200
        att_data = att_res.json()["data"]
        assert att_data["totalSessions"] == 33
        assert att_data["presentCount"] == 29
        assert att_data["attendancePercent"] == 87.9
        assert att_data["excelAttendance"]["outOf10"] == 8.79
        assert att_data["records"][0]["source"] == "EXCEL_IMPORT"

        # 1c. Student Dashboard Summary & Assessment Progress integrate Mid-Sem & Presentation, preserving NULL Written
        dash_res = await client.get("/api/v1/student/dashboard/summary", headers={"Authorization": f"Bearer {t_stu_a}"})
        assert dash_res.status_code == 200
        dash_data = dash_res.json()["data"]
        assert dash_data["performanceSnapshot"]["completedCount"] == 2  # Mid-Sem (15) + Presentation (14); NULL Written omitted
        assert dash_data["performanceSnapshot"]["overallAverage"] == 72.15  # avg(80.0, 64.29)

        prog_res = await client.get("/api/v1/student/progress/assessment-summary", headers={"Authorization": f"Bearer {t_stu_a}"})
        assert prog_res.status_code == 200
        prog_data = prog_res.json()["data"]
        assert prog_data["totalCompleted"] == 2
        assert prog_data["averagePercentage"] == 72.15

        # 2. Trainer list + workspace preserve Sem 3 Excel baseline for Sem 5 student
        tr_list = await client.get("/api/v1/trainer/evaluations/workspace/overview", headers={"Authorization": f"Bearer {t_tr_a}"})
        assert tr_list.status_code == 200
        tr_students = tr_list.json()["data"]["students"]
        stu_a_row = next(x for x in tr_students if x["id"] == str(stu_a))
        assert stu_a_row["hasExcelBaseline"] is True

        tr_ws = await client.get(f"/api/v1/trainer/evaluations/workspace/student/{stu_a}", headers={"Authorization": f"Bearer {t_tr_a}"})
        assert tr_ws.status_code == 200
        assert tr_ws.json()["data"]["excelBaseline"]["source_sheet"] == "CS A"

        # 3. Admin B cannot see Inst A's Excel record
        adm_b_res = await client.get(f"/api/v1/admin/excel-assessments?search=25EARCS_{sfx}", headers={"Authorization": f"Bearer {t_adm_b}"})
        assert adm_b_res.status_code == 200
        assert adm_b_res.json()["items"] == []

        adm_a_res = await client.get(f"/api/v1/admin/excel-assessments?search=25EARCS_{sfx}", headers={"Authorization": f"Bearer {t_adm_a}"})
        assert adm_a_res.status_code == 200
        assert len(adm_a_res.json()["items"]) == 1
        assert adm_a_res.json()["items"][0]["writtenAssessment100"] is None

        # 4. Super Admin can inspect across institutions and filter by institutionId
        sup_res = await client.get(f"/api/v1/super-admin/excel-assessments?institutionId={inst_b}&search=25EARAI_{sfx}", headers={"Authorization": f"Bearer {t_sup}"})
        assert sup_res.status_code == 200
        sup_items = sup_res.json()["items"]
        assert len(sup_items) == 1
        assert sup_items[0]["sourceSheet"] == "AI B"
