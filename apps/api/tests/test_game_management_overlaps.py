"""Interval-Overlap, Concurrency, Multi-Batch Isolation, Search & Filter Tests for Game Management."""
import asyncio
import uuid
from datetime import datetime, timezone, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.postgres import get_pg_connection
from app.main import app
from tests.shared_fixtures import _session_token as _token


@pytest.mark.asyncio
async def test_game_assignment_overlaps_concurrency_isolation_and_filters():
    sfx = uuid.uuid4().hex[:6]
    inst = uuid.uuid4()
    dept = uuid.uuid4()
    batch_a, batch_b = uuid.uuid4(), uuid.uuid4()
    tr = uuid.uuid4()
    stu_a, stu_b = uuid.uuid4(), uuid.uuid4()
    game_1 = uuid.uuid4()
    qset_1 = uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'OV Inst', $2)", inst, f"OVI_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CS', $3)", dept, inst, f"OVD_{sfx}")
        await conn.execute(
            "INSERT INTO batches (id, institution_id, department_id, name, code, status) VALUES ($1, $2, $3, $4, $5, 'ACTIVE'), ($6, $2, $3, $7, $8, 'ACTIVE')",
            batch_a, inst, dept, f"CS-A-{sfx}", f"CSA_{sfx}",
            batch_b, f"CS-B-{sfx}", f"CSB_{sfx}",
        )
        await conn.execute(
            """
            INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES
              ($1, $2, $3, $4, 'h', 'OV Trainer', 'TRAINER', 'ACTIVE'),
              ($5, $2, $3, $6, 'h', 'Alice A', 'STUDENT', 'ACTIVE'),
              ($7, $2, $3, $8, 'h', 'Bob B', 'STUDENT', 'ACTIVE')
            """,
            tr, inst, dept, f"ovtr_{sfx}@t.edu",
            stu_a, f"ova_{sfx}@t.edu",
            stu_b, f"ovb_{sfx}@t.edu",
        )
        await conn.execute("INSERT INTO batch_trainers (batch_id, trainer_user_id, status) VALUES ($1, $2, 'ACTIVE'), ($3, $2, 'ACTIVE')", batch_a, tr, batch_b)
        await conn.execute("INSERT INTO student_profiles (user_id, institution_id, department_id, batch_id, roll_number) VALUES ($1, $2, $3, $4, $5), ($6, $2, $3, $7, $8)", stu_a, inst, dept, batch_a, f"RA_{sfx}", stu_b, batch_b, f"RB_{sfx}")
        await conn.execute("INSERT INTO games (id, code, title, description, category, status) VALUES ($1, $2, $3, 'Desc', 'Tech', 'PUBLISHED')", game_1, f"ovg_{sfx}", f"Java Quiz {sfx}")
        await conn.execute("INSERT INTO game_question_sets (id, game_id, trainer_user_id, institution_id, title, version, is_active, total_questions) VALUES ($1, $2, $3, $4, 'V1', 1, true, 5)", qset_1, game_1, tr, inst)

    tok_tr = await _token(str(tr), "TRAINER", str(inst), str(dept))
    headers = {"Authorization": f"Bearer {tok_tr}"}

    t0 = datetime(2027, 1, 1, tzinfo=timezone.utc)
    iso = lambda days: (t0 + timedelta(days=days)).isoformat()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        # 1. Assign CS-A [day 0 -> day 10]
        r1 = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(0), "dueDate": iso(10), "max_attempts": 2, "passScore": 60,
        })
        assert r1.status_code == 200
        a1_id = r1.json()["data"]["id"]

        # 2. Same game, same batch, overlapping [day 5 -> day 15] -> 409 Conflict
        r_ov = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(5), "dueDate": iso(15), "max_attempts": 2,
        })
        assert r_ov.status_code == 409 and a1_id[:8] in r_ov.json()["error"]["message"]

        # 3. Same game, same batch, non-overlapping adjacent [day 10 -> day 20] -> ALLOWED
        r2 = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(10), "dueDate": iso(20), "max_attempts": 2,
        })
        assert r2.status_code == 200
        a2_id = r2.json()["data"]["id"]

        # 4. Same game, DIFFERENT batch (CS-B), same timeline [day 0 -> day 10] -> ALLOWED
        rb = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_b), "question_set_id": str(qset_1),
            "startDate": iso(0), "dueDate": iso(10), "max_attempts": 2,
        })
        assert rb.status_code == 200
        ab_id = rb.json()["data"]["id"]

        # 5. Concurrent overlapping requests on CS-A [day 30 -> day 40] -> exactly one 200, one 409
        payload_conc = {
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(30), "dueDate": iso(40), "max_attempts": 2,
        }
        res_a, res_b = await asyncio.gather(
            c.post("/api/v1/trainer/games/assign", headers=headers, json=payload_conc),
            c.post("/api/v1/trainer/games/assign", headers=headers, json=payload_conc),
        )
        assert sorted([res_a.status_code, res_b.status_code]) == [200, 409]

        # 6. NULL/open-ended date handling: [day 50 -> NULL] allowed, [day 60 -> day 70] overlaps it -> 409
        r_open = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(50), "max_attempts": 2,
        })
        assert r_open.status_code == 200
        open_id = r_open.json()["data"]["id"]
        r_open_ov = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(60), "dueDate": iso(70), "max_attempts": 2,
        })
        assert r_open_ov.status_code == 409

        # 7. ENDED assignment does NOT block new overlapping assignment
        assert (await c.post(f"/api/v1/trainer/games/assignments/{a1_id}/end", headers=headers)).status_code == 200
        r_re = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(0), "dueDate": iso(10), "max_attempts": 2,
        })
        assert r_re.status_code == 200

        # 7b. ARCHIVED assignment also does NOT block a replacement assignment
        r_re_id = r_re.json()["data"]["id"]
        assert (await c.patch(f"/api/v1/trainer/games/assignments/{r_re_id}", headers=headers, json={"status": "ARCHIVED"})).status_code == 200
        r_after_arch = await c.post("/api/v1/trainer/games/assign", headers=headers, json={
            "game_id": str(game_1), "batch_id": str(batch_a), "question_set_id": str(qset_1),
            "startDate": iso(0), "dueDate": iso(10), "max_attempts": 2,
        })
        assert r_after_arch.status_code == 200

        # 8. CS-A and CS-B statistics remain strictly isolated (add attempt ONLY on CS-A a2_id)
        async with get_pg_connection() as conn:
            await conn.execute(
                """
                INSERT INTO game_attempts (id, game_id, assignment_id, question_set_id, participant_user_id, institution_id, department_id, raw_score, status, total_questions, correct_answers, completed_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, 300, 'COMPLETED', 5, 5, NOW())
                """,
                uuid.uuid4(), game_1, uuid.UUID(a2_id), qset_1, stu_a, inst, dept,
            )
        da = (await c.get(f"/api/v1/trainer/games/assignments/{a2_id}", headers=headers)).json()["data"]["stats"]
        db = (await c.get(f"/api/v1/trainer/games/assignments/{ab_id}", headers=headers)).json()["data"]["stats"]
        assert da["playedStudents"] == 1 and db["playedStudents"] == 0

        # 9. Partial case-insensitive search by game name, batch name, combined filters & pagination
        sg = (await c.get(f"/api/v1/trainer/games/assignments?search=java%20quiz%20{sfx}", headers=headers)).json()["data"]
        assert sg["total"] == 7  # a1(ENDED), a2, ab, conc, open, r_re(ARCHIVED), r_after_arch
        sb = (await c.get(f"/api/v1/trainer/games/assignments?batchName=cs-b-{sfx.lower()}", headers=headers)).json()["data"]
        assert sb["total"] == 1 and sb["items"][0]["id"] == ab_id
        scomb = (await c.get(f"/api/v1/trainer/games/assignments?gameName=java&batchName=cs-a-{sfx}&status=ENDED", headers=headers)).json()["data"]
        assert scomb["total"] == 1 and scomb["items"][0]["id"] == a1_id
        spart = (await c.get(f"/api/v1/trainer/games/assignments?gameName=java%20quiz%20{sfx}&participation=completed", headers=headers)).json()["data"]
        assert spart["total"] == 1 and spart["items"][0]["id"] == a2_id
        spage = (await c.get(f"/api/v1/trainer/games/assignments?search={sfx}&page=1&pageSize=2", headers=headers)).json()["data"]
        assert len(spage["items"]) == 2 and spage["total"] == 7
