"""Transactional correction of financial-record course associations after the
Arya Soft Skill course split:
  - Updates ONLY `course_id` on `payments` and `invoices` belonging to the
    461 Semester 7 students (whose `enrollments.course_id` is already
    `5c3e520b-d12d-4a80-819f-b7d09929c93b` — Soft Skill Arya Old 2027).
  - Leaves all 626 Semester 3 students' payments and invoices untouched on
    `5d92688c-44b8-41b7-b2f4-af87c482ae8f` (Soft Skill Arya Old 2029).
  - Preserves EVERY ID, invoice number, transaction ref, amount, GST field,
    status, verification detail, date, enrollment_id, and participant_user_id.
  - Verifies zero cross-cohort mismatches and identical global totals inside
    the same transaction before committing.

Usage:
  Dry-run (default, rolls back):
    python scripts/fix_arya_financial_course_associations.py

  Execute (commits only if every assertion passes):
    python scripts/fix_arya_financial_course_associations.py --execute --confirm-production
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

import asyncpg
from dotenv import load_dotenv

COURSE_2029_ID = uuid.UUID("5d92688c-44b8-41b7-b2f4-af87c482ae8f")
COURSE_2027_ID = uuid.UUID("5c3e520b-d12d-4a80-819f-b7d09929c93b")
ARYA_INSTITUTION_ID = uuid.UUID("39a363c8-635a-4a0b-b9c0-d0c51529774f")


async def _global_totals(conn: asyncpg.Connection) -> dict[str, str]:
    row = await conn.fetchrow(
        """
        SELECT
            (SELECT COUNT(*) FROM payments) AS pay_cnt,
            (SELECT COALESCE(SUM(amount), 0) FROM payments) AS pay_sum,
            (SELECT COUNT(*) FROM invoices) AS inv_cnt,
            (SELECT COALESCE(SUM(total_amount), 0) FROM invoices) AS inv_sum
        """
    )
    return {k: str(v) for k, v in dict(row).items()}


async def _cohort_summary(conn: asyncpg.Connection) -> dict[str, Any]:
    pay_rows = await conn.fetch(
        """
        SELECT course_id, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM payments
        WHERE course_id IN ($1, $2)
        GROUP BY course_id
        ORDER BY course_id
        """,
        COURSE_2029_ID,
        COURSE_2027_ID,
    )
    inv_rows = await conn.fetch(
        """
        SELECT course_id, COUNT(*) AS cnt, COALESCE(SUM(total_amount), 0) AS total
        FROM invoices
        WHERE course_id IN ($1, $2)
        GROUP BY course_id
        ORDER BY course_id
        """,
        COURSE_2029_ID,
        COURSE_2027_ID,
    )
    return {
        "payments": {str(r["course_id"]): {"count": int(r["cnt"]), "sum": str(r["total"])} for r in pay_rows},
        "invoices": {str(r["course_id"]): {"count": int(r["cnt"]), "sum": str(r["total"])} for r in inv_rows},
    }


async def run_fix(*, execute: bool) -> dict[str, Any]:
    load_dotenv(Path(__file__).resolve().parent.parent / "apps" / "api" / ".env")
    db_url = os.getenv("MIGRATION_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        raise RuntimeError("MIGRATION_DATABASE_URL / DATABASE_URL not configured")

    conn = await asyncpg.connect(db_url)
    try:
        tx = conn.transaction()
        await tx.start()
        try:
            db_info = await conn.fetchrow("SELECT current_database() AS db, current_user AS usr")
            before_global = await _global_totals(conn)
            before_cohort = await _cohort_summary(conn)

            # Lock & identify target payments owned by 2027 cohort enrollments
            target_payments = await conn.fetch(
                """
                SELECT p.id, p.enrollment_id, p.participant_user_id, p.institution_id,
                       p.semester, p.amount, p.currency, p.transaction_ref,
                       p.status::text AS status, p.verified_by, p.verified_at,
                       p.taxable_amount, p.gst_amount, p.gst_rate, p.invoice_id,
                       p.created_at
                FROM payments p
                JOIN enrollments e ON e.id = p.enrollment_id
                WHERE p.course_id = $1
                  AND e.course_id = $2
                  AND e.current_semester = 7
                  AND e.institution_id = $3
                  AND p.participant_user_id = e.participant_user_id
                ORDER BY p.id
                FOR UPDATE OF p
                """,
                COURSE_2029_ID,
                COURSE_2027_ID,
                ARYA_INSTITUTION_ID,
            )

            # Lock & identify target invoices owned by 2027 cohort enrollments
            target_invoices = await conn.fetch(
                """
                SELECT i.id, i.invoice_number, i.payment_id, i.enrollment_id,
                       i.participant_user_id, i.institution_id, i.semester_number,
                       i.taxable_amount, i.gst_rate, i.gst_amount, i.total_amount,
                       i.status, i.issued_at, i.created_at
                FROM invoices i
                JOIN enrollments e ON e.id = i.enrollment_id
                WHERE i.course_id = $1
                  AND e.course_id = $2
                  AND e.current_semester = 7
                  AND e.institution_id = $3
                  AND i.participant_user_id = e.participant_user_id
                ORDER BY i.id
                FOR UPDATE OF i
                """,
                COURSE_2029_ID,
                COURSE_2027_ID,
                ARYA_INSTITUTION_ID,
            )

            pay_ids = [r["id"] for r in target_payments]
            inv_ids = [r["id"] for r in target_invoices]

            if len(pay_ids) == 0 and len(inv_ids) == 0:
                already_done = True
            else:
                already_done = False
                if len(pay_ids) != 922 or len(inv_ids) != 922:
                    raise RuntimeError(
                        f"Unexpected target counts: payments={len(pay_ids)} (expected 922), "
                        f"invoices={len(inv_ids)} (expected 922)"
                    )

                upd_pay = await conn.execute(
                    """
                    UPDATE payments
                    SET course_id = $1, updated_at = NOW()
                    WHERE id = ANY($2::uuid[]) AND course_id = $3
                    """,
                    COURSE_2027_ID,
                    pay_ids,
                    COURSE_2029_ID,
                )
                if upd_pay != "UPDATE 922":
                    raise RuntimeError(f"Expected 'UPDATE 922' on payments, got '{upd_pay}'")

                upd_inv = await conn.execute(
                    """
                    UPDATE invoices
                    SET course_id = $1, updated_at = NOW()
                    WHERE id = ANY($2::uuid[]) AND course_id = $3
                    """,
                    COURSE_2027_ID,
                    inv_ids,
                    COURSE_2029_ID,
                )
                if upd_inv != "UPDATE 922":
                    raise RuntimeError(f"Expected 'UPDATE 922' on invoices, got '{upd_inv}'")

                # Field-by-field preservation check (zero altered values!)
                post_payments = await conn.fetch(
                    """
                    SELECT id, enrollment_id, participant_user_id, institution_id,
                           semester, amount, currency, transaction_ref,
                           status::text AS status, verified_by, verified_at,
                           taxable_amount, gst_amount, gst_rate, invoice_id,
                           created_at
                    FROM payments
                    WHERE id = ANY($1::uuid[])
                    ORDER BY id
                    """,
                    pay_ids,
                )
                if [dict(r) for r in post_payments] != [dict(r) for r in target_payments]:
                    raise RuntimeError("Payment field preservation check FAILED")

                post_invoices = await conn.fetch(
                    """
                    SELECT id, invoice_number, payment_id, enrollment_id,
                           participant_user_id, institution_id, semester_number,
                           taxable_amount, gst_rate, gst_amount, total_amount,
                           status, issued_at, created_at
                    FROM invoices
                    WHERE id = ANY($1::uuid[])
                    ORDER BY id
                    """,
                    inv_ids,
                )
                if [dict(r) for r in post_invoices] != [dict(r) for r in target_invoices]:
                    raise RuntimeError("Invoice field preservation check FAILED")

            # Assert zero cross-cohort mismatches across BOTH courses
            pay_mismatch = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM payments p
                JOIN enrollments e ON e.id = p.enrollment_id
                WHERE (p.course_id IN ($1, $2) OR e.course_id IN ($1, $2))
                  AND (p.course_id IS DISTINCT FROM e.course_id
                       OR p.participant_user_id IS DISTINCT FROM e.participant_user_id)
                """,
                COURSE_2029_ID,
                COURSE_2027_ID,
            )
            inv_mismatch = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM invoices i
                JOIN enrollments e ON e.id = i.enrollment_id
                WHERE (i.course_id IN ($1, $2) OR e.course_id IN ($1, $2))
                  AND (i.course_id IS DISTINCT FROM e.course_id
                       OR i.participant_user_id IS DISTINCT FROM e.participant_user_id)
                """,
                COURSE_2029_ID,
                COURSE_2027_ID,
            )
            link_mismatch = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM invoices i
                JOIN payments p ON p.id = i.payment_id
                WHERE (i.course_id IN ($1, $2) OR p.course_id IN ($1, $2))
                  AND (i.course_id IS DISTINCT FROM p.course_id
                       OR i.enrollment_id IS DISTINCT FROM p.enrollment_id
                       OR i.participant_user_id IS DISTINCT FROM p.participant_user_id)
                """,
                COURSE_2029_ID,
                COURSE_2027_ID,
            )
            if pay_mismatch or inv_mismatch or link_mismatch:
                raise RuntimeError(
                    f"Mismatch detected after update: pay_mismatch={pay_mismatch}, "
                    f"inv_mismatch={inv_mismatch}, link_mismatch={link_mismatch}"
                )

            after_global = await _global_totals(conn)
            after_cohort = await _cohort_summary(conn)
            if after_global != before_global:
                raise RuntimeError(f"Global totals changed! before={before_global}, after={after_global}")

            result = {
                "mode": "EXECUTE_COMMITTED" if execute else "DRY_RUN_ROLLED_BACK",
                "database": db_info["db"],
                "role": db_info["usr"],
                "alreadyApplied": already_done,
                "paymentsUpdatedTo2027": len(pay_ids),
                "invoicesUpdatedTo2027": len(inv_ids),
                "fieldPreservationVerified": True,
                "crossCohortPaymentMismatches": int(pay_mismatch),
                "crossCohortInvoiceMismatches": int(inv_mismatch),
                "invoicePaymentLinkMismatches": int(link_mismatch),
                "beforeGlobalTotals": before_global,
                "afterGlobalTotals": after_global,
                "beforeCohortSummary": before_cohort,
                "afterCohortSummary": after_cohort,
            }

            if execute:
                await tx.commit()
            else:
                await tx.rollback()
            return result
        except Exception:
            await tx.rollback()
            raise
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix Arya Soft Skill financial course associations.")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-production", action="store_true")
    args = parser.parse_args()
    if args.execute and not args.confirm_production:
        print("REFUSED: --execute requires --confirm-production", file=sys.stderr)
        return 2
    res = asyncio.run(run_fix(execute=args.execute))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
