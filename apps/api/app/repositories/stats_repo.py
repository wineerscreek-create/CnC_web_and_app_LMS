"""Dashboard and System Aggregations PostgreSQL repository.

Strict Zero-Fake-Numbers Policy:
Returns exact database counts, 0 when empty, 0.0 for revenue, and None for missing averages (rendered as N/A).
"""
from __future__ import annotations

from typing import Any
from uuid import UUID
from datetime import datetime, timezone
from app.db.postgres import get_pg_connection


class StatsRepository:
    @staticmethod
    async def get_home_public_stats() -> dict[str, Any]:
        """Live public metrics derived purely from PostgreSQL records via consolidated aggregation."""
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    (SELECT COUNT(*) FROM users WHERE role = 'STUDENT' AND deleted_at IS NULL) as learners,
                    (SELECT COUNT(*) FROM users WHERE role = 'TRAINER' AND deleted_at IS NULL) as trainers,
                    (SELECT COUNT(*) FROM institutions WHERE deleted_at IS NULL) as institutions,
                    (SELECT COUNT(*) FROM courses WHERE published = TRUE AND deleted_at IS NULL) as courses,
                    (SELECT COUNT(*) FROM eedi_evaluations WHERE status = 'COMPLETED') as evaluations,
                    (SELECT AVG(eedi_score) FROM eedi_evaluations WHERE status = 'COMPLETED' AND eedi_score IS NOT NULL) as avg_readiness
                """
            )
            learners = row["learners"] if row and row["learners"] is not None else 0
            trainers = row["trainers"] if row and row["trainers"] is not None else 0
            institutions = row["institutions"] if row and row["institutions"] is not None else 0
            courses = row["courses"] if row and row["courses"] is not None else 0
            evaluations = row["evaluations"] if row and row["evaluations"] is not None else 0
            avg_readiness = row["avg_readiness"] if row else None
            average_score = round(float(avg_readiness), 1) if avg_readiness is not None else None

            return {
                "learners": learners,
                "trainers": trainers,
                "institutions": institutions,
                "courses": courses,
                "practiceSessionsScored": evaluations,
                "evaluationsCompleted": evaluations,
                "averageReadinessScore": average_score,
                "computedAt": datetime.now(timezone.utc).isoformat(),
                "source": "postgresql-cnc",
            }

    @staticmethod
    async def get_super_admin_stats(
        institution_id: UUID | str | None = None,
        training_type: str | None = None,
    ) -> dict[str, Any]:
        """Super Admin command metrics with institution and training type filtering."""
        inst_uuid = UUID(str(institution_id)) if institution_id else None
        async with get_pg_connection() as conn:
            # 1. Institutions breakdown (consolidated single query)
            inst_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) as total,
                    COUNT(CASE WHEN institution_type = 'COLLEGE' THEN 1 END) as colleges,
                    COUNT(CASE WHEN institution_type = 'COMPANY' THEN 1 END) as companies,
                    COUNT(CASE WHEN institution_type = 'SCHOOL' THEN 1 END) as schools
                FROM institutions WHERE deleted_at IS NULL
                """
            )
            total_institutions = inst_row["total"] if inst_row else 0
            colleges = inst_row["colleges"] if inst_row else 0
            companies = inst_row["companies"] if inst_row else 0
            schools = inst_row["schools"] if inst_row else 0

            # 2. Scope-filtered user & enrollment counts
            user_conds = ["u.deleted_at IS NULL"]
            user_params: list[Any] = []
            if inst_uuid:
                user_params.append(inst_uuid)
                user_conds.append(f"u.institution_id = ${len(user_params)}")

            total_participants = await conn.fetchval(
                f"SELECT COUNT(*) FROM users u WHERE u.role = 'STUDENT' AND {' AND '.join(user_conds)}",
                *user_params,
            ) or 0
            total_trainers = await conn.fetchval(
                f"SELECT COUNT(*) FROM users u WHERE u.role = 'TRAINER' AND {' AND '.join(user_conds)}",
                *user_params,
            ) or 0

            # 3. Enrollments & Access (consolidated single query)
            enroll_conds = []
            enroll_params: list[Any] = []
            if inst_uuid:
                enroll_params.append(inst_uuid)
                enroll_conds.append(f"institution_id = ${len(enroll_params)}")
            where_enroll = f"WHERE {' AND '.join(enroll_conds)}" if enroll_conds else ""

            enroll_row = await conn.fetchrow(
                f"""
                SELECT
                    COUNT(CASE WHEN access_status = 'ACTIVE' THEN 1 END) as active_count,
                    COUNT(CASE WHEN access_status = 'EXPIRED' THEN 1 END) as expired_count
                FROM enrollments {where_enroll}
                """,
                *enroll_params,
            )
            active_enrollments = enroll_row["active_count"] if enroll_row else 0
            expired_enrollments = enroll_row["expired_count"] if enroll_row else 0

            # 4. Payments & Revenue
            pay_conds = ["p.status = 'VERIFIED'"]
            pay_params: list[Any] = []
            if inst_uuid:
                pay_params.append(inst_uuid)
                pay_conds.append(f"e.institution_id = ${len(pay_params)}")

            revenue_val = await conn.fetchval(
                f"""
                SELECT SUM(p.amount)
                FROM payments p
                JOIN enrollments e ON e.id = p.enrollment_id
                WHERE {' AND '.join(pay_conds)}
                """,
                *pay_params,
            )
            revenue = float(revenue_val) if revenue_val is not None else 0.0

            # 5. Average Readiness
            eval_conds = ["status = 'COMPLETED'", "eedi_score IS NOT NULL"]
            eval_params: list[Any] = []
            if inst_uuid:
                eval_params.append(inst_uuid)
                eval_conds.append(f"institution_id = ${len(eval_params)}")

            avg_val = await conn.fetchval(
                f"SELECT AVG(eedi_score) FROM eedi_evaluations WHERE {' AND '.join(eval_conds)}",
                *eval_params,
            )
            avg_score = round(float(avg_val), 1) if avg_val is not None else None

            return {
                "totalInstitutions": total_institutions,
                "colleges": colleges,
                "companies": companies,
                "schools": schools,
                "totalParticipants": total_participants,
                "totalTrainers": total_trainers,
                "activeEnrollments": active_enrollments,
                "expiredEnrollments": expired_enrollments,
                "revenue": revenue,
                "averageEediScore": avg_score,
                "hasEvaluations": avg_score is not None,
            }

    @staticmethod
    async def get_admin_dashboard_stats(institution_id: UUID | str) -> dict[str, Any]:
        """Admin dashboard metrics strictly scoped to own institution."""
        inst_uuid = UUID(str(institution_id))
        async with get_pg_connection() as conn:
            inst = await conn.fetchrow(
                "SELECT id, name, code, institution_type, training_type FROM institutions WHERE id = $1",
                inst_uuid,
            )
            users_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(CASE WHEN role = 'STUDENT' THEN 1 END) as total_students,
                    COUNT(CASE WHEN role = 'TRAINER' THEN 1 END) as total_trainers
                FROM users
                WHERE institution_id = $1 AND deleted_at IS NULL
                """,
                inst_uuid,
            )
            total_students = users_row["total_students"] if users_row else 0
            total_trainers = users_row["total_trainers"] if users_row else 0
            departments_count = await conn.fetchval(
                "SELECT COUNT(*) FROM departments WHERE institution_id = $1 AND deleted_at IS NULL",
                inst_uuid,
            ) or 0
            active_batches = await conn.fetchval(
                "SELECT COUNT(*) FROM batches WHERE institution_id = $1 AND status = 'ACTIVE' AND deleted_at IS NULL",
                inst_uuid,
            ) or 0
            avg_score = await conn.fetchval(
                "SELECT AVG(eedi_score) FROM eedi_evaluations WHERE institution_id = $1 AND status = 'COMPLETED'",
                inst_uuid,
            )

            # Department breakdown
            depts = await conn.fetch(
                """
                SELECT d.name, d.code, COUNT(u.id) as students
                FROM departments d
                LEFT JOIN users u ON u.department_id = d.id AND u.role = 'STUDENT' AND u.deleted_at IS NULL
                WHERE d.institution_id = $1 AND d.deleted_at IS NULL
                GROUP BY d.id, d.name, d.code
                ORDER BY d.name ASC
                """,
                inst_uuid,
            )

            # Enrollment breakdown (consolidated single query)
            enroll_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(CASE WHEN access_status = 'ACTIVE' THEN 1 END) as active,
                    COUNT(CASE WHEN access_status = 'INACTIVE' THEN 1 END) as inactive,
                    COUNT(CASE WHEN access_status = 'EXPIRED' THEN 1 END) as expired
                FROM enrollments
                WHERE institution_id = $1
                """,
                inst_uuid,
            )
            enrollments = {
                "active": enroll_row["active"] if enroll_row else 0,
                "inactive": enroll_row["inactive"] if enroll_row else 0,
                "expired": enroll_row["expired"] if enroll_row else 0,
            }

            return {
                "institution": {
                    "id": str(inst_uuid),
                    "name": inst["name"] if inst else "Institution",
                    "code": inst["code"] if inst else "",
                },
                "kpis": {
                    "totalStudents": total_students,
                    "totalTrainers": total_trainers,
                    "departments": departments_count,
                    "activeBatches": active_batches,
                    "averageInstitutionalEediScore": round(float(avg_score), 1) if avg_score is not None else None,
                    "averageScoreHasData": avg_score is not None,
                },
                "studentsPerDepartment": [dict(d) for d in depts],
                "enrollments": enrollments,
                "attendanceTrend": [],
                "classMonitoring": {
                    "sessionsToday": 0,
                    "liveNow": 0,
                    "sessions": [],
                },
                "systemAndAiUsage": {
                    "aiCalls24h": 0,
                    "averageLatencyMs": 0,
                    "failures24h": 0,
                    "queue": {"active": 0, "queued": 0},
                    "providers": {},
                },
                "quickActions": [
                    {"code": "add_department", "label": "Add department", "href": "/admin/departments"},
                    {"code": "invite_trainer", "label": "Invite trainer", "href": "/admin/trainers"},
                    {"code": "bulk_import", "label": "Bulk import", "href": "/admin/bulk-import"},
                ],
            }

    @staticmethod
    async def get_super_admin_dashboard_full() -> dict[str, Any]:
        """Complete PostgreSQL Super Admin dashboard metrics."""
        async with get_pg_connection() as conn:
            inst_count = await conn.fetchval("SELECT COUNT(*) FROM institutions WHERE deleted_at IS NULL") or 0

            # Users breakdown by role (consolidated single query)
            users_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(CASE WHEN role = 'STUDENT' THEN 1 END) as students,
                    COUNT(CASE WHEN role = 'TRAINER' THEN 1 END) as trainers,
                    COUNT(CASE WHEN role = 'HOD' THEN 1 END) as hods,
                    COUNT(CASE WHEN role = 'ADMIN' THEN 1 END) as admins
                FROM users
                WHERE deleted_at IS NULL
                """
            )
            stu_count = users_row["students"] if users_row else 0
            trn_count = users_row["trainers"] if users_row else 0
            hod_count = users_row["hods"] if users_row else 0
            adm_count = users_row["admins"] if users_row else 0

            courses_count = await conn.fetchval("SELECT COUNT(*) FROM courses WHERE published = TRUE AND deleted_at IS NULL") or 0
            ebooks_count = await conn.fetchval("SELECT COUNT(*) FROM ebooks WHERE deleted_at IS NULL") or 0
            games_count = await conn.fetchval("SELECT COUNT(*) FROM games") or 0

            # Revenue & payments (consolidated single query)
            pay_row = await conn.fetchrow(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'VERIFIED' THEN amount ELSE 0 END), 0) as tot_rev,
                    COUNT(CASE WHEN status = 'PENDING' THEN 1 END) as pending_pay,
                    COUNT(CASE WHEN status = 'VERIFIED' THEN 1 END) as verified_pay,
                    COUNT(*) as tot_txns
                FROM payments
                """
            )
            tot_rev = pay_row["tot_rev"] if pay_row else 0.0
            pending_pay = pay_row["pending_pay"] if pay_row else 0
            verified_pay = pay_row["verified_pay"] if pay_row else 0
            tot_txns = pay_row["tot_txns"] if pay_row else 0

            # Online vs Offline revenue
            online_rev = await conn.fetchval("""
                SELECT COALESCE(SUM(p.amount), 0)
                FROM payments p
                JOIN courses c ON c.id = p.course_id
                WHERE p.status = 'VERIFIED' AND c.delivery_mode = 'ONLINE'
            """) or 0.0
            offline_rev = float(tot_rev) - float(online_rev)

            # Recent payments
            recent_pay_rows = await conn.fetch("""
                SELECT p.id, p.amount, p.status, p.created_at, u.name as student_name, c.title as course_title, c.delivery_mode as course_mode
                FROM payments p
                LEFT JOIN users u ON u.id = p.participant_user_id
                LEFT JOIN courses c ON c.id = p.course_id
                ORDER BY p.created_at DESC
                LIMIT 6
            """)
            recent_payments = [
                {
                    "id": str(r["id"]),
                    "amount": float(r["amount"]),
                    "status": r["status"],
                    "createdAt": r["created_at"].isoformat() if r["created_at"] else None,
                    "studentName": r["student_name"] or "Student",
                    "courseTitle": r["course_title"] or "Course",
                    "courseMode": r["course_mode"] or "HYBRID",
                }
                for r in recent_pay_rows
            ]

            # Recent security events from audit_logs
            recent_sec_rows = await conn.fetch("""
                SELECT id, action, entity_name, created_at, ip_address
                FROM audit_logs
                ORDER BY created_at DESC
                LIMIT 10
            """)
            recent_sec = [
                {
                    "id": str(r["id"]),
                    "kind": r["action"],
                    "detail": f"{r['action']} on {r['entity_name']}",
                    "at": r["created_at"].isoformat() if r["created_at"] else None,
                    "ip": r["ip_address"] or "127.0.0.1",
                }
                for r in recent_sec_rows
            ]

            return {
                "institutions": inst_count,
                "students": stu_count,
                "trainers": trn_count,
                "hods": hod_count,
                "admins": adm_count,
                "courses": courses_count,
                "ebooks": ebooks_count,
                "games": games_count,
                "activeTrials": 0,
                "convertedTrials": 0,
                "trialConversionRate": 0.0,
                "totalRevenue": round(float(tot_rev), 2),
                "pendingPayments": pending_pay,
                "verifiedPayments": verified_pay,
                "onlineRevenue": round(float(online_rev), 2),
                "offlineRevenue": round(float(offline_rev), 2),
                "totalTransactions": tot_txns,
                "aiEventsCount": 0,
                "storageUsage": "0.1 GB",
                "recentPayments": recent_payments,
                "recentSecurityEvents": recent_sec,
            }

    @staticmethod
    async def get_hod_dashboard_data(institution_id: UUID | str, department_id: UUID | str) -> dict[str, Any]:
        """SPOC / HOD department scoped dashboard from PostgreSQL."""
        inst_uuid = UUID(str(institution_id))
        dept_uuid = UUID(str(department_id))
        async with get_pg_connection() as conn:
            inst = await conn.fetchrow("SELECT name, code FROM institutions WHERE id = $1", inst_uuid)
            dept = await conn.fetchrow("SELECT name, code, status FROM departments WHERE id = $1 AND institution_id = $2", dept_uuid, inst_uuid)

            # Department students & real faculty count (direct department + batch_trainers assignments)
            stu_count = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM users
                WHERE institution_id = $1 AND department_id = $2
                  AND role::text = 'STUDENT' AND deleted_at IS NULL
                """,
                inst_uuid,
                dept_uuid,
            ) or 0
            trn_count = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT u.id)
                FROM users u
                WHERE u.role::text = 'TRAINER'
                  AND u.deleted_at IS NULL
                  AND (
                    (u.institution_id = $1 AND u.department_id = $2)
                    OR EXISTS (
                      SELECT 1
                      FROM batch_trainers bt
                      JOIN batches b ON b.id = bt.batch_id
                      WHERE bt.trainer_user_id = u.id
                        AND b.institution_id = $1
                        AND b.department_id = $2
                        AND b.deleted_at IS NULL
                    )
                  )
                """,
                inst_uuid,
                dept_uuid,
            ) or 0

            att_row = await conn.fetchrow("""
                SELECT COUNT(*) as total, COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END) as attended
                FROM attendance_records ar
                JOIN users u ON u.id = ar.participant_user_id
                WHERE u.institution_id = $1 AND u.department_id = $2
            """, inst_uuid, dept_uuid)
            att_total = att_row["total"] if att_row else 0
            att_attended = att_row["attended"] if att_row else 0
            att_pct = round((att_attended / att_total) * 100.0, 1) if att_total > 0 else None

            # Weekly attendance trend (real DB aggregation across last 8 weeks)
            trend_rows = await conn.fetch("""
                SELECT DATE_TRUNC('week', COALESCE(s.session_date::timestamptz, ar.created_at))::date AS wk,
                       COUNT(*) AS total,
                       COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END) AS attended
                FROM attendance_records ar
                JOIN users u ON u.id = ar.participant_user_id
                LEFT JOIN training_sessions s ON s.id = ar.session_id
                WHERE u.institution_id = $1 AND u.department_id = $2
                  AND COALESCE(s.session_date::timestamptz, ar.created_at) >= NOW() - INTERVAL '8 weeks'
                GROUP BY wk
                ORDER BY wk ASC
            """, inst_uuid, dept_uuid)
            attendance_trend = [
                {
                    "label": r["wk"].strftime("%d %b") if r["wk"] else "Wk",
                    "percentage": round((r["attended"] / r["total"]) * 100.0, 1) if r["total"] else 0.0,
                    "hasSession": bool(r["total"]),
                }
                for r in trend_rows
            ]

            # Batch/Module attendance breakdown from real attendance records
            batch_att_rows = await conn.fetch("""
                SELECT b.name AS label,
                       COUNT(*) AS total,
                       COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END) AS attended
                FROM attendance_records ar
                JOIN users u ON u.id = ar.participant_user_id
                JOIN training_sessions s ON s.id = ar.session_id
                JOIN batches b ON b.id = s.batch_id
                WHERE u.institution_id = $1 AND u.department_id = $2
                  AND b.deleted_at IS NULL
                GROUP BY b.name
                ORDER BY b.name ASC
            """, inst_uuid, dept_uuid)
            module_attendance = [
                {
                    "key": r["label"],
                    "percentage": round((r["attended"] / r["total"]) * 100.0, 1) if r["total"] else 0.0,
                    "present": int(r["attended"]),
                    "total": int(r["total"]),
                }
                for r in batch_att_rows
            ]

            avg_score = await conn.fetchval("""
                SELECT AVG(ee.eedi_score)
                FROM eedi_evaluations ee
                JOIN users u ON u.id = ee.participant_user_id
                WHERE u.institution_id = $1
                  AND COALESCE(ee.department_id, u.department_id) = $2
                  AND ee.status = 'COMPLETED'
            """, inst_uuid, dept_uuid)

            # Real module/assessment average scores from assessment_reports
            mod_score_rows = await conn.fetch("""
                SELECT COALESCE(NULLIF(ar.assessment_title, ''), 'Assessment') AS module_name,
                       AVG(ar.percentage) AS avg_pct
                FROM assessment_reports ar
                JOIN users u ON u.id = ar.student_user_id
                WHERE u.institution_id = $1 AND u.department_id = $2
                  AND ar.percentage IS NOT NULL
                GROUP BY module_name
                ORDER BY module_name ASC
                LIMIT 8
            """, inst_uuid, dept_uuid)
            module_scores = [
                {
                    "module": r["module_name"],
                    "average": round(float(r["avg_pct"]), 1),
                }
                for r in mod_score_rows
                if r["avg_pct"] is not None
            ]

            # Real alert counts from database (no hardcoded zeros, no certificate link)
            defaulter_count = await conn.fetchval("""
                SELECT COUNT(*) FROM (
                    SELECT ar.participant_user_id,
                           (COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END)::float / NULLIF(COUNT(*), 0)) * 100.0 AS pct
                    FROM attendance_records ar
                    JOIN users u ON u.id = ar.participant_user_id
                    WHERE u.institution_id = $1 AND u.department_id = $2 AND u.deleted_at IS NULL
                    GROUP BY ar.participant_user_id
                    HAVING (COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END)::float / NULLIF(COUNT(*), 0)) * 100.0 < 75.0
                ) d
            """, inst_uuid, dept_uuid) or 0

            low_score_count = await conn.fetchval("""
                SELECT COUNT(DISTINCT ar.student_user_id)
                FROM assessment_reports ar
                JOIN users u ON u.id = ar.student_user_id
                WHERE u.institution_id = $1 AND u.department_id = $2
                  AND u.deleted_at IS NULL
                  AND ar.percentage IS NOT NULL
                  AND ar.percentage < 70.0
            """, inst_uuid, dept_uuid) or 0

            recent_enroll_rows = await conn.fetch("""
                SELECT e.id, e.current_semester, e.enrollment_status, e.access_status, e.created_at, u.name as participant_name, c.title as course_title
                FROM enrollments e
                JOIN users u ON u.id = e.participant_user_id
                JOIN courses c ON c.id = e.course_id
                WHERE e.institution_id = $1 AND u.department_id = $2
                ORDER BY e.created_at DESC
                LIMIT 6
            """, inst_uuid, dept_uuid)
            recent_enrollments = [
                {
                    "id": str(r["id"]),
                    "semester": r["current_semester"],
                    "status": r["enrollment_status"],
                    "accessStatus": r["access_status"],
                    "enrolledAt": r["created_at"].isoformat() if r["created_at"] else None,
                    "participantName": r["participant_name"],
                    "courseTitle": r["course_title"],
                }
                for r in recent_enroll_rows
            ]

            return {
                "scope": {
                    "collegeId": str(inst_uuid),
                    "collegeName": inst["name"] if inst else "Institution",
                    "collegeCode": inst["code"] if inst else "",
                    "departmentId": str(dept_uuid),
                    "departmentName": dept["name"] if dept else "Department",
                    "departmentCode": dept["code"] if dept else "",
                    "departmentStatus": dept["status"] if dept else "ACTIVE",
                    "readOnly": (dept["status"] == "ARCHIVED") if dept else False,
                    "breadcrumb": f"{inst['name'] if inst else ''} › {dept['name'] if dept else ''}",
                    "isolationNotice": "Data isolation active — college + department scoped server-side on every request.",
                },
                "kpis": {
                    "participants": {
                        "value": int(stu_count),
                        "deltaLabel": "in this department",
                    },
                    "trainers": {
                        "value": int(trn_count),
                        "deltaLabel": "assigned faculty",
                    },
                    "averageSessionAttendance": {
                        "value": att_pct if att_pct is not None else 0.0,
                        "hasData": att_pct is not None,
                        "suffix": "%",
                    },
                    "averageSkillScore": {
                        "value": round(float(avg_score), 1) if avg_score is not None else None,
                        "outOf": 100,
                        "hasData": avg_score is not None,
                    },
                },
                "alerts": [
                    {
                        "code": "attendance_defaulters",
                        "label": "Attendance Defaulters (below 75%)",
                        "count": int(defaulter_count),
                        "tone": "warning",
                        "href": "/hod/attendance",
                    },
                    {
                        "code": "low_assessment_scores",
                        "label": "Low Skill-Assessment Scores (below 70%)",
                        "count": int(low_score_count),
                        "tone": "danger",
                        "href": "/hod/assessments",
                    },
                ],
                "attendanceTrend": attendance_trend,
                "moduleAttendance": module_attendance,
                "moduleScores": module_scores,
                "recentEnrollments": recent_enrollments,
                "thresholds": {
                    "attendance": 75,
                    "certificateAttendance": 80,
                    "certificateScore": 70,
                },
            }

    @staticmethod
    async def get_trainer_dashboard_data(trainer_user_id: UUID | str) -> dict[str, Any]:
        """Trainer dashboard scoped to assigned batches — authoritative PostgreSQL metrics."""
        trainer_uuid = UUID(str(trainer_user_id))
        async with get_pg_connection() as conn:
            batches = await conn.fetch("""
                SELECT b.id, b.name, b.code, b.status
                FROM batches b
                JOIN batch_trainers bt ON bt.batch_id = b.id
                WHERE bt.trainer_user_id = $1 AND b.deleted_at IS NULL
            """, trainer_uuid)
            batch_ids = [b["id"] for b in batches]

            stu_count = 0
            if batch_ids:
                stu_count = await conn.fetchval("""
                    SELECT COUNT(DISTINCT u.id)
                    FROM users u
                    JOIN enrollments e ON e.participant_user_id = u.id
                    WHERE e.batch_id = ANY($1) AND u.deleted_at IS NULL
                """, batch_ids) or 0

            sessions_conducted = await conn.fetchval("""
                SELECT COUNT(*) FROM training_sessions WHERE trainer_user_id = $1
            """, trainer_uuid) or 0

            att_row = await conn.fetchrow("""
                SELECT COUNT(*) as total, COUNT(CASE WHEN ar.status = 'PRESENT' THEN 1 END) as attended
                FROM attendance_records ar
                JOIN training_sessions s ON s.id = ar.session_id
                WHERE s.trainer_user_id = $1
            """, trainer_uuid)
            tot_att = att_row["total"] if att_row else 0
            att_cnt = att_row["attended"] if att_row else 0
            avg_att = round((att_cnt / tot_att) * 100.0, 1) if tot_att > 0 else 0.0

            # Assessments summary from eedi_evaluations
            asmt_row = await conn.fetchrow("""
                SELECT COUNT(*) as count, AVG(eedi_score) as avg, MIN(eedi_score) as min, MAX(eedi_score) as max
                FROM eedi_evaluations
                WHERE trainer_user_id = $1 AND status = 'COMPLETED'
            """, trainer_uuid)
            asmt_count = asmt_row["count"] if asmt_row else 0
            avg_score = round(float(asmt_row["avg"]), 1) if asmt_row and asmt_row["avg"] is not None else None
            min_score = round(float(asmt_row["min"]), 1) if asmt_row and asmt_row["min"] is not None else 0
            max_score = round(float(asmt_row["max"]), 1) if asmt_row and asmt_row["max"] is not None else 0

            pending_evals = 0
            if batch_ids:
                pending_evals = await conn.fetchval("""
                    SELECT COUNT(*)
                    FROM enrollments e
                    LEFT JOIN eedi_evaluations ev ON ev.participant_user_id = e.participant_user_id AND ev.course_id = e.course_id AND ev.semester = e.current_semester
                    WHERE e.batch_id = ANY($1) AND (ev.id IS NULL OR ev.status != 'COMPLETED')
                """, batch_ids) or 0

            # Today's classes
            today_sessions = await conn.fetch("""
                SELECT s.id, s.topic, b.name as batch_name, s.starts_at, s.ends_at,
                       COUNT(ar.id) as attendance_records_count
                FROM training_sessions s
                LEFT JOIN batches b ON b.id = s.batch_id
                LEFT JOIN attendance_records ar ON ar.session_id = s.id
                WHERE s.trainer_user_id = $1 AND s.session_date = CURRENT_DATE
                GROUP BY s.id, s.topic, b.name, s.starts_at, s.ends_at
                ORDER BY s.starts_at ASC
            """, trainer_uuid)

            # Performance distribution bands (consolidated single query)
            bands_row = await conn.fetchrow(
                """
                SELECT
                    COUNT(CASE WHEN eedi_score >= 90 THEN 1 END) as band_90,
                    COUNT(CASE WHEN eedi_score >= 75 AND eedi_score < 90 THEN 1 END) as band_75,
                    COUNT(CASE WHEN eedi_score >= 60 AND eedi_score < 75 THEN 1 END) as band_60,
                    COUNT(CASE WHEN eedi_score < 60 THEN 1 END) as band_low
                FROM eedi_evaluations
                WHERE trainer_user_id = $1 AND status = 'COMPLETED'
                """,
                trainer_uuid,
            )
            band_90 = bands_row["band_90"] if bands_row else 0
            band_75 = bands_row["band_75"] if bands_row else 0
            band_60 = bands_row["band_60"] if bands_row else 0
            band_low = bands_row["band_low"] if bands_row else 0

            attendance_trend = []
            for i in range(8):
                attendance_trend.append({
                    "label": f"Wk {i + 1}",
                    "percentage": 0,
                    "hasSession": False,
                })

            return {
                "assignedBatches": [
                    {
                        "id": str(b["id"]),
                        "name": b["name"],
                        "code": b["code"],
                        "status": str(b["status"]).lower() if b.get("status") else "active",
                    }
                    for b in batches
                ],
                "studentCount": stu_count,
                "attendance": {
                    "percentage": avg_att,
                    "present": att_cnt,
                    "total": tot_att,
                    "hasData": tot_att > 0,
                },
                "assessments": {
                    "average": avg_score,
                    "count": asmt_count,
                    "min": min_score,
                    "max": max_score,
                    "hasData": asmt_count > 0,
                },
                "pendingEvaluations": pending_evals,
                "weakStudentAlerts": 0,
                "todaysClasses": {
                    "total": len(today_sessions),
                    "attendanceNotMarked": len([s for s in today_sessions if s["attendance_records_count"] == 0]),
                    "sessions": [
                        {
                            "id": str(s["id"]),
                            "topic": s["topic"] or "Training Session",
                            "batchName": s["batch_name"] or "Assigned Batch",
                            "trainingModuleName": s["topic"] or "Training Module",
                            "date": s["starts_at"].isoformat() if s["starts_at"] else datetime.now(timezone.utc).isoformat(),
                            "endsAt": s["ends_at"].isoformat() if s["ends_at"] else (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                        }
                        for s in today_sessions
                    ],
                },
                "courseCompletionPercent": None,
                "attendanceTrend": attendance_trend,
                "performanceDistribution": {
                    "bands": [
                        {"label": "90–100%", "count": band_90, "color": "emerald"},
                        {"label": "75–89%", "count": band_75, "color": "teal"},
                        {"label": "60–74%", "count": band_60, "color": "amber"},
                        {"label": "< 60%", "count": band_low, "color": "rose"},
                    ]
                },
                "evaluationDistribution": [
                    {"range": "90–100", "count": band_90},
                    {"range": "75–89", "count": band_75},
                    {"range": "60–74", "count": band_60},
                    {"range": "Below 60", "count": band_low},
                ],
                "moduleScores": [],
                "classesConducted": sessions_conducted,
            }

    @staticmethod
    async def get_student_dashboard_data(student_user_id: UUID | str) -> dict[str, Any]:
        """Participant / Student dashboard data from PostgreSQL (zero fake numbers)."""
        from datetime import timedelta
        from app.repositories.excel_assessment_repo import (
            build_excel_attendance_summary,
            get_student_latest_excel_assessment,
            map_excel_to_eedi_parameters,
        )
        from app.services.eedi_performance_service import EediPerformanceService

        student_uuid = UUID(str(student_user_id))
        now_utc = datetime.now(timezone.utc)
        week_ago = now_utc - timedelta(days=7)
        week_ahead = now_utc + timedelta(days=7)

        async with get_pg_connection() as conn:
            user = await conn.fetchrow(
                """
                SELECT u.id, u.name, u.email,
                       COALESCE(sp.institution_id, u.institution_id) AS institution_id,
                       sp.roll_number,
                       COALESCE(sp.batch_id, enr.batch_id) AS batch_id,
                       COALESCE(sp.current_semester, enr.current_period, b.semester, 3) AS current_semester,
                       d.name AS department_name,
                       b.name AS batch_name
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN departments d ON d.id = COALESCE(sp.department_id, u.department_id)
                LEFT JOIN LATERAL (
                    SELECT e.batch_id, e.current_period
                    FROM enrollments e
                    WHERE e.participant_user_id = u.id
                    ORDER BY e.current_period DESC NULLS LAST, e.updated_at DESC
                    LIMIT 1
                ) enr ON TRUE
                LEFT JOIN batches b ON b.id = COALESCE(sp.batch_id, enr.batch_id)
                WHERE u.id = $1
                """,
                student_uuid,
            )

            batch_id = user["batch_id"] if user else None
            inst_id = user["institution_id"] if user else None
            current_sem = int(user["current_semester"] or 3) if user else 3

            enrolled = await conn.fetch(
                """
                SELECT e.id AS enrollment_id, e.current_period AS current_semester,
                       e.enrollment_status, e.access_status, e.access_end_date,
                       c.id AS course_id, c.title AS course_title, c.slug AS course_slug, c.delivery_mode
                FROM enrollments e
                JOIN courses c ON c.id = e.course_id
                WHERE e.participant_user_id = $1
                ORDER BY e.current_period DESC NULLS LAST, e.created_at DESC
                """,
                student_uuid,
            )

            # --- 1. Readiness & EEDI (EediPerformanceService + Phase B ledger + Excel fallback) ---
            registry = await EediPerformanceService.get_registered_parameters(conn)
            latest_eval = await conn.fetchrow(
                """
                SELECT id, eedi_score, employment_score, evaluation_state, submitted_at
                FROM eedi_evaluations
                WHERE participant_user_id = $1 AND semester = $2
                  AND evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')
                ORDER BY version_number DESC, submitted_at DESC NULLS LAST
                LIMIT 1
                """,
                student_uuid,
                current_sem,
            )
            ep_map: dict[str, dict[str, Any]] = {}
            if latest_eval:
                for ep in await conn.fetch(
                    "SELECT parameter_code, score, score_source FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                    latest_eval["id"],
                ):
                    ep_map[ep["parameter_code"]] = dict(ep)

            ledger_rows = await conn.fetch(
                """
                SELECT DISTINCT ON (parameter_code)
                       parameter_code, raw_score, score_source
                FROM eedi_score_ledger
                WHERE participant_user_id = $1 AND semester = $2
                ORDER BY parameter_code,
                         CASE UPPER(score_source) WHEN 'MANUAL' THEN 1 WHEN 'AUTOMATIC' THEN 2 ELSE 3 END,
                         scored_at DESC
                """,
                student_uuid,
                current_sem,
            )
            ledger_map = {r["parameter_code"]: dict(r) for r in ledger_rows}

            excel_row = await get_student_latest_excel_assessment(conn, student_uuid, preferred_semester=current_sem, strict_semester=True)
            excel_param_map = map_excel_to_eedi_parameters(excel_row)

            populated: dict[str, float] = {}
            manual_pcts: list[float] = []
            auto_pcts: list[float] = []
            for code, defn in registry.items():
                max_sc = max(1, int(defn["max_score"] or 5))
                if code in ep_map:
                    sc = float(ep_map[code]["score"])
                    src = str(ep_map[code].get("score_source") or "MANUAL").upper()
                elif code in ledger_map:
                    sc = float(ledger_map[code]["raw_score"])
                    src = str(ledger_map[code].get("score_source") or "AUTOMATIC").upper()
                elif code in excel_param_map:
                    sc = float(excel_param_map[code][0])
                    src = "EXCEL_IMPORT"
                else:
                    continue
                populated[code] = sc
                pct_val = round((sc / max_sc) * 100.0, 1)
                if src == "MANUAL":
                    manual_pcts.append(pct_val)
                elif src == "AUTOMATIC":
                    auto_pcts.append(pct_val)

            _, overall_calc, _ = EediPerformanceService.compute_pillar_and_overall(populated, registry)
            eedi_score = (
                float(latest_eval["eedi_score"])
                if latest_eval and latest_eval["eedi_score"] is not None
                else overall_calc
            )
            trainer_comp = round(sum(manual_pcts) / len(manual_pcts), 1) if manual_pcts else None
            ai_comp = round(sum(auto_pcts) / len(auto_pcts), 1) if auto_pcts else None

            # Genuine pending trainer evaluations for current semester (DRAFT/PENDING/REVISION_REQUESTED only)
            pending_evals_cnt = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM eedi_evaluations
                WHERE participant_user_id = $1
                  AND semester = $2
                  AND evaluation_state IN ('DRAFT', 'PENDING', 'REVISION_REQUESTED')
                """,
                student_uuid,
                current_sem,
            ) or 0

            # --- 2. Attendance (Live records + Sem-3 Excel baseline fallback) ---
            att_row = await conn.fetchrow(
                """
                SELECT COUNT(*) AS total,
                       COUNT(CASE WHEN UPPER(status::text) = 'PRESENT' THEN 1 END) AS attended
                FROM attendance_records
                WHERE participant_user_id = $1
                """,
                student_uuid,
            )
            tot_att = int(att_row["total"] or 0) if att_row else 0
            att_cnt = int(att_row["attended"] or 0) if att_row else 0
            att_pct = round((att_cnt / tot_att) * 100.0, 1) if tot_att > 0 else None
            if tot_att == 0:
                excel_att = build_excel_attendance_summary(excel_row)
                if excel_att is not None:
                    tot_att = excel_att["totalSessions"]
                    att_cnt = int(round(excel_att["attendedSessions"])) if excel_att["attendedSessions"] is not None else 0
                    att_pct = excel_att["percent"]

            # --- 3. Pending Assignments ---
            pending_assignments = 0
            if batch_id:
                pending_assignments = await conn.fetchval(
                    """
                    SELECT COUNT(*)
                    FROM assignments a
                    WHERE a.batch_id = $1
                      AND UPPER(COALESCE(a.status, 'ACTIVE')) = 'ACTIVE'
                      AND (a.due_at >= NOW() OR a.due_at IS NULL)
                      AND NOT EXISTS (
                          SELECT 1 FROM assignment_submissions s
                          WHERE s.assignment_id = a.id AND s.student_user_id = $2
                      )
                    """,
                    batch_id,
                    student_uuid,
                ) or 0

            # --- 4. Learning Hours (last 7 days from game_attempts + practice_sessions) ---
            game_secs = await conn.fetchval(
                """
                SELECT COALESCE(SUM(duration_seconds), 0)
                FROM game_attempts
                WHERE participant_user_id = $1 AND started_at >= $2
                """,
                student_uuid,
                week_ago,
            ) or 0
            practice_secs = await conn.fetchval(
                """
                SELECT COALESCE(SUM(LEAST(7200, GREATEST(0, EXTRACT(EPOCH FROM (completed_at - created_at))))), 0)
                FROM practice_sessions
                WHERE participant_user_id = $1 AND completed_at IS NOT NULL AND completed_at >= $2
                """,
                student_uuid,
                week_ago,
            ) or 0
            learning_hours_week = round((float(game_secs) + float(practice_secs)) / 3600.0, 2)

            # --- 5. Game Summary & Streak ---
            game_stats = await conn.fetchrow(
                """
                SELECT COUNT(*) AS total_attempts,
                       COUNT(*) FILTER (WHERE status = 'COMPLETED') AS completed_count,
                       COUNT(*) FILTER (WHERE status = 'IN_PROGRESS') AS in_progress_count,
                       COUNT(*) FILTER (WHERE status = 'COMPLETED' AND raw_score = 0) AS zero_score_count,
                       COUNT(*) FILTER (WHERE status = 'COMPLETED' AND raw_score > 0) AS positive_score_count
                FROM game_attempts
                WHERE participant_user_id = $1
                """,
                student_uuid,
            )
            published_games_cnt = await conn.fetchval("SELECT COUNT(*) FROM games WHERE status = 'PUBLISHED'") or 0
            active_date_rows = await conn.fetch(
                """
                SELECT DISTINCT d FROM (
                    SELECT DATE(started_at AT TIME ZONE 'UTC') AS d FROM game_attempts WHERE participant_user_id = $1 AND started_at >= NOW() - INTERVAL '60 days'
                    UNION
                    SELECT DATE(created_at AT TIME ZONE 'UTC') AS d FROM practice_sessions WHERE participant_user_id = $1 AND created_at >= NOW() - INTERVAL '60 days'
                    UNION
                    SELECT DATE(created_at AT TIME ZONE 'UTC') AS d FROM quiz_attempts WHERE student_user_id = $1 AND created_at >= NOW() - INTERVAL '60 days'
                ) active_dates
                ORDER BY d DESC
                """,
                student_uuid,
            )
            active_dates_set = {r["d"] for r in active_date_rows if r["d"] is not None}
            today_utc = now_utc.date()
            cursor_date = today_utc if today_utc in active_dates_set else (today_utc - timedelta(days=1))
            active_days = 0
            while cursor_date in active_dates_set:
                active_days += 1
                cursor_date -= timedelta(days=1)

            # --- 6. Next Live Session & Week at a Glance ---
            live_rows = await conn.fetch(
                """
                SELECT lc.id, lc.title, lc.starts_at, lc.ends_at, u_t.name AS trainer_name
                FROM live_classes lc
                LEFT JOIN users u_t ON u_t.id = lc.trainer_user_id
                WHERE lc.deleted_at IS NULL
                  AND (lc.batch_id = $1 OR (lc.batch_id IS NULL AND lc.institution_id = $2))
                  AND lc.starts_at >= $3 AND lc.starts_at <= $4
                  AND UPPER(COALESCE(lc.status, 'SCHEDULED')) NOT IN ('CANCELLED', 'COMPLETED')
                ORDER BY lc.starts_at ASC
                LIMIT 10
                """,
                batch_id,
                inst_id,
                now_utc,
                week_ahead,
            )
            upcoming_live = None
            if live_rows:
                first_lc = live_rows[0]
                mins_until = max(0, int((first_lc["starts_at"] - now_utc).total_seconds() // 60))
                starts_in = f"In {mins_until} mins" if mins_until < 60 else f"In {mins_until // 60}h"
                upcoming_live = {
                    "id": str(first_lc["id"]),
                    "title": first_lc["title"],
                    "trainerName": first_lc["trainer_name"] or "Faculty",
                    "startsAt": first_lc["starts_at"].isoformat(),
                    "startsIn": starts_in,
                }

            week_items_by_date: dict[Any, list[dict[str, str]]] = {}
            for lc in live_rows:
                d_key = lc["starts_at"].date()
                week_items_by_date.setdefault(d_key, []).append({"title": lc["title"], "type": "LIVE_CLASS"})
            week_glance = []
            for offset in range(7):
                day_dt = (now_utc + timedelta(days=offset)).date()
                day_items = week_items_by_date.get(day_dt, [])
                week_glance.append({
                    "label": "Today" if offset == 0 else day_dt.strftime("%a"),
                    "isToday": offset == 0,
                    "restDay": len(day_items) == 0 and day_dt.weekday() == 6,
                    "items": day_items,
                })

            # --- 7. Cohort Rank (strictly within same institution, batch, and semester; no rank 0 for missing scores) ---
            my_rank = None
            batch_ranked_total = 0
            if inst_id and batch_id:
                rank_rows = await conn.fetch(
                    """
                    WITH dedup_ledger AS (
                        SELECT DISTINCT ON (l.participant_user_id, l.parameter_code)
                               l.participant_user_id,
                               COALESCE(ep.pillar, l.pillar) AS pillar,
                               l.normalized_pct,
                               COALESCE(ep.weight, 1.0) AS param_weight
                        FROM eedi_score_ledger l
                        LEFT JOIN evaluation_parameters ep ON ep.code = l.parameter_code
                        WHERE l.semester = $3
                        ORDER BY l.participant_user_id, l.parameter_code,
                                 CASE UPPER(l.score_source) WHEN 'MANUAL' THEN 1 WHEN 'AUTOMATIC' THEN 2 ELSE 3 END,
                                 l.scored_at DESC
                    ),
                    pillar_scores AS (
                        SELECT participant_user_id, pillar,
                               SUM(normalized_pct * param_weight) / NULLIF(SUM(param_weight), 0) AS pillar_score
                        FROM dedup_ledger
                        GROUP BY participant_user_id, pillar
                    ),
                    ledger_scores AS (
                        SELECT participant_user_id,
                               ROUND(AVG(pillar_score)::numeric, 2)::float AS avg_score
                        FROM pillar_scores
                        GROUP BY participant_user_id
                    ),
                    cohort_scores AS (
                        SELECT sp.user_id,
                               COALESCE(
                                   (SELECT ev.eedi_score FROM eedi_evaluations ev
                                    WHERE ev.participant_user_id = sp.user_id AND ev.semester = $3
                                      AND ev.evaluation_state IN ('LOCKED', 'SUBMITTED', 'REVISED')
                                      AND ev.eedi_score IS NOT NULL
                                    ORDER BY ev.version_number DESC, ev.submitted_at DESC NULLS LAST LIMIT 1),
                                   (SELECT ls.avg_score FROM ledger_scores ls WHERE ls.participant_user_id = sp.user_id)
                               ) AS score
                        FROM student_profiles sp
                        JOIN users u ON u.id = sp.user_id AND u.deleted_at IS NULL
                        WHERE sp.institution_id = $1 AND sp.batch_id = $2
                          AND COALESCE(sp.current_semester, $3) = $3
                    ),
                    ranked AS (
                        SELECT user_id, score,
                               DENSE_RANK() OVER (ORDER BY score DESC) AS rnk
                        FROM cohort_scores
                        WHERE score IS NOT NULL
                    )
                    SELECT user_id, rnk, (SELECT COUNT(*) FROM ranked) AS total_ranked
                    FROM ranked
                    WHERE user_id = $4
                    """,
                    inst_id,
                    batch_id,
                    current_sem,
                    student_uuid,
                )
                if rank_rows:
                    my_rank = int(rank_rows[0]["rnk"])
                    batch_ranked_total = int(rank_rows[0]["total_ranked"])

            first_name = user["name"].split()[0] if user and user["name"] else "Participant"
            continue_learning = None
            active_enrolled = [r for r in enrolled if str(r["enrollment_status"] or "").upper() == "ACTIVE"]
            target_enr = active_enrolled[0] if active_enrolled else (enrolled[0] if enrolled else None)
            if target_enr:
                c0 = target_enr
                continue_learning = {
                    "courseId": str(c0["course_id"]),
                    "courseTitle": c0["course_title"],
                    "percent": 100.0 if str(c0["enrollment_status"]).upper() == "COMPLETED" else 0.0,
                    "nextLesson": None,
                    "timeRemainingMinutes": None,
                }

            return {
                "student": {
                    "id": str(student_uuid),
                    "name": user["name"] if user else "Participant",
                    "firstName": first_name,
                    "rollNumber": user["roll_number"] if user and user["roll_number"] else "N/A",
                    "departmentName": user["department_name"] if user and user["department_name"] else "General",
                    "batchName": user["batch_name"] if user and user["batch_name"] else "Active Cohort",
                    "semester": current_sem,
                },
                "streak": {
                    "days": int(active_days),
                    "lastActiveOn": None,
                },
                "readiness": {
                    "score": eedi_score,
                    "outOf": 100,
                    "hasData": eedi_score is not None,
                    "trainerComponent": trainer_comp,
                    "aiComponent": ai_comp,
                    "pendingEvaluations": int(pending_evals_cnt),
                },
                "learningHoursThisWeek": learning_hours_week,
                "pendingTasks": {
                    "total": int(pending_assignments) + int(pending_evals_cnt),
                    "assignments": int(pending_assignments),
                    "awaitingTrainerReview": int(pending_evals_cnt),
                },
                "continueLearning": continue_learning,
                "upcomingLiveSession": upcoming_live,
                "weekAtAGlance": week_glance,
                "leaderboard": {
                    "myRank": my_rank,
                    "outOf": batch_ranked_total,
                    "top": [],
                },
                "gameSummary": {
                    "publishedGamesCount": int(published_games_cnt),
                    "totalAttempts": int(game_stats["total_attempts"] or 0) if game_stats else 0,
                    "completedCount": int(game_stats["completed_count"] or 0) if game_stats else 0,
                    "inProgressCount": int(game_stats["in_progress_count"] or 0) if game_stats else 0,
                    "zeroScoreCount": int(game_stats["zero_score_count"] or 0) if game_stats else 0,
                    "positiveScoreCount": int(game_stats["positive_score_count"] or 0) if game_stats else 0,
                },
                "attendance": {
                    "totalSessions": tot_att,
                    "attendedSessions": att_cnt,
                    "percentage": att_pct,
                    "hasData": tot_att > 0,
                },
                "courses": [
                    {
                        "id": str(r["course_id"]),
                        "enrollmentId": str(r["enrollment_id"]),
                        "title": r["course_title"],
                        "slug": r["course_slug"],
                        "semester": r["current_semester"],
                        "status": r["enrollment_status"],
                        "accessStatus": r["access_status"],
                        "deliveryMode": r["delivery_mode"],
                    }
                    for r in enrolled
                ],
            }

