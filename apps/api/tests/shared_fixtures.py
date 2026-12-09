"""Shared pytest fixtures for the API test suite.

Loaded for every test run through ``-p tests.shared_fixtures`` in ``pytest.ini``.
This is deliberately *not* a ``conftest.py``: developers may keep their own local
(untracked) conftest.py, and fixtures defined there still take precedence over
the ones here, so nothing local breaks.

Everything here only touches the throwaway test database and Redis that the
suite runs against (see docs/local-development.md). No real account is used.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.redis_client import K
from app.core.security import create_access_token
from app.db.postgres import get_pg_connection

# Fixed ids some tests use directly for "their" institutions.
BASELINE_INSTITUTION_ID = uuid.UUID("9caf9546-65e8-5f1a-87f7-02ce97c3a245")
SECOND_INSTITUTION_ID = uuid.UUID("5a1ba6f9-bc13-444b-8801-6abd2c4a9b01")
BASELINE_DEPARTMENT_CODE = "TEST-BASE-DEPT"


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "production_data: checks records that exist only in a real production database "
        "(e.g. Arya College accounts). CI deselects them with -m 'not production_data'.",
    )


@pytest.fixture(autouse=True)
def _fresh_redis_client():
    """pytest-asyncio gives every test its own event loop. A Redis client cached by
    an earlier test is bound to that test's (closed) loop, which breaks the next
    test with "attached to a different loop". Drop the cached client around each test."""
    import app.core.redis_client as rc

    settings.USE_POSTGRES = True
    rc._client = None
    yield
    rc._client = None


async def _ensure_institution(conn, inst_id: uuid.UUID, name: str, code: str) -> None:
    await conn.execute(
        "INSERT INTO institutions (id, name, code) VALUES ($1, $2, $3) ON CONFLICT (id) DO NOTHING",
        inst_id, name, code,
    )


async def _ensure_user(conn, role: str, inst_id: uuid.UUID, dept_id: uuid.UUID | None) -> uuid.UUID:
    email = f"baseline-{role.lower()}@example.test"
    user_id = await conn.fetchval("SELECT id FROM users WHERE email = $1", email)
    if user_id:
        return user_id
    return await conn.fetchval(
        "INSERT INTO users (email, password_hash, name, role, status, institution_id, department_id) "
        "VALUES ($1, 'not-a-real-hash', $2, $3, 'ACTIVE', $4, $5) RETURNING id",
        email, f"Baseline {role.title()}", role, inst_id, dept_id,
    )


async def _clear_test_rate_limits() -> None:
    """Login and other rate limits are keyed by IP; every test client shares one
    address, so counters from earlier tests would block later logins."""
    from app.core.redis_client import get_redis

    redis = get_redis()
    for pattern in ("rate:*", "login:failed:*", "login:lock:*"):
        keys = [k async for k in redis.scan_iter(match=pattern, count=500)]
        if keys:
            await redis.delete(*keys)


@pytest_asyncio.fixture(autouse=True)
async def _close_pools_after_test() -> AsyncIterator[None]:
    """Each test runs on its own event loop. Close the Postgres pool and Redis client
    inside that loop when the test ends, so connections are not leaked (otherwise the
    server eventually refuses with "too many clients")."""
    yield
    import app.core.redis_client as rc
    import app.db.postgres as pg

    if pg._pool is not None:
        try:
            await pg._pool.close()
        except Exception:
            pass
        pg._pool = None
    if rc._client is not None:
        try:
            await rc._client.aclose()
        except Exception:
            pass
        rc._client = None


@pytest_asyncio.fixture(autouse=True)
async def baseline_data(_close_pools_after_test) -> dict[str, uuid.UUID]:
    """Minimal reference data many tests assume exists ("any institution", "any
    trainer", "any student", "any course"). Idempotent: it only inserts what is missing."""
    await _clear_test_rate_limits()
    async with get_pg_connection() as conn:
        await _ensure_institution(conn, BASELINE_INSTITUTION_ID, "Test Baseline Institute", "TEST-BASE-INST")
        await _ensure_institution(conn, SECOND_INSTITUTION_ID, "Test Second Institute", "TEST-SECOND-INST")
        dept_id = await conn.fetchval(
            "SELECT id FROM departments WHERE institution_id = $1 AND code = $2",
            BASELINE_INSTITUTION_ID, BASELINE_DEPARTMENT_CODE,
        )
        if not dept_id:
            dept_id = await conn.fetchval(
                "INSERT INTO departments (institution_id, name, code) VALUES ($1, 'Test Department', $2) RETURNING id",
                BASELINE_INSTITUTION_ID, BASELINE_DEPARTMENT_CODE,
            )
        trainer_id = await _ensure_user(conn, "TRAINER", BASELINE_INSTITUTION_ID, dept_id)
        student_id = await _ensure_user(conn, "STUDENT", BASELINE_INSTITUTION_ID, dept_id)
        await conn.execute(
            "INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id) "
            "VALUES ($1, 'BASE-001', $2, $3) ON CONFLICT (user_id) DO NOTHING",
            student_id, BASELINE_INSTITUTION_ID, dept_id,
        )
        if not await conn.fetchval("SELECT 1 FROM courses LIMIT 1"):
            await conn.execute(
                "INSERT INTO courses (title, slug, code) VALUES "
                "('Test Baseline Course', 'test-baseline-course', 'TEST-BASE-COURSE') ON CONFLICT DO NOTHING"
            )
    return {
        "institution_id": BASELINE_INSTITUTION_ID,
        "department_id": dept_id,
        "trainer_id": trainer_id,
        "student_id": student_id,
    }


async def _session_token(user_id: uuid.UUID, role: str, college_id, dept_id) -> str:
    from app.core.redis_client import get_redis

    sid = uuid.uuid4().hex
    await get_redis().set(K.session(str(user_id), sid), "test", ex=3600)
    token, _ = create_access_token(
        user_id=str(user_id),
        role=role,
        college_id=str(college_id) if college_id else None,
        department_id=str(dept_id) if dept_id else None,
        session_id=sid,
    )
    return token


async def _api_client(token: str | None) -> AsyncClient:
    from app.main import app

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1", headers=headers)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """Unauthenticated client. Paths include the /api/v1 prefix."""
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def trainer(baseline_data) -> AsyncIterator[AsyncClient]:
    """Client signed in as the baseline test trainer. Paths are relative to /api/v1."""
    token = await _session_token(
        baseline_data["trainer_id"], "TRAINER", baseline_data["institution_id"], baseline_data["department_id"]
    )
    async with await _api_client(token) as c:
        yield c


@pytest_asyncio.fixture
async def test_super_admin_id(baseline_data) -> uuid.UUID:
    """Id of a Super Admin row that exists only in the test database, for tests that
    call Super Admin endpoints directly (audit columns need a real actor row)."""
    async with get_pg_connection() as conn:
        admin_id = await _ensure_user(conn, "SUPER_ADMIN", BASELINE_INSTITUTION_ID, None)
        await conn.execute("UPDATE users SET institution_id = NULL WHERE id = $1", admin_id)
    return admin_id


@pytest_asyncio.fixture
async def super_admin(test_super_admin_id) -> AsyncIterator[AsyncClient]:
    """Client signed in as the test-database-only Super Admin."""
    token = await _session_token(test_super_admin_id, "SUPER_ADMIN", None, None)
    async with await _api_client(token) as c:
        yield c
