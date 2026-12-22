"""Phase 1 & 2 Tests: Game Management System, Roster Deduplication, Feedback & Excel Export."""
import io
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook

from app.db.postgres import get_pg_connection
from app.main import app
from tests.shared_fixtures import _session_token as _token


@pytest.mark.asyncio
async def test_game_management_full_lifecycle_rbac_feedback_and_excel():
    sfx = uuid.uuid4().hex[:6]
    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, dept_b = uuid.uuid4(), uuid.uuid4()
    batch_a, batch_b = uuid.uuid4(), uuid.uuid4()
    tr_a, tr_b = uuid.uuid4(), uuid.uuid4()
    stu_both, stu_enr, stu_prof = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    course_a = uuid.uuid4()
    game_id = uuid.uuid4()
    qset_1, qset_2 = uuid.uuid4(), uuid.uuid4()
    q1_id = uuid.uuid4()
    asgn_hist = uuid.uuid4()
    asgn_new = uuid.uuid4()
    att_pass, att_unassigned, att_inprog = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'GM Inst A', $2), ($3, 'GM Inst B', $4)", inst_a, f"GMA_{sfx}", inst_b, f"GMB_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CS', $3), ($4, $5, 'EC', $6)", dept_a, inst_a, f"DA_{sfx}", dept_b, inst_b, f"DB_{sfx}")
        await conn.execute("INSERT INTO courses (id, title, slug, code, status) VALUES ($1, 'GM Course', $2, $3, 'PUBLISHED')", course_a, f"gc-{sfx}", f"GC_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status) VALUES ($1, $2, $3, 'Batch A', $4, 'ACTIVE'), ($5, $6, $7, 'Batch B', $8, 'ACTIVE')", batch_a, inst_a, dept_a, f"BA_{sfx}", batch_b, inst_b, dept_b, f"BB_{sfx}")
        await conn.execute(
            """
            INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES
              ($1, $2, $3, $4, 'h', 'Trainer A', 'TRAINER', 'ACTIVE'),
              ($5, $6, $7, $8, 'h', 'Trainer B', 'TRAINER', 'ACTIVE'),
              ($9, $2, $3, $10, 'h', 'Stu Both', 'STUDENT', 'ACTIVE'),
              ($11, $2, $3, $12, 'h', 'Stu EnrOnly', 'STUDENT', 'ACTIVE'),
              ($13, $2, $3, $14, 'h', 'Stu ProfOnly', 'STUDENT', 'ACTIVE')
            """,
            tr_a, inst_a, dept_a, f"tra_{sfx}@t.edu",
            tr_b, inst_b, dept_b, f"trb_{sfx}@t.edu",
            stu_both, f"sb_{sfx}@t.edu",
            stu_enr, f"se_{sfx}@t.edu",
            stu_prof, f"sp_{sfx}@t.edu",
        )
        await conn.execute("INSERT INTO batch_trainers (batch_id, trainer_user_id, status) VALUES ($1, $2, 'ACTIVE'), ($3, $4, 'ACTIVE')", batch_a, tr_a, batch_b, tr_b)
        # Student 1 in BOTH enrollments & student_profiles; Student 2 in enrollments ONLY; Student 3 in student_profiles ONLY
        await conn.execute("INSERT INTO student_profiles (user_id, institution_id, department_id, batch_id, roll_number) VALUES ($1, $2, $3, $4, $5), ($6, $2, $3, $4, $7)", stu_both, inst_a, dept_a, batch_a, f"R1_{sfx}", stu_prof, f"R3_{sfx}")
        await conn.execute("INSERT INTO enrollments (participant_user_id, institution_id, department_id, course_id, batch_id, enrollment_status) VALUES ($1, $2, $3, $4, $5, 'ACTIVE'), ($6, $2, $3, $4, $5, 'ACTIVE')", stu_both, inst_a, dept_a, course_a, batch_a, stu_enr, )

        await conn.execute("INSERT INTO games (id, code, title, description, category, status, supported_parameters) VALUES ($1, $2, 'GM Test Game', 'Desc', 'Tech', 'PUBLISHED', $3)", game_id, f"gmg_{sfx}", ["COM01"])
        await conn.execute("INSERT INTO game_question_sets (id, game_id, trainer_user_id, institution_id, title, version, is_active, total_questions) VALUES ($1, $2, $3, $4, 'V1', 1, false, 1), ($5, $2, $3, $4, 'V2', 2, true, 1)", qset_1, game_id, tr_a, inst_a, qset_2)
        await conn.execute("INSERT INTO game_questions (id, question_set_id, difficulty, question, option_a, option_b, option_c, option_d, answer_index, eedi_parameter, weight) VALUES ($1, $2, 'BEGINNER', 'Q1?', 'A', 'B', 'C', 'D', 0, 'COM01', 1.0)", q1_id, qset_1)

        # Historical assignment with NO pass_score (must NOT be retroactively classified!)
        await conn.execute("INSERT INTO game_assignments (id, game_id, question_set_id, trainer_user_id, institution_id, department_id, batch_id, max_attempts, status, pass_score) VALUES ($1, $2, $3, $4, $5, $6, $7, 3, 'ACTIVE', NULL)", asgn_hist, game_id, qset_1, tr_a, inst_a, dept_a, batch_a)
        # Historical attempt on asgn_hist (80% accuracy: 4/5)
        await conn.execute(
            """
            INSERT INTO game_attempts (id, game_id, assignment_id, question_set_id, participant_user_id, institution_id, department_id, raw_score, final_eedi, status, total_questions, correct_answers, completed_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, 520, 78.5, 'COMPLETED', 5, 4, NOW())
            """,
            att_pass, game_id, asgn_hist, qset_1, stu_both, inst_a, dept_a,
        )
        await conn.execute(
            """
            INSERT INTO game_attempt_answers (attempt_id, question_id, selected_option, is_correct, difficulty_at_submission, eedi_parameter, weight, earned_score)
            VALUES ($1, $2, 0, true, 'BEGINNER', 'COM01', 1.0, 120), ($1, $2, 1, false, 'BEGINNER', 'COM01', 1.0, 0)
            """,
            att_pass, q1_id,
        )
        # Unassigned legacy attempt for stu_enr (must NOT pollute asgn_hist!)
        await conn.execute(
            """
            INSERT INTO game_attempts (id, game_id, assignment_id, question_set_id, participant_user_id, institution_id, department_id, raw_score, final_eedi, status, total_questions, correct_answers, completed_at)
            VALUES ($1, $2, NULL, $3, $4, $5, $6, 999, 95.0, 'COMPLETED', 10, 10, NOW())
            """,
            att_unassigned, game_id, qset_1, stu_enr, inst_a, dept_a,
        )
        # In-progress attempt on asgn_hist for stu_prof
        await conn.execute(
            """
            INSERT INTO game_attempts (id, game_id, assignment_id, question_set_id, participant_user_id, institution_id, department_id, raw_score, status, total_questions, correct_answers)
            VALUES ($1, $2, $3, $4, $5, $6, $7, 100, 'IN_PROGRESS', 1, 1)
            """,
            att_inprog, game_id, asgn_hist, qset_1, stu_prof, inst_a, dept_a,
        )

    tok_tra = await _token(str(tr_a), "TRAINER", str(inst_a), str(dept_a))
    tok_trb = await _token(str(tr_b), "TRAINER", str(inst_b), str(dept_b))
    tok_stu1 = await _token(str(stu_both), "STUDENT", str(inst_a), str(dept_a))
    tok_stu2 = await _token(str(stu_enr), "STUDENT", str(inst_a), str(dept_a))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        ha = {"Authorization": f"Bearer {tok_tra}"}
        hb = {"Authorization": f"Bearer {tok_trb}"}
        hs1 = {"Authorization": f"Bearer {tok_stu1}"}
        hs2 = {"Authorization": f"Bearer {tok_stu2}"}

        # 1. Cross-trainer authorization MUST return 403 on EVERY endpoint
        assert (await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}", headers=hb)).status_code == 403
        assert (await c.patch(f"/api/v1/trainer/games/assignments/{asgn_hist}", headers=hb, json={"notes": "hack"})).status_code == 403
        assert (await c.post(f"/api/v1/trainer/games/assignments/{asgn_hist}/end", headers=hb)).status_code == 403
        assert (await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/participants", headers=hb)).status_code == 403
        assert (await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/feedback", headers=hb)).status_code == 403
        assert (await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/export.xlsx", headers=hb)).status_code == 403
        assert (await c.get(f"/api/v1/trainer/games/analytics?batchId={batch_a}", headers=hb)).status_code == 403

        # 2. Assignment detail: 3 deduplicated students, unassigned excluded, NO retroactive pass/fail
        det = await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}", headers=ha)
        assert det.status_code == 200
        st = det.json()["data"]["stats"]
        assert st["totalStudents"] == 3
        assert st["playedStudents"] == 1  # only stu_both played on this assignment! (stu_enr is unassigned)
        assert st["notPlayedStudents"] == 1  # stu_enr has 0 assigned attempts
        assert st["inProgressStudents"] == 1  # stu_prof
        assert st["passScoreConfigured"] is False
        assert st["passCount"] is None and st["failCount"] is None

        # 3. Weak skill accuracy MUST be 50.0% (1/2 correct), NOT raw points 60
        an = await c.get(f"/api/v1/trainer/games/analytics?batchId={batch_a}&game_id={game_id}", headers=ha)
        assert an.status_code == 200
        ws = [w for w in an.json()["data"]["weakSkills"] if w["skillCode"] == "COM01"]
        assert len(ws) == 1 and ws[0]["accuracyPct"] == 50.0

        # 4. Feedback ownership & uniqueness per attempt_id
        assert (await c.post(f"/api/v1/student/games/{game_id}/feedback", headers=hs2, json={"attempt_id": str(att_pass), "overall_rating": 5, "difficulty": "Easy", "question_quality_rating": 5, "time_management": "Sufficient"})).status_code == 403
        fb_ok = await c.post(f"/api/v1/student/games/{game_id}/feedback", headers=hs1, json={"attempt_id": str(att_pass), "overall_rating": 5, "difficulty": "Moderate", "question_quality_rating": 4, "time_management": "Sufficient", "written_feedback": "Great challenge!"})
        assert fb_ok.status_code == 200
        fb_tr = await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/feedback", headers=ha)
        assert fb_tr.status_code == 200 and fb_tr.json()["data"]["summary"]["count"] == 1

        # 5. Switch CSV question set version -> historical attempt stays pinned to V1!
        sw = await c.patch(f"/api/v1/trainer/games/assignments/{asgn_hist}", headers=ha, json={"questionSetId": str(qset_2), "passScore": 75})
        assert sw.status_code == 200 and sw.json()["data"]["questionSetId"] == str(qset_2)
        part_after = await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/participants", headers=ha)
        sb_row = [p for p in part_after.json()["data"]["items"] if p["studentId"] == str(stu_both)][0]
        assert sb_row["passFail"] == "PASSED"  # 80% >= 75%
        att_hist_res = await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/students/{stu_both}/attempts", headers=ha)
        assert att_hist_res.json()["data"][0]["questionSetId"] == str(qset_1)  # historical attempt untouched!

        # 6. Excel export includes ALL 3 students with true NULL blanks for unplayed stu_enr
        xl = await c.get(f"/api/v1/trainer/games/assignments/{asgn_hist}/export.xlsx", headers=ha)
        assert xl.status_code == 200
        wb = load_workbook(io.BytesIO(xl.content))
        assert wb.sheetnames == ["Summary", "Participants", "Attempt History", "Feedback"]
        ws_p = wb["Participants"]
        rows_p = list(ws_p.iter_rows(min_row=2, values_only=True))
        assert len(rows_p) == 3
        enr_excel = [r for r in rows_p if r[0] == "Stu EnrOnly"][0]
        assert enr_excel[4] == "Not Played"
        assert enr_excel[5] == 0
        assert enr_excel[8] is None and enr_excel[10] is None and enr_excel[12] is None and enr_excel[14] is None

        # 7. End assignment + invalid reverse transition rejected
        end_res = await c.post(f"/api/v1/trainer/games/assignments/{asgn_hist}/end", headers=ha)
        assert end_res.status_code == 200 and end_res.json()["data"]["assignment"]["status"] == "ENDED"
        assert end_res.json()["data"]["inProgressSessions"] == 1
        assert (await c.patch(f"/api/v1/trainer/games/assignments/{asgn_hist}", headers=ha, json={"status": "ACTIVE"})).status_code == 400

        # 8. New student cannot /start ended assignment
        start_blocked = await c.post(f"/api/v1/student/games/{game_id}/start", headers=hs2)
        assert start_blocked.status_code == 400
