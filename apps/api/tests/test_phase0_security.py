"""Phase 0 security fixes: regression tests.

Covers:
- 0.1  migration 044 disables only admin@eedilms.app; other Super Admins untouched.
- 0.2  WebSocket session checks (deny list, live session, revocation, inactive user,
       Redis outage) and messaging /ws refusing non-access tokens.
- 0.3  quiz WebSocket tokens need typ/aud/iss/exp; monitor-style token expires.
- 0.5  client_ip() honours TRUSTED_PROXY_HOPS.
- 0.6  fail-closed rate limits.
- 0.7  no hard-coded extra roles in _public_user().
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path

import jwt
import pytest
from starlette.requests import Request

from app.core.config import settings
from app.core.errors import RateLimited, Unauthenticated
from app.core.redis_client import K, get_redis

pytestmark = pytest.mark.asyncio

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


@pytest.fixture(autouse=True)
def setup_test_env():
    import app.core.redis_client as rc

    settings.USE_POSTGRES = True
    rc._client = None
    old_hops = settings.TRUSTED_PROXY_HOPS
    yield
    settings.TRUSTED_PROXY_HOPS = old_hops
    rc._client = None


def _request(headers: dict[str, str] | None = None, client: tuple[str, int] = ("10.0.0.9", 5000)) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw, "client": client})


# --------------------------------------------------------------------------- 0.1
async def test_migration_044_disables_only_seeded_admin():
    from app.db.postgres import get_pg_connection

    sql = (MIGRATIONS / "044_disable_legacy_seed_admin.sql").read_text()
    base = (MIGRATIONS / "000_base_schema.sql").read_text()
    code_lines = [ln for ln in base.splitlines() if not ln.strip().startswith("--")]
    assert not any("eedilms" in ln for ln in code_lines), "base schema must not seed admin@eedilms.app"

    other_email = f"phase0-active-sa-{uuid.uuid4().hex[:8]}@example.test"
    async with get_pg_connection() as conn:
        tr = conn.transaction()
        await tr.start()
        try:
            await conn.execute(
                """
                INSERT INTO users (email, password_hash, name, role, status)
                VALUES ('admin@eedilms.app', 'x', 'Legacy seed', 'SUPER_ADMIN', 'ACTIVE')
                ON CONFLICT (email) DO UPDATE SET status = 'ACTIVE'
                """
            )
            await conn.execute(
                "INSERT INTO users (email, password_hash, name, role, status) "
                "VALUES ($1, 'y', 'Real admin', 'SUPER_ADMIN', 'ACTIVE')",
                other_email,
            )
            await conn.execute(sql)
            seeded = await conn.fetchval("SELECT status::text FROM users WHERE email = 'admin@eedilms.app'")
            other = await conn.fetchval("SELECT status::text FROM users WHERE email = $1", other_email)
            assert seeded == "DISABLED"
            assert other == "ACTIVE"
            # Running it twice is harmless.
            await conn.execute(sql)
        finally:
            await tr.rollback()


# --------------------------------------------------------------------------- 0.2
async def _live_session(user_id: str, sid: str) -> None:
    await get_redis().setex(K.session(user_id, sid), 300, "fam")


async def test_ws_session_accepts_live_session(monkeypatch):
    from app.authz import guards
    from app.repositories.user_repo import UserRepository

    uid, sid = str(uuid.uuid4()), uuid.uuid4().hex

    async def fake_get(_uid):
        return {"id": uid, "role": "STUDENT", "status": "ACTIVE", "account_access_status": "ACTIVE"}

    monkeypatch.setattr(UserRepository, "get_by_id", staticmethod(fake_get))
    await _live_session(uid, sid)
    user = await guards.verify_ws_token_session({"sub": uid, "sid": sid, "iat": int(time.time())})
    assert user["id"] == uid


@pytest.mark.parametrize("case", ["no_sid", "no_session", "denylisted", "revoked", "inactive", "frozen"])
async def test_ws_session_rejects(monkeypatch, case):
    from app.authz import guards
    from app.repositories.user_repo import UserRepository

    uid, sid, jti = str(uuid.uuid4()), uuid.uuid4().hex, uuid.uuid4().hex
    now = int(time.time())
    status = "DISABLED" if case == "inactive" else "ACTIVE"
    access = "FROZEN" if case == "frozen" else "ACTIVE"

    async def fake_get(_uid):
        return {"id": uid, "role": "STUDENT", "status": status, "account_access_status": access}

    monkeypatch.setattr(UserRepository, "get_by_id", staticmethod(fake_get))
    redis = get_redis()
    if case != "no_session":
        await _live_session(uid, sid)
    if case == "denylisted":
        await redis.setex(K.denylist(jti), 300, "1")
    if case == "revoked":
        await redis.setex(K.user_revoked_at(uid), 300, str(now + 10))

    payload = {"sub": uid, "sid": "" if case == "no_sid" else sid, "jti": jti, "iat": now}
    with pytest.raises(Unauthenticated):
        await guards.verify_ws_token_session(payload)


async def test_ws_session_fails_closed_when_redis_down(monkeypatch):
    from app.authz import guards

    class Broken:
        async def exists(self, *_a, **_k):
            raise ConnectionError("redis down")

    monkeypatch.setattr(guards, "get_redis", lambda: Broken())
    with pytest.raises(Unauthenticated):
        await guards.verify_ws_token_session({"sub": str(uuid.uuid4()), "sid": "s", "iat": 0})


def test_messaging_ws_rejects_non_access_token():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    from app.core.security import create_purpose_token
    from app.routers.messaging import router

    app = FastAPI()
    app.include_router(router)
    reset_token = create_purpose_token(user_id=str(uuid.uuid4()), purpose="reset", ttl_minutes=5)
    with TestClient(app) as client:
        with client.websocket_connect("/messaging/ws") as ws:
            ws.send_json({"type": "auth", "token": reset_token})
            msg = ws.receive_json()
            assert msg["type"] == "error"
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()


def test_live_class_ws_has_no_token_query_param():
    from app.routers.live_classes import websocket_endpoint
    import inspect

    assert "token" not in inspect.signature(websocket_endpoint).parameters


# --------------------------------------------------------------------------- 0.3
def _quiz_claims(**over):
    now = int(time.time())
    claims = {
        "sub": str(uuid.uuid4()), "sid": "s", "quiz_id": str(uuid.uuid4()), "role": "trainer",
        "typ": "quiz_ws", "iss": "skillsharp-lms", "aud": "quiz-system", "iat": now, "exp": now + 600,
    }
    claims.update(over)
    return {k: v for k, v in claims.items() if v is not None}


def _enc(claims):
    return jwt.encode(claims, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def test_quiz_token_valid():
    from app.core.security import decode_quiz_ws_token

    assert decode_quiz_ws_token(_enc(_quiz_claims()))["typ"] == "quiz_ws"


@pytest.mark.parametrize(
    "over",
    [
        {"typ": None},  # old token with no type
        {"typ": "access"},
        {"aud": "something-else"},
        {"iss": "attacker"},
        {"exp": None},  # never-expiring token (old monitor token)
        {"exp": int(time.time()) - 5},
    ],
)
def test_quiz_token_rejected(over):
    from app.core.security import decode_quiz_ws_token

    with pytest.raises(Unauthenticated):
        decode_quiz_ws_token(_enc(_quiz_claims(**over)))


def test_access_token_cannot_open_quiz_socket():
    from app.core.security import create_access_token, decode_quiz_ws_token

    token, _ = create_access_token(
        user_id=str(uuid.uuid4()), role="STUDENT", college_id=None, department_id=None, session_id="s"
    )
    with pytest.raises(Unauthenticated):
        decode_quiz_ws_token(token)


def test_monitor_token_ttl_is_eight_hours():
    from app.core.security import MONITOR_TOKEN_TTL_HOURS

    assert MONITOR_TOKEN_TTL_HOURS == 8


# --------------------------------------------------------------------------- 0.5
@pytest.mark.parametrize(
    "hops,header,expected",
    [
        (0, "1.1.1.1, 2.2.2.2", "1.1.1.1"),  # legacy behaviour
        (1, "6.6.6.6, 1.1.1.1", "1.1.1.1"),  # forged left entry ignored
        (2, "6.6.6.6, 1.1.1.1, 10.0.0.2", "1.1.1.1"),
        (2, "1.1.1.1", "10.0.0.9"),  # fewer entries than proxies: use peer
        (1, None, "10.0.0.9"),
    ],
)
def test_client_ip(hops, header, expected):
    from app.core.request_ip import client_ip

    settings.TRUSTED_PROXY_HOPS = hops
    headers = {"x-forwarded-for": header} if header else {}
    assert client_ip(_request(headers)) == expected


# --------------------------------------------------------------------------- 0.6
async def test_rate_limit_fail_closed_vs_open(monkeypatch):
    from app.services import rate_limit

    def broken():
        raise ConnectionError("redis down")

    monkeypatch.setattr(rate_limit, "get_redis", broken)
    await rate_limit.enforce_rate_limit("t-open", "x", "1/minute")  # fail open: no error
    with pytest.raises(RateLimited):
        await rate_limit.enforce_rate_limit("t-closed", "x", "1/minute", fail_closed=True)


async def test_rate_limit_blocks_after_limit():
    from app.services import rate_limit

    subject = uuid.uuid4().hex
    await rate_limit.enforce_rate_limit("t-limit", subject, "2/minute", fail_closed=True)
    await rate_limit.enforce_rate_limit("t-limit", subject, "2/minute", fail_closed=True)
    with pytest.raises(RateLimited):
        await rate_limit.enforce_rate_limit("t-limit", subject, "2/minute", fail_closed=True)


# --------------------------------------------------------------------------- 0.7
def test_public_user_has_no_hardcoded_trainer_role():
    from app.routers.auth import _public_user

    out = _public_user({"id": str(uuid.uuid4()), "email": "winfred@gmail.com", "role": "STUDENT"})
    assert out["availableRoles"] == ["STUDENT"]
