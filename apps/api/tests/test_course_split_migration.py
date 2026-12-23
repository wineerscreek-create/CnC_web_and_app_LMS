"""Automated tests for college-wise Soft Skill Arya Old -> 2029 (Sem 3) / 2027 (Sem 7) split."""
from __future__ import annotations

import uuid

import pytest

from app.core.config import settings
from app.db.postgres import get_pg_connection
from app.services.course_split_service import (
    TARGET_2027_TITLE,
    TARGET_2029_TITLE,
    audit_source_courses,
    split_course_for_college,
)

settings.USE_POSTGRES = True


@pytest.mark.asyncio
async def test_course_split_dry_run_execute_idempotent_and_tenant_isolated():
    sfx = uuid.uuid4().hex[:6]
    inst_a, inst_b = uuid.uuid4(), uuid.uuid4()
    dept_a, dept_b = uuid.uuid4(), uuid.uuid4()
    batch_s3, batch_s7 = uuid.uuid4(), uuid.uuid4()
    src_course_id, mod_id = uuid.uuid4(), uuid.uuid4()
    tr_id, stu_s3, stu_s7, stu_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute("INSERT INTO institutions (id, name, code) VALUES ($1, 'Arya A', $2), ($3, 'Other B', $4)", inst_a, f"AA_{sfx}", inst_b, f"OB_{sfx}")
        await conn.execute("INSERT INTO departments (id, institution_id, name, code) VALUES ($1, $2, 'CSE', $3), ($4, $5, 'IT', $6)", dept_a, inst_a, f"DA_{sfx}", dept_b, inst_b, f"DB_{sfx}")
        await conn.execute("INSERT INTO batches (id, institution_id, department_id, name, code, status, semester, capacity) VALUES ($1, $2, $3, '2025-2029', $4, 'ACTIVE', 3, 60), ($5, $2, $3, '2023-2027', $6, 'ACTIVE', 7, 60)", batch_s3, inst_a, dept_a, f"B29_{sfx}", batch_s7, f"B27_{sfx}")
        await conn.execute(
            "INSERT INTO courses (id, title, slug, code, semester_fee, visibility_mode, target_institution_ids) "
            "VALUES ($1, 'Soft Skills - Arya Old', $2, $3, 5850, 'SELECTED_INSTITUTIONS', $4::uuid[])",
            src_course_id, f"ssao-{sfx}", f"SSAO-{sfx}", [inst_a, inst_b],
        )
        await conn.execute("INSERT INTO modules (id, course_id, title, slug, order_index) VALUES ($1, $2, 'Mod 1', 'mod-1', 1)", mod_id, src_course_id)
        await conn.execute("INSERT INTO lessons (module_id, title, slug, order_index, content_type, content) VALUES ($1, 'Lesson 1', 'lesson-1', 1, 'text', 'Hello')", mod_id)
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Trainer', 'TRAINER', 'ACTIVE')", tr_id, inst_a, dept_a, f"tr_{sfx}@cs.test")
        await conn.execute("INSERT INTO course_trainers (course_id, trainer_user_id) VALUES ($1, $2)", src_course_id, tr_id)

        # Inst A: Sem 3 student + Sem 7 student
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Sem3 Student', 'STUDENT', 'ACTIVE')", stu_s3, inst_a, dept_a, f"s3_{sfx}@cs.test")
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, $2, $3, $4, $5, 3)", stu_s3, f"R3_{sfx}", inst_a, dept_a, batch_s3)
        await conn.execute("INSERT INTO enrollments (participant_user_id, course_id, institution_id, department_id, batch_id, current_semester, enrollment_status, access_status) VALUES ($1, $2, $3, $4, $5, 3, 'ACTIVE', 'ACTIVE')", stu_s3, src_course_id, inst_a, dept_a, batch_s3)

        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Sem7 Student', 'STUDENT', 'ACTIVE')", stu_s7, inst_a, dept_a, f"s7_{sfx}@cs.test")
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, batch_id, current_semester) VALUES ($1, $2, $3, $4, $5, 7)", stu_s7, f"R7_{sfx}", inst_a, dept_a, batch_s7)
        await conn.execute("INSERT INTO enrollments (participant_user_id, course_id, institution_id, department_id, batch_id, current_semester, enrollment_status, access_status) VALUES ($1, $2, $3, $4, $5, 7, 'ACTIVE', 'ACTIVE')", stu_s7, src_course_id, inst_a, dept_a, batch_s7)

        # Inst B student must never leak into Inst A's 2027 course
        await conn.execute("INSERT INTO users (id, institution_id, department_id, email, password_hash, name, role, status) VALUES ($1, $2, $3, $4, 'h', 'Other Inst Sem7', 'STUDENT', 'ACTIVE')", stu_b, inst_b, dept_b, f"sb_{sfx}@cs.test")
        await conn.execute("INSERT INTO student_profiles (user_id, roll_number, institution_id, department_id, current_semester) VALUES ($1, $2, $3, $4, 7)", stu_b, f"RB_{sfx}", inst_b, dept_b)
        await conn.execute("INSERT INTO enrollments (participant_user_id, course_id, institution_id, department_id, current_semester, enrollment_status, access_status) VALUES ($1, $2, $3, $4, 7, 'ACTIVE', 'ACTIVE')", stu_b, src_course_id, inst_b, dept_b)

        # 1. Dry run rolls back completely
        dry = await split_course_for_college(conn, source_course_id=src_course_id, institution_id=inst_a, dry_run=True)
        assert dry["status"] == "DRY_RUN_OK"
        assert dry["sem3StudentsPreservedOn2029"] == 1
        assert dry["sem7StudentsEligible"] == 1
        assert await conn.fetchval("SELECT title FROM courses WHERE id = $1", src_course_id) == "Soft Skills - Arya Old"

        # 2. Execute for Inst A
        run1 = await split_course_for_college(conn, source_course_id=src_course_id, institution_id=inst_a, dry_run=False)
        assert run1["status"] == "MIGRATED"
        assert run1["sourceCourseId"] == str(src_course_id)
        assert await conn.fetchval("SELECT title FROM courses WHERE id = $1", src_course_id) == TARGET_2029_TITLE
        new_cid = uuid.UUID(run1["newCourseId"])
        assert await conn.fetchval("SELECT title FROM courses WHERE id = $1", new_cid) == TARGET_2027_TITLE

        # Verify module & lesson IDs remapped cleanly to the new 2027 course (original untouched)
        new_mod_id = await conn.fetchval("SELECT id FROM modules WHERE course_id = $1 AND slug = 'mod-1'", new_cid)
        assert new_mod_id is not None and new_mod_id != mod_id
        new_lesson_cnt = await conn.fetchval("SELECT COUNT(*) FROM lessons WHERE module_id = $1 AND slug = 'lesson-1'", new_mod_id)
        assert new_lesson_cnt == 1

        # Only Inst A's Sem 7 student enrolled on 2027 course (NOT Sem 3, NOT Inst B)
        enrolled_ids = {str(r["participant_user_id"]) for r in await conn.fetch("SELECT participant_user_id FROM enrollments WHERE course_id = $1", new_cid)}
        assert enrolled_ids == {str(stu_s7)}

        # CRITICAL: Exactly ONE active course membership per student (history preserved, never deleted)
        s3_active = await conn.fetchval(
            "SELECT COUNT(*) FROM enrollments WHERE participant_user_id = $1 AND enrollment_status::text = 'ACTIVE'",
            stu_s3,
        )
        assert s3_active == 1
        s7_active = await conn.fetchval(
            "SELECT COUNT(*) FROM enrollments WHERE participant_user_id = $1 AND enrollment_status::text = 'ACTIVE'",
            stu_s7,
        )
        assert s7_active == 1
        s7_active_course = await conn.fetchval(
            "SELECT course_id FROM enrollments WHERE participant_user_id = $1 AND enrollment_status::text = 'ACTIVE'",
            stu_s7,
        )
        assert s7_active_course == new_cid
        s7_old_reason = await conn.fetchval(
            "SELECT deactivation_reason FROM enrollments WHERE participant_user_id = $1 AND course_id = $2",
            stu_s7, src_course_id,
        )
        assert s7_old_reason == "MIGRATED_TO_SOFT_SKILL_ARYA_OLD_2027"

        # 3. Idempotent re-run creates zero duplicates
        run2 = await split_course_for_college(conn, source_course_id=src_course_id, institution_id=inst_a, dry_run=False)
        assert run2["createdNewCourse"] is False
        assert run2["sem7EnrollmentsCreatedOn2027"] == 0
        assert run2["sem7OriginalEnrollmentsDeactivatedOn2029"] == 0
        assert run2["modulesCopied"] == 0
        assert run2["lessonsCopied"] == 0
        assert run2["quizzesCopied"] == 0
        assert run2["trainersCopied"] == 0

        # Audit confirms course is now 2029
        audit = await audit_source_courses(conn)
        assert audit["found"] is True
