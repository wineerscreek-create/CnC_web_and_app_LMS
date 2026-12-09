"""The one-off task that sets the runtime DB role's password from DATABASE_URL."""
from __future__ import annotations

from urllib.parse import urlparse

import asyncpg
import pytest

from app.core.config import settings
from app.db import sync_app_role

pytestmark = pytest.mark.asyncio


async def test_sets_runtime_role_password(monkeypatch):
    owner_url = settings.MIGRATION_DATABASE_URL or settings.DATABASE_URL
    p = urlparse(owner_url)
    runtime_url = f"postgresql://cnc_lms_app:ci-only%27pw%40x@{p.hostname}:{p.port or 5432}{p.path}"
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", owner_url)
    monkeypatch.setattr(settings, "DATABASE_URL", runtime_url)

    assert await sync_app_role.sync_app_role_password() == "cnc_lms_app"

    conn = await asyncpg.connect(runtime_url)
    try:
        assert await conn.fetchval("SELECT current_user") == "cnc_lms_app"
    finally:
        await conn.close()


async def test_refuses_owner_as_runtime_user(monkeypatch):
    owner_url = settings.MIGRATION_DATABASE_URL or settings.DATABASE_URL
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", owner_url)
    monkeypatch.setattr(settings, "DATABASE_URL", owner_url)
    with pytest.raises(SystemExit):
        await sync_app_role.sync_app_role_password()
