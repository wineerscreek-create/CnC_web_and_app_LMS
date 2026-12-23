"""Safe, dry-run-by-default CLI for college-wise course duplication:
  Soft Skill Arya Old  ->  Soft Skill Arya Old 2029 (Semester 3, same course ID)
                        +  Soft Skill Arya Old 2027 (Semester 7, new duplicated course)

USAGE (read-only audit + dry run — safe default, writes NOTHING):
    python scripts/split_soft_skill_arya_old.py

EXECUTE (ONLY after explicit production approval & verified backup):
    python scripts/split_soft_skill_arya_old.py --execute --confirm-production
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

API_ROOT = Path(__file__).resolve().parent.parent / "apps" / "api"
sys.path.insert(0, str(API_ROOT))

from app.db.postgres import close_postgres, get_pg_connection  # noqa: E402
from app.services.course_split_service import (  # noqa: E402
    SOURCE_DEFAULT_TITLE,
    audit_source_courses,
    split_course_for_college,
)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and split Soft Skill Arya Old per college.")
    parser.add_argument("--source-title", default=SOURCE_DEFAULT_TITLE)
    parser.add_argument("--execute", action="store_true", help="Commit changes (default is dry-run rollback).")
    parser.add_argument("--confirm-production", action="store_true", help="Required alongside --execute.")
    args = parser.parse_args()

    if args.execute and not args.confirm_production:
        print("REFUSED: --execute requires --confirm-production.", file=sys.stderr)
        return 2

    dry_run = not args.execute

    try:
        async with get_pg_connection() as conn:
            audit = await audit_source_courses(conn, args.source_title)
            print("=== PRE-MIGRATION AUDIT ===")
            print(json.dumps(audit, indent=2))

            if not audit["found"]:
                print(f"No course found matching '{args.source_title}'. Nothing to do.")
                return 0

            results = []
            for c in audit["courses"]:
                cid = uuid.UUID(c["courseId"])
                for col in c["colleges"]:
                    res = await split_course_for_college(
                        conn,
                        source_course_id=cid,
                        institution_id=uuid.UUID(col["institutionId"]),
                        dry_run=dry_run,
                    )
                    results.append(res)

            print(f"\n=== {'DRY-RUN' if dry_run else 'EXECUTION'} RECONCILIATION ===")
            print(json.dumps(results, indent=2))
    finally:
        await close_postgres()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
