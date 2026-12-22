"""Tests for game-specific CSV schema, template download, and validator round-trip."""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.db.postgres import get_pg_connection
from app.main import app
from tests.shared_fixtures import _session_token


@pytest.mark.asyncio
async def test_game_csv_templates_validate_and_version_cleanly(baseline_data):
    sfx = uuid.uuid4().hex[:6]
    tr_id = baseline_data["trainer_id"]
    inst_id = baseline_data["institution_id"]
    dept_id = baseline_data["department_id"]
    tok = await _session_token(tr_id, "TRAINER", inst_id, dept_id)
    headers = {"Authorization": f"Bearer {tok}"}

    async with get_pg_connection() as conn:
        # Ensure at least one evaluation parameter exists (empty CI DB safe)
        existing_param = await conn.fetchval("SELECT code FROM evaluation_parameters ORDER BY code LIMIT 1")
        if not existing_param:
            param_code = f"TST{sfx[:3].upper()}"
            await conn.execute(
                """
                INSERT INTO evaluation_parameters (code, label, pillar, description, weight)
                VALUES ($1, 'Test Parameter', 'COMMUNICATION', 'CI test parameter', 1.0)
                ON CONFLICT (code) DO NOTHING
                """,
                param_code,
            )
            existing_param = param_code

        games = await conn.fetch("SELECT id, code, title FROM games WHERE status = 'PUBLISHED' ORDER BY code")
        if not games:
            # Seed representative game types on an empty CI database
            seed_games = [
                (f"email-escape-{sfx}", "Email Escape", "Communication"),
                (f"reading-detective-{sfx}", "Reading Detective", "Reading"),
                (f"read-escape-{sfx}", "Read and Escape", "Escape"),
            ]
            for gcode, gtitle, gcat in seed_games:
                await conn.execute(
                    """
                    INSERT INTO games (id, code, title, description, category, status, supported_parameters)
                    VALUES ($1, $2, $3, 'CI test game', $4, 'PUBLISHED', $5)
                    """,
                    uuid.uuid4(),
                    gcode,
                    gtitle,
                    gcat,
                    [existing_param],
                )
            games = await conn.fetch("SELECT id, code, title FROM games WHERE status = 'PUBLISHED' ORDER BY code")
        assert len(games) > 0, "Expected at least one published game"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        for g in games:
            code = g["code"]
            sc = await c.get(f"/api/v1/trainer/games/{code}/csv-schema", headers=headers)
            assert sc.status_code == 200, f"Schema failed for {code}"
            sdata = sc.json()["data"]
            assert len(sdata["requiredColumns"]) == 9
            assert len(sdata["sampleRows"]) == 2
            assert sdata["validAnswers"]
            assert sdata["validDifficulties"]
            assert sdata["validEediParameters"]

            tpl = await c.get(f"/api/v1/trainer/games/{code}/csv-template", headers=headers)
            assert tpl.status_code == 200, f"Template failed for {code}"
            assert "text/csv" in tpl.headers.get("content-type", "")
            assert f"{code}_question_template.csv" in tpl.headers.get("content-disposition", "")

            # Round-trip downloaded template through validate-csv!
            val = await c.post(
                "/api/v1/trainer/games/validate-csv",
                headers=headers,
                files={"file": (f"{code}.csv", tpl.content, "text/csv")},
            )
            assert val.status_code == 200
            vdata = val.json()["data"]
            assert vdata["is_valid"] is True, f"Template for {code} failed validation: {vdata['errors']}"
            assert vdata["valid_count"] == 2
            assert vdata["invalid_count"] == 0

        # Invalid CSV checks
        bad_hdr = await c.post(
            "/api/v1/trainer/games/validate-csv",
            headers=headers,
            files={"file": ("bad.csv", b"foo,bar\n1,2\n", "text/csv")},
        )
        assert bad_hdr.status_code == 200 and bad_hdr.json()["data"]["is_valid"] is False
        assert "Missing required columns" in bad_hdr.json()["data"]["errors"][0]["message"]

        bad_row = await c.post(
            "/api/v1/trainer/games/validate-csv",
            headers=headers,
            files={
                "file": (
                    "bad_row.csv",
                    b"question,option_a,option_b,option_c,option_d,answer,tag,eedi_parameter,weight\n"
                    b"Q?,a,b,c,d,Z,Tag,BADPARAM,-1\n",
                    "text/csv",
                )
            },
        )
        br = bad_row.json()["data"]
        assert br["is_valid"] is False and br["invalid_count"] >= 3

        # Upload template creates a new immutable question-set version
        sample_code = games[0]["code"]
        tpl0 = await c.get(f"/api/v1/trainer/games/{sample_code}/csv-template", headers=headers)
        before_qs = (await c.get(f"/api/v1/trainer/games/{sample_code}/question-sets", headers=headers)).json()["data"]
        up = await c.post(
            f"/api/v1/trainer/games/{sample_code}/questions/csv",
            headers=headers,
            data={"title": f"Template Test {sfx}", "activate": "false"},
            files={"file": (f"{sample_code}.csv", tpl0.content, "text/csv")},
        )
        assert up.status_code == 200
        after_qs = (await c.get(f"/api/v1/trainer/games/{sample_code}/question-sets", headers=headers)).json()["data"]
        assert len(after_qs) == len(before_qs) + 1
