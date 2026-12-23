"""College-wise Course Duplication & Semester Separation Service.

Safely splits ``Soft Skill Arya Old`` per college/tenant into:
  - ``Soft Skill Arya Old 2029`` (existing course ID preserved — Semester 3)
  - ``Soft Skill Arya Old 2027`` (newly duplicated course — Semester 7)

Safety guarantees:
  - Dry-run supported at the transaction level (rolls back all writes).
  - Strictly idempotent: never creates duplicate courses, modules, lessons,
    trainers, student accounts, enrollments, payments, or invoices.
  - Per-college transaction boundary: failure in one college leaves zero
    partial state for that college.
  - Never copies data across institutions/tenants.
  - Never duplicates immutable historical student attempts, marks, attendance,
    certificates, or payment transactions.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

SOURCE_DEFAULT_TITLE = "Soft Skills - Arya Old"
TARGET_2029_TITLE = "Soft Skill Arya Old 2029"
TARGET_2027_TITLE = "Soft Skill Arya Old 2027"


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")


async def _detect_semester_authoritative(conn: Any, enrollment_row: dict[str, Any]) -> tuple[int | None, str]:
    """Resolve a student's authoritative semester without guessing from course name."""
    enr_sem = enrollment_row.get("current_semester")
    sp_sem = enrollment_row.get("sp_semester")
    batch_sem = enrollment_row.get("batch_semester")

    values = {int(v) for v in (enr_sem, sp_sem) if v is not None}
    if len(values) > 1:
        # Conflict between enrollment.current_semester and student_profiles.current_semester
        return None, f"ambiguous_mismatch(enrollment={enr_sem},profile={sp_sem})"
    if len(values) == 1:
        return next(iter(values)), "enrollment_and_or_profile"
    if batch_sem is not None:
        return int(batch_sem), "batch_semester"
    return None, "missing_semester"


async def audit_source_courses(conn: Any, source_title: str = SOURCE_DEFAULT_TITLE) -> dict[str, Any]:
    """Generate a read-only college-wise pre-migration audit report."""
    source_rows = await conn.fetch(
        """
        SELECT id, title, slug, code, semester_fee, visibility_mode,
               target_institution_ids, scheme_type, total_periods, status, published
        FROM courses
        WHERE deleted_at IS NULL
          AND (LOWER(TRIM(title)) = LOWER(TRIM($1)) OR LOWER(TRIM(title)) = LOWER(TRIM($2)))
        ORDER BY title ASC, created_at ASC
        """,
        source_title,
        TARGET_2029_TITLE,
    )

    if not source_rows:
        return {"found": False, "sourceTitle": source_title, "courses": [], "colleges": []}

    report_courses: list[dict[str, Any]] = []
    for c in source_rows:
        cid = c["id"]
        target_insts = list(c["target_institution_ids"] or [])

        # Discover all institutions linked to this course via enrollments OR target_institution_ids
        enr_inst_rows = await conn.fetch(
            "SELECT DISTINCT COALESCE(e.institution_id, u.institution_id) AS inst_id "
            "FROM enrollments e JOIN users u ON u.id = e.participant_user_id "
            "WHERE e.course_id = $1 AND COALESCE(e.institution_id, u.institution_id) IS NOT NULL",
            cid,
        )
        inst_ids = sorted({str(i) for i in target_insts} | {str(r["inst_id"]) for r in enr_inst_rows})

        module_cnt = await conn.fetchval("SELECT COUNT(*) FROM modules WHERE course_id = $1 AND deleted_at IS NULL", cid) or 0
        lesson_cnt = await conn.fetchval(
            "SELECT COUNT(*) FROM lessons l JOIN modules m ON m.id = l.module_id "
            "WHERE m.course_id = $1 AND m.deleted_at IS NULL AND l.deleted_at IS NULL",
            cid,
        ) or 0
        material_cnt = await conn.fetchval("SELECT COUNT(*) FROM class_materials WHERE course_id = $1 AND deleted_at IS NULL", cid) or 0
        recording_cnt = await conn.fetchval("SELECT COUNT(*) FROM class_recordings WHERE course_id = $1 AND deleted_at IS NULL", cid) or 0
        quiz_cnt = await conn.fetchval("SELECT COUNT(*) FROM quizzes WHERE course_id = $1", cid) or 0
        trainer_rows = await conn.fetch("SELECT DISTINCT trainer_user_id FROM course_trainers WHERE course_id = $1", cid)
        cta_rows = await conn.fetch("SELECT DISTINCT trainer_user_id, institution_id, department_id FROM course_trainer_assignments WHERE course_id = $1", cid)

        college_entries: list[dict[str, Any]] = []
        for inst_id_str in inst_ids:
            inst_uuid = uuid.UUID(inst_id_str)
            inst = await conn.fetchrow("SELECT id, name, code FROM institutions WHERE id = $1", inst_uuid)
            enrs = await conn.fetch(
                """
                SELECT e.id, e.participant_user_id, e.current_semester, e.batch_id,
                       sp.current_semester AS sp_semester,
                       b.semester AS batch_semester,
                       u.department_id
                FROM enrollments e
                JOIN users u ON u.id = e.participant_user_id
                LEFT JOIN student_profiles sp ON sp.user_id = e.participant_user_id
                LEFT JOIN batches b ON b.id = e.batch_id
                WHERE e.course_id = $1
                  AND COALESCE(e.institution_id, u.institution_id) = $2
                  AND u.deleted_at IS NULL
                """,
                cid,
                inst_uuid,
            )

            sem_counts: dict[str, int] = {}
            sem3_ids: list[str] = []
            sem7_ids: list[str] = []
            ambiguous: list[dict[str, Any]] = []

            for e in enrs:
                sem, reason = await _detect_semester_authoritative(conn, dict(e))
                if sem is None:
                    ambiguous.append({"studentUserId": str(e["participant_user_id"]), "reason": reason})
                    sem_counts["AMBIGUOUS"] = sem_counts.get("AMBIGUOUS", 0) + 1
                else:
                    sem_counts[str(sem)] = sem_counts.get(str(sem), 0) + 1
                    if sem == 3:
                        sem3_ids.append(str(e["participant_user_id"]))
                    elif sem == 7:
                        sem7_ids.append(str(e["participant_user_id"]))

            hod_rows = await conn.fetch(
                "SELECT id, name FROM users WHERE institution_id = $1 AND role::text = 'HOD' AND deleted_at IS NULL",
                inst_uuid,
            )
            admin_rows = await conn.fetch(
                "SELECT id, name FROM users WHERE institution_id = $1 AND role::text = 'ADMIN' AND deleted_at IS NULL",
                inst_uuid,
            )
            pay_cnt = await conn.fetchval(
                "SELECT COUNT(*) FROM payments WHERE course_id = $1 AND institution_id = $2",
                cid, inst_uuid,
            ) or 0

            college_entries.append({
                "institutionId": inst_id_str,
                "institutionName": inst["name"] if inst else "Unknown",
                "institutionCode": inst["code"] if inst else "",
                "totalEnrolled": len(enrs),
                "semesterCounts": sem_counts,
                "sem3StudentIds": sem3_ids,
                "sem7StudentIds": sem7_ids,
                "ambiguousStudents": ambiguous,
                "hodIds": [str(r["id"]) for r in hod_rows],
                "adminIds": [str(r["id"]) for r in admin_rows],
                "paymentTransactionCount": int(pay_cnt),
                "readyToMigrate": len(ambiguous) == 0,
            })

        report_courses.append({
            "courseId": str(cid),
            "title": c["title"],
            "slug": c["slug"],
            "code": c["code"],
            "semesterFee": float(c["semester_fee"]) if c["semester_fee"] is not None else None,
            "content": {
                "modules": int(module_cnt),
                "lessons": int(lesson_cnt),
                "materials": int(material_cnt),
                "recordings": int(recording_cnt),
                "quizzes": int(quiz_cnt),
            },
            "trainerIds": sorted({str(r["trainer_user_id"]) for r in trainer_rows}),
            "trainerAssignmentCount": len(cta_rows),
            "colleges": college_entries,
        })

    return {"found": True, "sourceTitle": source_title, "courses": report_courses}


async def split_course_for_college(
    conn: Any,
    *,
    source_course_id: uuid.UUID,
    institution_id: uuid.UUID,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Execute or dry-run the college-wise split inside a single transaction.

    - Renames source course to ``Soft Skill Arya Old 2029`` (preserving course ID).
    - Creates (or reuses) ``Soft Skill Arya Old 2027`` for this college.
    - Copies reusable content & staff assignments (same user IDs).
    - Enrolls ONLY authoritative Semester 7 students on ``Soft Skill Arya Old 2027``.
    - Leaves Semester 3 enrollments, payments, invoices, attendance, and attempts untouched.
    """
    src = await conn.fetchrow("SELECT * FROM courses WHERE id = $1 AND deleted_at IS NULL", source_course_id)
    if not src:
        return {"status": "SKIPPED", "reason": "source_course_not_found"}

    inst = await conn.fetchrow("SELECT id, name, code FROM institutions WHERE id = $1", institution_id)
    if not inst:
        return {"status": "SKIPPED", "reason": "institution_not_found"}

    # Check enrollments & detect ambiguity BEFORE writing anything
    enrs = await conn.fetch(
        """
        SELECT e.*, sp.current_semester AS sp_semester, b.semester AS batch_semester
        FROM enrollments e
        JOIN users u ON u.id = e.participant_user_id
        LEFT JOIN student_profiles sp ON sp.user_id = e.participant_user_id
        LEFT JOIN batches b ON b.id = e.batch_id
        WHERE e.course_id = $1
          AND COALESCE(e.institution_id, u.institution_id) = $2
          AND u.deleted_at IS NULL
        """,
        source_course_id,
        institution_id,
    )

    sem7_enrs: list[dict[str, Any]] = []
    sem3_count = 0
    ambiguous: list[dict[str, Any]] = []

    for e in enrs:
        sem, reason = await _detect_semester_authoritative(conn, dict(e))
        if sem is None:
            ambiguous.append({"studentUserId": str(e["participant_user_id"]), "reason": reason})
        elif sem == 7:
            sem7_enrs.append(dict(e))
        elif sem == 3:
            sem3_count += 1

    if ambiguous:
        return {
            "status": "STOPPED_AMBIGUOUS",
            "institutionId": str(institution_id),
            "institutionName": inst["name"],
            "ambiguousStudents": ambiguous,
            "message": "Migration halted for this college due to ambiguous semester mappings.",
        }

    inst_code_slug = _slugify(inst["code"] or str(institution_id)[:8])
    target_slug = f"{_slugify(TARGET_2027_TITLE)}-{inst_code_slug}"
    target_code = f"SSAO-2027-{inst_code_slug.upper()}"[:48]

    tx = conn.transaction()
    await tx.start()
    try:
        # 1. Rename existing course ID -> Soft Skill Arya Old 2029 (idempotent)
        if src["title"] != TARGET_2029_TITLE:
            await conn.execute(
                "UPDATE courses SET title = $1, updated_at = NOW() WHERE id = $2",
                TARGET_2029_TITLE,
                source_course_id,
            )

        # 2. Create or reuse Soft Skill Arya Old 2027 scoped to this college (idempotent)
        existing_2027 = await conn.fetchrow(
            "SELECT id FROM courses WHERE slug = $1 AND deleted_at IS NULL",
            target_slug,
        )
        created_new_course = False
        if existing_2027:
            new_course_id = existing_2027["id"]
        else:
            new_course_id = uuid.uuid4()
            created_new_course = True
            await conn.execute(
                """
                INSERT INTO courses (
                    id, title, slug, code, description, category, training_type,
                    fee, duration_hours, published, enrollment_open, status,
                    scheme_type, scheme_name, total_periods, period_label,
                    periods_config, payment_frequency, payment_config,
                    semester_fee, gst_rate, gst_inclusive, grace_period_days,
                    visibility_mode, target_institution_ids, portal_distribution,
                    allowed_enrollment_methods, thumbnail_url
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7,
                    $8, $9, $10, $11, $12,
                    $13, $14, $15, $16,
                    $17, $18, $19,
                    $20, $21, $22, $23,
                    'SELECTED_INSTITUTIONS', $24::uuid[], $25,
                    $26, $27
                )
                """,
                new_course_id, TARGET_2027_TITLE, target_slug, target_code,
                src.get("description"), src.get("category"), src.get("training_type"),
                src.get("fee") or 0, src.get("duration_hours") or 0,
                bool(src.get("published", True)), bool(src.get("enrollment_open", True)),
                src.get("status") or "PUBLISHED",
                src.get("scheme_type") or "SEMESTER", src.get("scheme_name") or "Semester 7 Scheme",
                int(src.get("total_periods") or 8), src.get("period_label") or "Semester",
                src.get("periods_config"), src.get("payment_frequency") or "SEMESTER", src.get("payment_config"),
                src.get("semester_fee") or 0, src.get("gst_rate") or 6.36,
                bool(src.get("gst_inclusive", True)), int(src.get("grace_period_days") or 7),
                [institution_id], src.get("portal_distribution"),
                src.get("allowed_enrollment_methods") or ["ADMIN", "SPOC", "SUPER_ADMIN"],
                src.get("thumbnail_url"),
            )

        # 3. Copy modules & lessons (idempotent by slug)
        modules_copied = 0
        lessons_copied = 0
        src_modules = await conn.fetch(
            "SELECT * FROM modules WHERE course_id = $1 AND deleted_at IS NULL ORDER BY order_index ASC",
            source_course_id,
        )
        for m in src_modules:
            new_mod_id = await conn.fetchval(
                "SELECT id FROM modules WHERE course_id = $1 AND slug = $2",
                new_course_id, m["slug"],
            )
            if not new_mod_id:
                new_mod_id = uuid.uuid4()
                await conn.execute(
                    """
                    INSERT INTO modules (id, course_id, title, slug, order_index, description)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (course_id, slug) DO NOTHING
                    """,
                    new_mod_id, new_course_id, m["title"], m["slug"], m["order_index"], m["description"],
                )
                modules_copied += 1
            src_lessons = await conn.fetch(
                "SELECT * FROM lessons WHERE module_id = $1 AND deleted_at IS NULL ORDER BY order_index ASC",
                m["id"],
            )
            for l in src_lessons:
                res = await conn.execute(
                    """
                    INSERT INTO lessons (id, module_id, title, slug, order_index, content_type, duration_minutes, content)
                    VALUES (gen_random_uuid(), $1, $2, $3, $4, $5, $6, $7)
                    ON CONFLICT (module_id, slug) DO NOTHING
                    """,
                    new_mod_id, l["title"], l["slug"], l["order_index"], l["content_type"], l["duration_minutes"], l["content"],
                )
                if res.endswith("1"):
                    lessons_copied += 1

        # 4. Copy trainer assignments (reusing exact existing user IDs, no duplicate accounts)
        trainers_copied = 0
        for tr in await conn.fetch("SELECT trainer_user_id FROM course_trainers WHERE course_id = $1", source_course_id):
            res = await conn.execute(
                """
                INSERT INTO course_trainers (course_id, trainer_user_id)
                VALUES ($1, $2)
                ON CONFLICT (course_id, trainer_user_id) DO NOTHING
                """,
                new_course_id, tr["trainer_user_id"],
            )
            if res.endswith("1"):
                trainers_copied += 1

        for cta in await conn.fetch(
            "SELECT trainer_user_id, department_id FROM course_trainer_assignments "
            "WHERE course_id = $1 AND (institution_id = $2 OR institution_id IS NULL)",
            source_course_id, institution_id,
        ):
            await conn.execute(
                """
                INSERT INTO course_trainer_assignments (course_id, trainer_user_id, institution_id, department_id)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (course_id, trainer_user_id, department_id) DO NOTHING
                """,
                new_course_id, cta["trainer_user_id"], institution_id, cta["department_id"],
            )

        # 5. Copy reusable class materials & recordings (idempotent by title + file_url)
        materials_copied = 0
        for cm in await conn.fetch(
            "SELECT * FROM class_materials WHERE course_id = $1 AND deleted_at IS NULL",
            source_course_id,
        ):
            exists = await conn.fetchval(
                "SELECT 1 FROM class_materials WHERE course_id = $1 AND title = $2 AND file_url = $3",
                new_course_id, cm["title"], cm["file_url"],
            )
            if not exists:
                await conn.execute(
                    """
                    INSERT INTO class_materials (
                        course_id, trainer_user_id, batch_id, title, description,
                        material_type, file_url, file_size_bytes, published
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                    """,
                    new_course_id, cm["trainer_user_id"], cm["batch_id"], cm["title"], cm["description"],
                    cm["material_type"], cm["file_url"], cm["file_size_bytes"], cm["published"],
                )
                materials_copied += 1

        recordings_copied = 0
        for cr in await conn.fetch(
            "SELECT * FROM class_recordings WHERE course_id = $1 AND deleted_at IS NULL",
            source_course_id,
        ):
            exists = await conn.fetchval(
                "SELECT 1 FROM class_recordings WHERE course_id = $1 AND title = $2 AND recording_url = $3",
                new_course_id, cr["title"], cr["recording_url"],
            )
            if not exists:
                await conn.execute(
                    """
                    INSERT INTO class_recordings (
                        course_id, trainer_user_id, batch_id, title, recording_url, duration_seconds, status
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    """,
                    new_course_id, cr["trainer_user_id"], cr["batch_id"], cr["title"],
                    cr["recording_url"], cr["duration_seconds"], cr["status"],
                )
                recordings_copied += 1

        # 6. Copy course_semester_configs (idempotent by unique constraint)
        for csc in await conn.fetch("SELECT * FROM course_semester_configs WHERE course_id = $1", source_course_id):
            await conn.execute(
                """
                INSERT INTO course_semester_configs (
                    course_id, semester_number, semester_name, academic_year,
                    start_date, end_date, payment_due_date, fee_amount, is_active
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                ON CONFLICT (course_id, semester_number, academic_year) DO NOTHING
                """,
                new_course_id, csc["semester_number"], csc["semester_name"], csc["academic_year"],
                csc["start_date"], csc["end_date"], csc["payment_due_date"], csc["fee_amount"], csc["is_active"],
            )

        # 6b. Copy reusable quiz definitions (NEVER copy quiz_attempts or assessment_reports)
        #     Skips soft-deleted quizzes and preserves full settings, timing, instructions, and creator.
        #     quiz_code is intentionally omitted because it carries a UNIQUE constraint.
        quizzes_copied = 0
        for qz in await conn.fetch(
            "SELECT * FROM quizzes WHERE course_id = $1 AND deleted_at IS NULL AND (institution_id = $2 OR institution_id IS NULL)",
            source_course_id, institution_id,
        ):
            exists = await conn.fetchval(
                "SELECT 1 FROM quizzes WHERE course_id = $1 AND title = $2 AND COALESCE(batch_id::text, '') = COALESCE($3::text, '') AND deleted_at IS NULL",
                new_course_id, qz["title"], qz["batch_id"],
            )
            if not exists:
                await conn.execute(
                    """
                    INSERT INTO quizzes (
                        institution_id, department_id, batch_id, course_id, creator_trainer_id,
                        title, description, instructions, kind, duration_minutes, max_score,
                        allow_retake, opens_at, closes_at, questions, settings, timing_mode,
                        connection_grace_seconds, status
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19)
                    """,
                    qz["institution_id"], qz["department_id"], qz["batch_id"], new_course_id, qz.get("creator_trainer_id"),
                    qz["title"], qz.get("description"), qz.get("instructions"), qz["kind"], qz["duration_minutes"], qz["max_score"],
                    qz["allow_retake"], qz["opens_at"], qz["closes_at"], qz["questions"], qz.get("settings"), qz.get("timing_mode"),
                    qz.get("connection_grace_seconds", 15), qz["status"],
                )
                quizzes_copied += 1

        # 7. Transition authoritative Semester 7 students:
        #    - Create/keep ACTIVE enrollment on Soft Skill Arya Old 2027
        #    - Deactivate (preserve!) original enrollment on Soft Skill Arya Old 2029
        #    So every student has EXACTLY ONE active course membership, with zero history deleted.
        sem7_enrolled = 0
        sem7_deactivated_on_2029 = 0
        for e in sem7_enrs:
            res = await conn.execute(
                """
                INSERT INTO enrollments (
                    participant_user_id, course_id, institution_id, department_id, batch_id,
                    current_semester, current_period, current_period_name,
                    enrollment_status, payment_status, access_status, activation_source
                )
                VALUES ($1, $2, $3, $4, $5, 7, 7, 'Semester 7', $6, $7, $8, 'COURSE_SPLIT_MIGRATION')
                ON CONFLICT (participant_user_id, course_id) DO NOTHING
                """,
                e["participant_user_id"], new_course_id, institution_id,
                e["department_id"], e["batch_id"],
                e["enrollment_status"], e["payment_status"], e["access_status"],
            )
            if res.endswith("1"):
                sem7_enrolled += 1

            deact = await conn.execute(
                """
                UPDATE enrollments
                SET enrollment_status = 'COMPLETED'::enrollment_status_enum,
                    access_status = 'INACTIVE'::access_status_enum,
                    deactivated_at = COALESCE(deactivated_at, NOW()),
                    deactivation_reason = 'MIGRATED_TO_SOFT_SKILL_ARYA_OLD_2027',
                    updated_at = NOW()
                WHERE id = $1
                  AND course_id = $2
                  AND enrollment_status::text = 'ACTIVE'
                """,
                e["id"],
                source_course_id,
            )
            if deact.endswith("1"):
                sem7_deactivated_on_2029 += 1

        result = {
            "status": "DRY_RUN_OK" if dry_run else "MIGRATED",
            "institutionId": str(institution_id),
            "institutionName": inst["name"],
            "sourceCourseId": str(source_course_id),
            "sourceCourseRenamedTo": TARGET_2029_TITLE,
            "newCourseId": str(new_course_id),
            "newCourseTitle": TARGET_2027_TITLE,
            "createdNewCourse": created_new_course,
            "sem3StudentsPreservedOn2029": sem3_count,
            "sem7StudentsEligible": len(sem7_enrs),
            "sem7EnrollmentsCreatedOn2027": sem7_enrolled,
            "sem7OriginalEnrollmentsDeactivatedOn2029": sem7_deactivated_on_2029,
            "modulesCopied": modules_copied,
            "lessonsCopied": lessons_copied,
            "quizzesCopied": quizzes_copied,
            "trainersCopied": trainers_copied,
            "materialsCopied": materials_copied,
            "recordingsCopied": recordings_copied,
            "historicalPaymentsDuplicated": 0,
            "historicalAttemptsDuplicated": 0,
        }

        if dry_run:
            await tx.rollback()
        else:
            await tx.commit()
        return result
    except Exception:
        await tx.rollback()
        raise
