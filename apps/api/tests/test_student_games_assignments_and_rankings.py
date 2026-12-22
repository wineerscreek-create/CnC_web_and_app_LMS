"""Tests for Student Dashboard assignment-based game visibility & privacy-safe rankings."""
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.postgres import get_pg_connection
from app.main import app
from tests.shared_fixtures import _session_token as _token


@pytest.mark.asyncio
async def test_student_games_assignment_visibility_and_privacy_safe_rankings():
    sfx = uuid.uuid4().hex[:6]

    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, dept_b = uuid.uuid4(), uuid.uuid4()
    batch_a1, batch_a2, batch_b1, batch_empty = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    trainer_a = uuid.uuid4()

    # Students:
    # - stu_a1_low: Inst A, Batch A1 (150 XP assigned + 9999 XP unassigned that MUST be ignored)
    # - stu_a1_top: Inst A, Batch A1 (300 XP assigned)
    # - stu_a2_mid: Inst A, Batch A2 (400 XP assigned)
    # - stu_b1_glob: Inst B, Batch B1 (500 XP assigned)
    # - stu_empty: Inst A, Batch Empty (no assignments, no attempts)
    stu_a1_low = uuid.uuid4()
    stu_a1_top = uuid.uuid4()
    stu_a2_mid = uuid.uuid4()
    stu_b1_glob = uuid.uuid4()
    stu_empty = uuid.uuid4()

    # Games:
    # - g_active: assigned ACTIVE to Batch A1 and separately to Batch A2
    # - g_sched: assigned SCHEDULED (future start_date) to Batch A1
    # - g_ended: assigned ENDED to Batch A1
    # - g_other: assigned ACTIVE ONLY to Batch B1
    # - g_unassigned: published, NOT assigned to any batch
    g_active = uuid.uuid4()
    g_sched = uuid.uuid4()
    g_ended = uuid.uuid4()
    g_other = uuid.uuid4()
    g_unassigned = uuid.uuid4()

    qs_active, qs_sched, qs_ended, qs_other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    q_active = uuid.uuid4()

    asgn_a1_active = uuid.uuid4()
    asgn_a2_active = uuid.uuid4()
    asgn_a1_sched = uuid.uuid4()
    asgn_a1_ended = uuid.uuid4()
    asgn_b1_other = uuid.uuid4()

    now = datetime.now(timezone.utc)

    async with get_pg_connection() as conn:
        await conn.execute(
            "INSERT INTO institutions (id, name, code) VALUES ($1, 'SGR Inst A', $2), ($3, 'SGR Inst B', $4)",
            inst_a, f"SGRA_{sfx}", inst_b, f"SGRB_{sfx}",
        )
        await conn.execute(
            "INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CS', $3), ($4, $5, 'IT', $6)",
            dept_a, inst_a, f"SGRDA_{sfx}", dept_b, inst_b, f"SGRDB_{sfx}",
        )
        await conn.execute(
            """
            INSERT INTO batches (id, institution_id, department_id, name, code, status) VALUES
              ($1, $5, $7, 'Batch A1', $9, 'ACTIVE'),
              ($2, $5, $7, 'Batch A2', $10, 'ACTIVE'),
              ($3, $6, $8, 'Batch B1', $11, 'ACTIVE'),
              ($4, $5, $7, 'Batch Empty', $12, 'ACTIVE')
            """,
            batch_a1, batch_a2, batch_b1, batch_empty,
            inst_a, inst_b, dept_a, dept_b,
            f"BA1_{sfx}", f"BA2_{sfx}", f"BB1_{sfx}", f"BEM_{sfx}",
        )
        await conn.execute(
            """
            INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES
              ($1, $7, $9, $11, 'h', 'Trainer SGR', 'TRAINER', 'ACTIVE'),
              ($2, $7, $9, $12, 'h', 'Alice Low', 'STUDENT', 'ACTIVE'),
              ($3, $7, $9, $13, 'h', 'SECRET_TOP_PEER_A1', 'STUDENT', 'ACTIVE'),
              ($4, $7, $9, $14, 'h', 'SECRET_MID_PEER_A2', 'STUDENT', 'ACTIVE'),
              ($5, $8, $10, $15, 'h', 'SECRET_GLOBAL_PEER_B1', 'STUDENT', 'ACTIVE'),
              ($6, $7, $9, $16, 'h', 'Empty Student', 'STUDENT', 'ACTIVE')
            """,
            trainer_a, stu_a1_low, stu_a1_top, stu_a2_mid, stu_b1_glob, stu_empty,
            inst_a, inst_b, dept_a, dept_b,
            f"tr_{sfx}@t.edu", f"a1l_{sfx}@t.edu", f"a1t_{sfx}@t.edu",
            f"a2m_{sfx}@t.edu", f"b1g_{sfx}@t.edu", f"emp_{sfx}@t.edu",
        )
        await conn.execute(
            """
            INSERT INTO student_profiles (user_id, institution_id, department_id, batch_id, roll_number) VALUES
              ($1, $6, $8, $10, $14),
              ($2, $6, $8, $10, $15),
              ($3, $6, $8, $11, $16),
              ($4, $7, $9, $12, $17),
              ($5, $6, $8, $13, $18)
            """,
            stu_a1_low, stu_a1_top, stu_a2_mid, stu_b1_glob, stu_empty,
            inst_a, inst_b, dept_a, dept_b,
            batch_a1, batch_a2, batch_b1, batch_empty,
            f"R1_{sfx}", f"R2_{sfx}", f"R3_{sfx}", f"R4_{sfx}", f"R5_{sfx}",
        )
        await conn.execute(
            """
            INSERT INTO games (id, code, title, description, category, status, supported_parameters) VALUES
              ($1, $6, 'SGR Active Game', 'Desc', 'Tech', 'PUBLISHED', $11),
              ($2, $7, 'SGR Scheduled Game', 'Desc', 'Tech', 'PUBLISHED', $11),
              ($3, $8, 'SGR Ended Game', 'Desc', 'Tech', 'PUBLISHED', $11),
              ($4, $9, 'SGR Other Batch Game', 'Desc', 'Tech', 'PUBLISHED', $11),
              ($5, $10, 'SGR Unassigned Game', 'Desc', 'Tech', 'PUBLISHED', $11)
            """,
            g_active, g_sched, g_ended, g_other, g_unassigned,
            f"sga_{sfx}", f"sgs_{sfx}", f"sge_{sfx}", f"sgo_{sfx}", f"sgu_{sfx}",
            ["COM01"],
        )
        await conn.execute(
            """
            INSERT INTO game_question_sets (id, game_id, trainer_user_id, institution_id, title, version, is_active, total_questions) VALUES
              ($1, $5, $9, $10, 'QS1', 1, true, 1),
              ($2, $6, $9, $10, 'QS2', 1, true, 1),
              ($3, $7, $9, $10, 'QS3', 1, true, 1),
              ($4, $8, $9, $10, 'QS4', 1, true, 1)
            """,
            qs_active, qs_sched, qs_ended, qs_other,
            g_active, g_sched, g_ended, g_other,
            trainer_a, inst_a,
        )
        await conn.execute(
            """
            INSERT INTO game_questions (id, question_set_id, difficulty, question, option_a, option_b, option_c, option_d, answer_index, eedi_parameter, weight)
            VALUES ($1, $2, 'BEGINNER', 'Test Q?', 'A', 'B', 'C', 'D', 0, 'COM01', 1.0)
            """,
            q_active, qs_active,
        )
        await conn.execute(
            """
            INSERT INTO game_assignments (id, game_id, question_set_id, trainer_user_id, institution_id, department_id, batch_id, start_date, deadline, max_attempts, status) VALUES
              ($1, $6, $10, $14, $15, $17, $19, $22, $23, 3, 'ACTIVE'),
              ($2, $6, $10, $14, $15, $17, $20, $22, $23, 3, 'ACTIVE'),
              ($3, $7, $11, $14, $15, $17, $19, $24, $25, 3, 'SCHEDULED'),
              ($4, $8, $12, $14, $15, $17, $19, $26, $22, 3, 'ENDED'),
              ($5, $9, $13, $14, $16, $18, $21, $22, $23, 3, 'ACTIVE')
            """,
            asgn_a1_active, asgn_a2_active, asgn_a1_sched, asgn_a1_ended, asgn_b1_other,
            g_active, g_sched, g_ended, g_other,
            qs_active, qs_sched, qs_ended, qs_other,
            trainer_a, inst_a, inst_b, dept_a, dept_b,
            batch_a1, batch_a2, batch_b1,
            now - timedelta(days=1), now + timedelta(days=7),
            now + timedelta(days=2), now + timedelta(days=10),
            now - timedelta(days=10),
        )

        # Attempts for ranking verification (assigned COMPLETED attempts only count)
        await conn.execute(
            """
            INSERT INTO game_attempts (id, game_id, assignment_id, question_set_id, participant_user_id, institution_id, department_id, raw_score, xp_earned, status, completed_at) VALUES
              -- stu_a1_low: 150 XP assigned
              ($1, $7, $10, $13, $15, $19, $21, 70, 150, 'COMPLETED', NOW()),
              -- stu_a1_low: 9999 XP UNASSIGNED (MUST be excluded from rankings & assignment stats!)
              ($2, $7, NULL, $13, $15, $19, $21, 100, 9999, 'COMPLETED', NOW()),
              -- stu_a1_top: 300 XP assigned (Batch A1 #1)
              ($3, $7, $10, $13, $16, $19, $21, 90, 300, 'COMPLETED', NOW()),
              -- stu_a2_mid: 400 XP assigned (Inst A #1)
              ($4, $7, $11, $13, $17, $19, $21, 95, 400, 'COMPLETED', NOW()),
              -- stu_b1_glob: 500 XP assigned (Global #1)
              ($5, $9, $12, $14, $18, $20, $22, 99, 500, 'COMPLETED', NOW()),
              -- stu_a1_low: historical completed attempt on ENDED game (must stay visible, no new starts)
              ($6, $8, $23, $24, $15, $19, $21, 88, 0, 'COMPLETED', NOW())
            """,
            uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(),
            g_active, g_ended, g_other,
            asgn_a1_active, asgn_a2_active, asgn_b1_other, qs_active, qs_other,
            stu_a1_low, stu_a1_top, stu_a2_mid, stu_b1_glob,
            inst_a, inst_b, dept_a, dept_b,
            asgn_a1_ended, qs_ended,
        )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        tok_low = await _token(stu_a1_low, "STUDENT", inst_a, dept_a)
        tok_empty = await _token(stu_empty, "STUDENT", inst_a, dept_a)

        # 1. Student A1 fetches /api/v1/student/games
        res = await client.get("/api/v1/student/games", headers={"Authorization": f"Bearer {tok_low}"})
        assert res.status_code == 200, res.text
        body = res.json()
        data = body["data"]
        games_by_id = {g["id"]: g for g in data["games"]}

        # Must see ONLY the 3 games assigned to Batch A1
        assert str(g_active) in games_by_id
        assert str(g_sched) in games_by_id
        assert str(g_ended) in games_by_id
        assert str(g_other) not in games_by_id
        assert str(g_unassigned) not in games_by_id

        # Active game card must be scoped to Batch A1's assignment and exclude the unassigned 9999 XP attempt
        active_card = games_by_id[str(g_active)]
        assert active_card["assignmentId"] == str(asgn_a1_active)
        assert active_card["assignmentStatus"] == "ACTIVE"
        assert active_card["canPlay"] is True
        assert active_card["attempts"] == 1
        assert active_card["bestScore"] == 70.0

        # Scheduled game card cannot be played yet
        sched_card = games_by_id[str(g_sched)]
        assert sched_card["assignmentStatus"] == "SCHEDULED"
        assert sched_card["canPlay"] is False

        # Ended game card cannot be played, but preserves historical bestScore
        ended_card = games_by_id[str(g_ended)]
        assert ended_card["assignmentStatus"] == "ENDED"
        assert ended_card["canPlay"] is False
        assert ended_card["bestScore"] == 88.0

        # 2. Rankings check for stu_a1_low (Batch A1: behind stu_a1_top -> #2;
        #    College Inst A: behind stu_a2_mid & stu_a1_top -> #3;
        #    Global: behind stu_b1_glob, stu_a2_mid, stu_a1_top -> #4)
        rankings = data["rankings"]
        assert rankings["batch"]["rank"] == 2
        assert rankings["batch"]["xp"] == 150
        assert rankings["batch"]["available"] is True
        assert rankings["college"]["rank"] == 3
        assert rankings["college"]["xp"] == 150
        assert rankings["global"]["rank"] >= 4  # isolated test env may have other seeded students
        assert rankings["global"]["xp"] == 150

        # 3. Privacy check: NO peer names, NO peer IDs, empty leaderboard
        assert data["leaderboard"] == []
        raw_text = res.text
        assert "SECRET_TOP_PEER_A1" not in raw_text
        assert "SECRET_MID_PEER_A2" not in raw_text
        assert "SECRET_GLOBAL_PEER_B1" not in raw_text
        assert str(stu_a1_top) not in raw_text
        assert str(stu_a2_mid) not in raw_text
        assert str(stu_b1_glob) not in raw_text

        # 4. Cannot start game assigned only to another batch (IDOR check)
        r_other = await client.post(
            f"/api/v1/student/games/{g_other}/start",
            headers={"Authorization": f"Bearer {tok_low}"},
        )
        assert r_other.status_code == 403, r_other.text

        # 5. Cannot start another batch's assignmentId even for a shared game
        r_cross_asgn = await client.post(
            f"/api/v1/student/games/{g_active}/start",
            json={"assignmentId": str(asgn_a2_active)},
            headers={"Authorization": f"Bearer {tok_low}"},
        )
        assert r_cross_asgn.status_code == 403, r_cross_asgn.text

        # 6. Cannot view unassigned game detail
        r_unassigned = await client.get(
            f"/api/v1/student/games/{g_unassigned}",
            headers={"Authorization": f"Bearer {tok_low}"},
        )
        assert r_unassigned.status_code == 403, r_unassigned.text

        # 7. Cannot start SCHEDULED game before start_date
        r_sched = await client.post(
            f"/api/v1/student/games/{g_sched}/start",
            json={"assignmentId": str(asgn_a1_sched)},
            headers={"Authorization": f"Bearer {tok_low}"},
        )
        assert r_sched.status_code == 400, r_sched.text

        # 8. Cannot start ENDED game after end
        r_ended = await client.post(
            f"/api/v1/student/games/{g_ended}/start",
            json={"assignmentId": str(asgn_a1_ended)},
            headers={"Authorization": f"Bearer {tok_low}"},
        )
        assert r_ended.status_code == 400, r_ended.text

        # 9. Empty student sees NO assigned games and "available: False" ranks
        res_empty = await client.get("/api/v1/student/games", headers={"Authorization": f"Bearer {tok_empty}"})
        assert res_empty.status_code == 200, res_empty.text
        empty_data = res_empty.json()["data"]
        assert empty_data["games"] == []
        assert empty_data["rankings"]["batch"] == {"rank": None, "xp": None, "bestScore": None, "available": False}
        assert empty_data["rankings"]["college"] == {"rank": None, "xp": None, "bestScore": None, "available": False}
        assert empty_data["rankings"]["global"] == {"rank": None, "xp": None, "bestScore": None, "available": False}
