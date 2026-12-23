"""Tests for anonymous homepage Resume Analyzer (3/24h atomic Lua quota) & Course Recommender."""
import asyncio
import ipaddress
import uuid
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.redis_client import get_redis
from app.db.postgres import get_pg_connection
from app.main import app
from app.routers.services import _hash_ip

SAMPLE_RESUME = (
    b"Jane Doe\n"
    b"Summary: Experienced Backend Python Engineer skilled in Python, FastAPI, PostgreSQL, Docker, Redis, Git.\n"
    b"Experience: Built scalable REST APIs and microservices using Python and AWS.\n"
    b"Education: B.Tech Computer Science.\n"
    b"Skills: Python, SQL, Docker, Kubernetes, CI/CD.\n"
)


@pytest.mark.asyncio
async def test_public_resume_analyzer_20way_atomic_lua_quota_and_validation():
    ip_addr = f"203.0.113.{uuid.uuid4().int % 200 + 10}"
    headers = {"X-Forwarded-For": ip_addr}
    rl_key = f"rl:resume_anon:{_hash_ip(ip_addr)}"
    redis = get_redis()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Invalid extension, fake PDF, malformed DOCX -> 400 and quota stays 0
        bad_ext = await client.post(
            "/api/v1/services/public/resume-analyze",
            headers=headers,
            files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
        )
        assert bad_ext.status_code == 400, bad_ext.text

        bad_pdf = await client.post(
            "/api/v1/services/public/resume-analyze",
            headers=headers,
            files={"file": ("resume.pdf", b"not a real pdf file", "application/pdf")},
        )
        assert bad_pdf.status_code == 400, bad_pdf.text

        bad_docx = await client.post(
            "/api/v1/services/public/resume-analyze",
            headers=headers,
            files={
                "file": (
                    "resume.docx",
                    b"PK\x03\x04corrupted",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert bad_docx.status_code == 400, bad_docx.text

        q0 = await client.get("/api/v1/services/public/resume-quota", headers=headers)
        assert q0.status_code == 200
        assert q0.json()["data"]["used"] == 0
        assert q0.json()["data"]["remaining"] == 3

        # 2. Fire 20 simultaneous requests — atomic Lua must allow EXACTLY 3 and deny 17 with 429!
        async def _send():
            return await client.post(
                "/api/v1/services/public/resume-analyze?targetRole=senior-python-backend",
                headers=headers,
                files={"file": ("resume.txt", SAMPLE_RESUME, "text/plain")},
            )

        results = await asyncio.gather(*[_send() for _ in range(20)])
        statuses = sorted(r.status_code for r in results)
        assert statuses == [200] * 3 + [429] * 17, statuses

        denied = [r for r in results if r.status_code == 429]
        assert all(r.json().get("error", {}).get("code") == "LOGIN_REQUIRED" for r in denied)
        assert all(r.json().get("error", {}).get("details", {}).get("requiresLogin") is True for r in denied)

        # 3. TTL must ALWAYS be present and <= 86400s
        ttl = int(await redis.ttl(rl_key))
        assert 0 < ttl <= 86400, f"Expected TTL in (0, 86400], got {ttl}"

        # 4. Quota endpoint confirms 3/3 used
        q_after = await client.get("/api/v1/services/public/resume-quota", headers=headers)
        assert q_after.json()["data"]["used"] == 3
        assert q_after.json()["data"]["remaining"] == 0
        assert q_after.json()["data"]["requiresLogin"] is True

        # 5. Missing TTL self-healing inside real Redis Lua
        ip_heal = f"192.0.2.{uuid.uuid4().int % 200 + 10}"
        k_heal = f"rl:resume_anon:{_hash_ip(ip_heal)}"
        await redis.set(k_heal, "1")  # no TTL -> -1
        assert int(await redis.ttl(k_heal)) == -1
        r_heal = await client.post(
            "/api/v1/services/public/resume-analyze",
            headers={"X-Forwarded-For": ip_heal},
            files={"file": ("resume.txt", SAMPLE_RESUME, "text/plain")},
        )
        assert r_heal.status_code == 200
        healed_ttl = int(await redis.ttl(k_heal))
        assert 0 < healed_ttl <= 86400, f"Expected healed TTL, got {healed_ttl}"

        # 6. IPv6 canonical equivalence
        ip6_a = "2001:0db8:0000:0000:0000:0000:0000:0001"
        ip6_b = "2001:db8::1"
        assert _hash_ip(str(ipaddress.ip_address(ip6_a))) == _hash_ip(str(ipaddress.ip_address(ip6_b)))

        # 7. Redis unavailable -> fail closed HTTP 503
        class _DownRedis:
            async def eval(self, *args, **kwargs):
                raise ConnectionError("redis down")

            async def get(self, *args, **kwargs):
                raise ConnectionError("redis down")

        with patch("app.routers.services.get_redis", return_value=_DownRedis()):
            r_down = await client.post(
                "/api/v1/services/public/resume-analyze",
                headers={"X-Forwarded-For": ip_heal},
                files={"file": ("resume.txt", SAMPLE_RESUME, "text/plain")},
            )
            q_down = await client.get(
                "/api/v1/services/public/resume-quota",
                headers={"X-Forwarded-For": ip_heal},
            )
        assert r_down.status_code == 503
        assert q_down.status_code == 503


@pytest.mark.asyncio
async def test_public_course_recommendations_filters_and_no_persistence():
    sfx = uuid.uuid4().hex[:6]
    pub_id, unpub_id, del_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with get_pg_connection() as conn:
        await conn.execute(
            """
            INSERT INTO courses (id, slug, code, title, description, difficulty, duration_hours, category, status, deleted_at) VALUES
              ($1, $4, $7, 'Public Interview & Communication', 'Prepare for interviews and communication excellence.', 'Beginner', 12, 'Communication', 'PUBLISHED', NULL),
              ($2, $5, $8, 'Draft Interview Course SECRET_DRAFT', 'Prepare for interviews draft.', 'Beginner', 10, 'Communication', 'DRAFT', NULL),
              ($3, $6, $9, 'Deleted Interview Course SECRET_DEL', 'Prepare for interviews deleted.', 'Beginner', 10, 'Communication', 'PUBLISHED', NOW())
            """,
            pub_id, unpub_id, del_id,
            f"pub-rec-{sfx}", f"drf-rec-{sfx}", f"del-rec-{sfx}",
            f"PR_{sfx}", f"DR_{sfx}", f"DL_{sfx}",
        )

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Invalid input rejected
            bad = await client.post("/api/v1/services/public/course-recommendations", json={"educationLevel": ""})
            assert bad.status_code == 400

            # Valid anonymous request returns published course only
            res = await client.post(
                "/api/v1/services/public/course-recommendations",
                json={
                    "educationLevel": "Undergraduate Student",
                    "interestField": "Software Development",
                    "skillLevel": "Beginner",
                    "goal": "Prepare for interviews",
                },
            )
            assert res.status_code == 200, res.text
            data = res.json()["data"]
            assert data["storedPersonalData"] is False
            titles = [r["title"] for r in data["recommendations"]]
            assert "Public Interview & Communication" in titles
            assert "Draft Interview Course SECRET_DRAFT" not in titles
            assert "Deleted Interview Course SECRET_DEL" not in titles
            assert all(r["source"] == "platform" and r["href"].startswith("/courses/") for r in data["recommendations"])

            # Non-matching interest returns honest empty state
            empty_res = await client.post(
                "/api/v1/services/public/course-recommendations",
                json={
                    "educationLevel": "Undergraduate Student",
                    "interestField": "Other",
                    "otherInterest": "zzzzqqqqxxxx9999nonexistent",
                    "skillLevel": "Advanced",
                    "goal": "Learn for personal interest",
                },
            )
            assert empty_res.status_code == 200
            ed = empty_res.json()["data"]
            assert isinstance(ed["recommendations"], list)
    finally:
        async with get_pg_connection() as conn:
            await conn.execute("DELETE FROM courses WHERE id = ANY($1)", [pub_id, unpub_id, del_id])
