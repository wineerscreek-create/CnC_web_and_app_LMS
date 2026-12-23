"""Minimal, transactional course split for Arya College of Engineering and IT:
  - Renames existing course `5d92688c-44b8-41b7-b2f4-af87c482ae8f`
    ("Soft Skills - Arya Old") -> "Soft Skill Arya Old 2029" (same course ID).
  - Creates ONE new course: "Soft Skill Arya Old 2027" (same institution,
    reused course-level configuration, same existing trainer user IDs).
  - Updates ONLY `enrollments.course_id` for the 461 Semester 7 students,
    preserving enrollment IDs, student IDs, institution ID, department ID,
    batch ID, semester number, enrollment_status, access_status, payment_status.
  - Leaves ALL 626 Semester 3 enrollments untouched on the original course.
  - Leaves ALL payments, invoices, assessments, quiz attempts, attendance,
    modules, lessons, materials, recordings, quizzes, and user accounts untouched.
  - Does NOT modify batch assignments (no 2028/2038 batches exist).

Usage:
  Dry-run (default, rolls back):
    python scripts/migrate_arya_soft_skill_minimal.py

  Execute (commits only if every assertion passes):
    python scripts/migrate_arya_soft_skill_minimal.py --execute --confirm-production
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

SOURCE_COURSE_ID = uuid.UUID("5d92688c-44b8-41b7-b2f4-af87c482ae8f")
ARYA_INSTITUTION_ID = uuid.UUID("39a363c8-635a-4a0b-b9c0-d0c51529774f")
TARGET_2029_TITLE = "Soft Skill Arya Old 2029"
TARGET_2027_TITLE = "Soft Skill Arya Old 2027"
TARGET_2027_SLUG = "soft-skill-arya-old-2027-aceit"
TARGET_2027_CODE = "SSAO-2027-ACEIT"


async def _snapshot_counts(conn: asyncpg.Connection) -> dict[str, Any]:
    return {
        "payments_total": await conn.fetchval("SELECT COUNT(*) FROM payments"),
        "payments_on_source": await conn.fetchval(
            "SELECT COUNT(*) FROM payments WHERE course_id = $1", SOURCE_COURSE_ID
        ),
        "invoices_total": await conn.fetchval("SELECT COUNT(*) FROM invoices"),
        "invoices_on_source": await conn.fetchval(
            "SELECT COUNT(*) FROM invoices WHERE course_id = $1", SOURCE_COURSE_ID
        ),
        "assessments_total": await conn.fetchval("SELECT COUNT(*) FROM assessment_reports"),
        "quiz_attempts_total": await conn.fetchval("SELECT COUNT(*) FROM quiz_attempts"),
        "attendance_total": await conn.fetchval("SELECT COUNT(*) FROM attendance_records"),
        "enrollments_total": await conn.fetchval("SELECT COUNT(*) FROM enrollments"),
        "users_total": await conn.fetchval("SELECT COUNT(*) FROM users"),
    }


async def run_migration(*, execute: bool) -> dict[str, Any]:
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
            before = await _snapshot_counts(conn)

            src = await conn.fetchrow(
                "SELECT * FROM courses WHERE id = $1 AND deleted_at IS NULL",
                SOURCE_COURSE_ID,
            )
            if not src:
                raise RuntimeError(f"Source course {SOURCE_COURSE_ID} not found")

            inst = await conn.fetchrow(
                "SELECT id, name, code FROM institutions WHERE id = $1",
                ARYA_INSTITUTION_ID,
            )
            if not inst:
                raise RuntimeError(f"Institution {ARYA_INSTITUTION_ID} not found")

            # Identify exact source trainers (user IDs only)
            src_trainers = await conn.fetch(
                "SELECT DISTINCT trainer_user_id FROM course_trainers WHERE course_id = $1 ORDER BY trainer_user_id",
                SOURCE_COURSE_ID,
            )
            src_trainer_ids = [r["trainer_user_id"] for r in src_trainers]

            # Record pre-change Sem 7 enrollment IDs & statuses to prove exact preservation
            pre_sem7 = await conn.fetch(
                """
                SELECT e.id, e.participant_user_id, e.institution_id, e.department_id,
                       e.batch_id, e.current_semester,
                       e.enrollment_status::text AS enr_status,
                       e.access_status::text AS acc_status,
                       e.payment_status::text AS pay_status
                FROM enrollments e
                JOIN users u ON u.id = e.participant_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = e.participant_user_id
                WHERE e.course_id = $1
                  AND COALESCE(e.institution_id, u.institution_id) = $2
                  AND e.current_semester = 7
                  AND COALESCE(sp.current_semester, 7) = 7
                  AND u.deleted_at IS NULL
                ORDER BY e.id
                """,
                SOURCE_COURSE_ID,
                ARYA_INSTITUTION_ID,
            )
            pre_sem7_ids = {r["id"] for r in pre_sem7}

            pre_sem3_cnt = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM enrollments e
                JOIN users u ON u.id = e.participant_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = e.participant_user_id
                WHERE e.course_id = $1
                  AND COALESCE(e.institution_id, u.institution_id) = $2
                  AND e.current_semester = 3
                  AND COALESCE(sp.current_semester, 3) = 3
                  AND u.deleted_at IS NULL
                """,
                SOURCE_COURSE_ID,
                ARYA_INSTITUTION_ID,
            )

            # Check whether this minimal migration has already been applied
            existing_2027 = await conn.fetchrow(
                "SELECT id, title, target_institution_ids FROM courses WHERE slug = $1 AND deleted_at IS NULL",
                TARGET_2027_SLUG,
            )

            if existing_2027:
                new_course_id = existing_2027["id"]
                created_new_course = False
            else:
                if pre_sem3_cnt != 626 or len(pre_sem7) != 461:
                    raise RuntimeError(
                        f"Unexpected pre-migration counts: sem3={pre_sem3_cnt} (expected 626), sem7={len(pre_sem7)} (expected 461)"
                    )
                new_course_id = uuid.uuid4()
                created_new_course = True

                # B1: Rename existing course ID -> Soft Skill Arya Old 2029
                await conn.execute(
                    "UPDATE courses SET title = $1, updated_at = NOW() WHERE id = $2",
                    TARGET_2029_TITLE,
                    SOURCE_COURSE_ID,
                )

                # B2: Create ONE new course -> Soft Skill Arya Old 2027
                await conn.execute(
                    """
                    INSERT INTO courses (
                        id, title, slug, code, description, category, training_type,
                        delivery_mode, duration_hours, fee, published, enrollment_open, status,
                        scheme_type, scheme_name, total_periods, period_label,
                        periods_config, payment_frequency, payment_config,
                        semester_fee, gst_rate, gst_inclusive, grace_period_days,
                        visibility_mode, target_institution_ids, portal_distribution,
                        allowed_enrollment_methods, thumbnail_url
                    )
                    VALUES (
                        $1, $2, $3, $4, $5, $6, $7,
                        $8, $9, $10, $11, $12, $13,
                        $14, $15, $16, $17,
                        $18, $19, $20,
                        $21, $22, $23, $24,
                        'SELECTED_INSTITUTIONS', $25::uuid[], $26,
                        $27, $28
                    )
                    """,
                    new_course_id,
                    TARGET_2027_TITLE,
                    TARGET_2027_SLUG,
                    TARGET_2027_CODE,
                    src.get("description"),
                    src.get("category"),
                    src.get("training_type"),
                    src.get("delivery_mode"),
                    src.get("duration_hours") or 0,
                    src.get("fee") or 0,
                    bool(src.get("published", True)),
                    bool(src.get("enrollment_open", True)),
                    src.get("status") or "PUBLISHED",
                    src.get("scheme_type") or "SEMESTER",
                    src.get("scheme_name") or "Standard Academic Scheme",
                    int(src.get("total_periods") or 8),
                    src.get("period_label") or "Semester",
                    src.get("periods_config"),
                    src.get("payment_frequency") or "PER_YEAR",
                    src.get("payment_config"),
                    src.get("semester_fee") or 0,
                    src.get("gst_rate") or 6.36,
                    bool(src.get("gst_inclusive", True)),
                    int(src.get("grace_period_days") or 7),
                    [ARYA_INSTITUTION_ID],
                    src.get("portal_distribution"),
                    src.get("allowed_enrollment_methods") or ["ADMIN", "SPOC", "SUPER_ADMIN"],
                    src.get("thumbnail_url"),
                )

                # B2: Copy existing trainer associations (same user IDs, no duplicate accounts)
                for tid in src_trainer_ids:
                    await conn.execute(
                        """
                        INSERT INTO course_trainers (course_id, trainer_user_id)
                        VALUES ($1, $2)
                        ON CONFLICT (course_id, trainer_user_id) DO NOTHING
                        """,
                        new_course_id,
                        tid,
                    )

                # B3: Update ONLY course_id on the 461 Sem 7 enrollments (preserve enrollment IDs & all other columns!)
                updated = await conn.execute(
                    """
                    UPDATE enrollments
                    SET course_id = $1, updated_at = NOW()
                    WHERE course_id = $2
                      AND id = ANY($3::uuid[])
                    """,
                    new_course_id,
                    SOURCE_COURSE_ID,
                    list(pre_sem7_ids),
                )
                if updated != "UPDATE 461":
                    raise RuntimeError(f"Expected 'UPDATE 461' on enrollments, got '{updated}'")

            # B6: Strict post-update verification inside the SAME transaction
            post_src = await conn.fetchrow(
                "SELECT id, title, target_institution_ids FROM courses WHERE id = $1", SOURCE_COURSE_ID
            )
            post_new = await conn.fetchrow(
                "SELECT id, title, target_institution_ids, visibility_mode FROM courses WHERE id = $1", new_course_id
            )
            if post_src["title"] != TARGET_2029_TITLE:
                raise RuntimeError(f"Source title mismatch: {post_src['title']}")
            if post_new["title"] != TARGET_2027_TITLE:
                raise RuntimeError(f"New title mismatch: {post_new['title']}")
            if list(post_new["target_institution_ids"] or []) != [ARYA_INSTITUTION_ID]:
                raise RuntimeError(f"New course institution mismatch: {post_new['target_institution_ids']}")

            src_sem3 = await conn.fetchval(
                "SELECT COUNT(*) FROM enrollments WHERE course_id = $1 AND current_semester = 3", SOURCE_COURSE_ID
            )
            src_sem7 = await conn.fetchval(
                "SELECT COUNT(*) FROM enrollments WHERE course_id = $1 AND current_semester = 7", SOURCE_COURSE_ID
            )
            new_sem3 = await conn.fetchval(
                "SELECT COUNT(*) FROM enrollments WHERE course_id = $1 AND current_semester = 3", new_course_id
            )
            new_sem7 = await conn.fetchval(
                "SELECT COUNT(*) FROM enrollments WHERE course_id = $1 AND current_semester = 7", new_course_id
            )
            cross_inst = await conn.fetchval(
                "SELECT COUNT(*) FROM enrollments WHERE course_id = $1 AND institution_id IS DISTINCT FROM $2",
                new_course_id,
                ARYA_INSTITUTION_ID,
            )
            if (src_sem3, src_sem7, new_sem3, new_sem7, cross_inst) != (626, 0, 0, 461, 0):
                raise RuntimeError(
                    f"Post-migration enrollment assertion failed: src_sem3={src_sem3}, src_sem7={src_sem7}, "
                    f"new_sem3={new_sem3}, new_sem7={new_sem7}, cross_inst={cross_inst}"
                )

            # Confirm exact enrollment IDs & attributes preserved on new course
            if created_new_course:
                post_sem7 = await conn.fetch(
                    """
                    SELECT id, participant_user_id, institution_id, department_id,
                           batch_id, current_semester,
                           enrollment_status::text AS enr_status,
                           access_status::text AS acc_status,
                           payment_status::text AS pay_status
                    FROM enrollments
                    WHERE course_id = $1
                    ORDER BY id
                    """,
                    new_course_id,
                )
                if [dict(r) for r in post_sem7] != [dict(r) for r in pre_sem7]:
                    raise RuntimeError("Sem 7 enrollment attribute/ID preservation check FAILED")

            new_trainer_ids = [
                r["trainer_user_id"]
                for r in await conn.fetch(
                    "SELECT DISTINCT trainer_user_id FROM course_trainers WHERE course_id = $1 ORDER BY trainer_user_id",
                    new_course_id,
                )
            ]
            if new_trainer_ids != src_trainer_ids:
                raise RuntimeError(f"Trainer mismatch: src={src_trainer_ids}, new={new_trainer_ids}")

            after = await _snapshot_counts(conn)
            if after != before:
                raise RuntimeError(f"Historical data count mismatch! before={before}, after={after}")

            result = {
                "mode": "EXECUTE_COMMITTED" if execute else "DRY_RUN_ROLLED_BACK",
                "database": db_info["db"],
                "role": db_info["usr"],
                "institutionId": str(ARYA_INSTITUTION_ID),
                "institutionName": inst["name"],
                "sourceCourseId": str(SOURCE_COURSE_ID),
                "sourceCourseTitle": post_src["title"],
                "newCourseId": str(new_course_id),
                "newCourseTitle": post_new["title"],
                "newCourseSlug": TARGET_2027_SLUG,
                "newCourseCode": TARGET_2027_CODE,
                "createdNewCourse": created_new_course,
                "sem3OnSource2029": int(src_sem3),
                "sem7OnSource2029": int(src_sem7),
                "sem3OnNew2027": int(new_sem3),
                "sem7OnNew2027": int(new_sem7),
                "crossCollegeAssignments": int(cross_inst),
                "enrollmentIdsPreserved": True,
                "trainersCopiedCount": len(new_trainer_ids),
                "batchAssignmentsModified": False,
                "beforeCounts": before,
                "afterCounts": after,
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
    parser = argparse.ArgumentParser(description="Minimal Arya Soft Skill course split.")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-production", action="store_true")
    args = parser.parse_args()
    if args.execute and not args.confirm_production:
        print("REFUSED: --execute requires --confirm-production", file=sys.stderr)
        return 2
    res = asyncio.run(run_migration(execute=args.execute))
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
