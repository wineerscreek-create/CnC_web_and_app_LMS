"""Render Cron Job entrypoint for automatic semester progression.

Usage (configure as a Render Cron Job — zero public HTTP trigger needed):
    Command: python -m app.jobs.run_semester_auto_progression
    Root directory: apps/api
    Env vars: DATABASE_URL (cnc_lms_app), REDIS_URL, JWT_SECRET, USE_POSTGRES=true
"""
from __future__ import annotations

import asyncio
import json
import sys

from app.db.postgres import close_postgres
from app.services.semester_lifecycle_service import run_auto_progression_sweep


async def main() -> int:
    try:
        summary = await run_auto_progression_sweep(limit=500)
        print(json.dumps({"job": "semester_auto_progression", "status": "ok", "summary": summary}))
        return 0 if summary.get("errors", 0) == 0 else 1
    except Exception as exc:
        print(
            json.dumps({
                "job": "semester_auto_progression",
                "status": "error",
                "error_type": type(exc).__name__,
                "error": str(exc),
            }),
            file=sys.stderr,
        )
        return 1
    finally:
        await close_postgres()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
