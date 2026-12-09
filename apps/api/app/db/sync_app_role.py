"""Set the runtime database role's password from DATABASE_URL.

Run as a one-off task after the first migration (which creates the role
``cnc_lms_app`` without a password):

    python -m app.db.sync_app_role

It connects with MIGRATION_DATABASE_URL (the schema owner) and sets the
password of the user named in DATABASE_URL to the password in DATABASE_URL.
Both URLs come from the environment (Secrets Manager on AWS), so the password
is never typed into a terminal, a command line or a log. Running it again
with an unchanged DATABASE_URL is harmless; it is also how you rotate the
password: change DATABASE_URL in the secret, then run this.
"""
from __future__ import annotations

import asyncio
from urllib.parse import unquote, urlparse

import asyncpg

from app.core.config import normalize_postgres_url, settings
from app.core.logging import get_logger
from app.db.postgres import _pg_connect_kwargs, describe_pg_url

log = get_logger("app.sync_app_role")


def _runtime_credentials() -> tuple[str, str]:
    parsed = urlparse(normalize_postgres_url(settings.DATABASE_URL) or "")
    user = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    if not user or not password:
        raise SystemExit("DATABASE_URL must include the runtime user and its password.")
    return user, password


async def sync_app_role_password() -> str:
    """Set the runtime role's password; returns the role name (never the password)."""
    if not settings.MIGRATION_DATABASE_URL:
        raise SystemExit("MIGRATION_DATABASE_URL (the schema owner) is required.")
    user, password = _runtime_credentials()
    owner = unquote(urlparse(normalize_postgres_url(settings.MIGRATION_DATABASE_URL) or "").username or "")
    if user == owner:
        raise SystemExit("DATABASE_URL must use a different user from MIGRATION_DATABASE_URL.")

    dsn, kwargs = _pg_connect_kwargs(settings.MIGRATION_DATABASE_URL)
    log.info("sync_app_role_connecting", extra=describe_pg_url(dsn))
    conn = await asyncpg.connect(dsn=dsn, timeout=15.0, **kwargs)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", user)
        if not exists:
            raise SystemExit(f"Role {user!r} does not exist yet. Run the migrations first.")
        # DDL cannot take bind parameters, so let PostgreSQL quote both values.
        statement = await conn.fetchval("SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', $1::text, $2::text)", user, password)
        await conn.execute(statement)
    finally:
        await conn.close()
    log.info("sync_app_role_done", extra={"role": user})
    return user


if __name__ == "__main__":
    from app.core.logging import configure_logging

    configure_logging()
    role = asyncio.run(sync_app_role_password())
    print(f"Password set for database role {role}.")
