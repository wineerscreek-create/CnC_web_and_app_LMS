"""Semester Lifecycle Management Service.

Extends the existing course schema, 4-year batch, enrollment, and fee-payment architecture:
- Priority resolution: STUDENT > BATCH > COURSE (never overwrites student-specific overrides)
- Consistent server-side date/time policy (Asia/Kolkata)
- Transactional, concurrency-safe semester upgrades with idempotency keys
- Never freezes the full student account; only locks expired semester learning activities
- Never creates duplicate batches, enrollments, or invoices
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.authz.context import ScopeContext
from app.authz.roles import Role
from app.core.errors import BusinessRuleViolation, NotFound, ScopeForbidden, ValidationError
from app.db.postgres import get_pg_connection

IST = timezone(timedelta(hours=5, minutes=30))
VALID_STATUSES = ("DRAFT", "UPCOMING", "ACTIVE", "EXPIRED", "COMPLETED")
VALID_SCOPES = ("COURSE", "BATCH", "STUDENT")


def _today_ist() -> date:
    return datetime.now(IST).date()


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _safe_uuid(val: Any) -> uuid.UUID | None:
    if isinstance(val, uuid.UUID):
        return val
    try:
        return uuid.UUID(str(val))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    return date.fromisoformat(str(val).strip()[:10])


def compute_effective_status(
    *,
    configured_status: str | None,
    start_date: date | None,
    end_date: date | None,
    reopened_until: datetime | None = None,
    today: date | None = None,
) -> str:
    """Compute authoritative server-side semester status."""
    today = today or _today_ist()
    base = (configured_status or "DRAFT").upper()
    if base == "COMPLETED":
        return "COMPLETED"
    if reopened_until is not None:
        ru = reopened_until if reopened_until.tzinfo else reopened_until.replace(tzinfo=timezone.utc)
        if ru > _now_utc():
            return "ACTIVE"
    if start_date is None and end_date is None:
        return base if base in VALID_STATUSES else "DRAFT"
    if start_date is not None and today < start_date:
        return "UPCOMING"
    if end_date is not None and today > end_date:
        return "EXPIRED"
    return "ACTIVE"


def _remaining_days(end_date: date | None, today: date | None = None) -> int | None:
    if end_date is None:
        return None
    today = today or _today_ist()
    return (end_date - today).days


async def _resolve_schedule_row(
    conn: Any,
    *,
    course_id: uuid.UUID,
    semester_number: int,
    batch_id: uuid.UUID | None,
    student_user_id: uuid.UUID | None,
) -> dict[str, Any] | None:
    """Resolve schedule strictly by priority: STUDENT > BATCH > COURSE > course_semester_configs."""
    row = None
    if student_user_id is not None:
        row = await conn.fetchrow(
            """
            SELECT *, 'STUDENT' AS resolved_scope
            FROM semester_schedules
            WHERE course_id = $1 AND semester_number = $2
              AND scope_type = 'STUDENT' AND student_user_id = $3
            LIMIT 1
            """,
            course_id,
            semester_number,
            student_user_id,
        )
    if row is None and batch_id is not None:
        row = await conn.fetchrow(
            """
            SELECT *, 'BATCH' AS resolved_scope
            FROM semester_schedules
            WHERE course_id = $1 AND semester_number = $2
              AND scope_type = 'BATCH' AND batch_id = $3
            LIMIT 1
            """,
            course_id,
            semester_number,
            batch_id,
        )
    if row is None:
        row = await conn.fetchrow(
            """
            SELECT *, 'COURSE' AS resolved_scope
            FROM semester_schedules
            WHERE course_id = $1 AND semester_number = $2
              AND scope_type = 'COURSE'
            LIMIT 1
            """,
            course_id,
            semester_number,
        )
    if row is not None:
        return dict(row)

    # Fallback to existing course_semester_configs if present
    csc = await conn.fetchrow(
        """
        SELECT id, course_id, semester_number, start_date, end_date,
               upgrade_eligibility_date, status, auto_progression_enabled,
               fee_required, fee_amount, notes, created_at, updated_at
        FROM course_semester_configs
        WHERE course_id = $1 AND semester_number = $2 AND is_active = TRUE
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        course_id,
        semester_number,
    )
    if csc:
        d = dict(csc)
        d["resolved_scope"] = "COURSE_CONFIG"
        d["fee_exempt"] = False
        d["reopened_until"] = None
        return d
    return None


def _serialize_schedule(row: dict[str, Any] | None, *, semester_number: int, course_default_fee: float | None = None) -> dict[str, Any]:
    today = _today_ist()
    if not row:
        return {
            "id": None,
            "semesterNumber": semester_number,
            "scopeType": "UNCONFIGURED",
            "startDate": None,
            "endDate": None,
            "upgradeEligibilityDate": None,
            "configuredStatus": "DRAFT",
            "effectiveStatus": "DRAFT",
            "remainingDays": None,
            "autoProgressionEnabled": False,
            "feeRequired": True,
            "feeAmount": course_default_fee,
            "feeExempt": False,
            "reopenedUntil": None,
            "isExpired": False,
            "isConfigured": False,
            "notes": None,
        }
    sd = row.get("start_date")
    ed = row.get("end_date")
    ued = row.get("upgrade_eligibility_date")
    ru = row.get("reopened_until")
    eff = compute_effective_status(
        configured_status=row.get("status"),
        start_date=sd,
        end_date=ed,
        reopened_until=ru,
        today=today,
    )
    fee_val = row.get("fee_amount")
    return {
        "id": str(row["id"]) if row.get("id") else None,
        "courseId": str(row["course_id"]) if row.get("course_id") else None,
        "semesterNumber": int(row.get("semester_number") or semester_number),
        "scopeType": row.get("resolved_scope") or row.get("scope_type") or "COURSE",
        "institutionId": str(row["institution_id"]) if row.get("institution_id") else None,
        "batchId": str(row["batch_id"]) if row.get("batch_id") else None,
        "studentUserId": str(row["student_user_id"]) if row.get("student_user_id") else None,
        "startDate": sd.isoformat() if sd else None,
        "endDate": ed.isoformat() if ed else None,
        "upgradeEligibilityDate": ued.isoformat() if ued else None,
        "configuredStatus": (row.get("status") or "DRAFT").upper(),
        "effectiveStatus": eff,
        "remainingDays": _remaining_days(ed, today),
        "autoProgressionEnabled": bool(row.get("auto_progression_enabled")),
        "feeRequired": bool(row.get("fee_required", True)),
        "feeAmount": float(fee_val) if fee_val is not None else course_default_fee,
        "feeExempt": bool(row.get("fee_exempt", False)),
        "reopenedUntil": ru.isoformat() if ru else None,
        "isExpired": eff == "EXPIRED",
        "isConfigured": bool(sd or ed or row.get("status") not in (None, "DRAFT")),
        "notes": row.get("notes"),
    }


async def upsert_semester_schedule(payload: dict[str, Any], ctx: ScopeContext) -> dict[str, Any]:
    """Create or update a COURSE, BATCH, or STUDENT semester schedule with RBAC & audit logging."""
    if ctx.role not in (Role.SUPER_ADMIN, Role.ADMIN):
        raise ScopeForbidden("Only Super Admin or authorized Admin can configure semester schedules.")

    course_id = _safe_uuid(payload.get("courseId"))
    if not course_id:
        raise ValidationError("Valid courseId is required.")

    try:
        semester_number = int(payload.get("semesterNumber") or 0)
    except (TypeError, ValueError):
        raise ValidationError("semesterNumber must be an integer between 1 and 8.")
    if not 1 <= semester_number <= 8:
        raise ValidationError("semesterNumber must be between 1 and 8.")

    scope_type = str(payload.get("scopeType") or "COURSE").upper()
    if scope_type not in VALID_SCOPES:
        raise ValidationError(f"scopeType must be one of {', '.join(VALID_SCOPES)}.")

    if scope_type == "COURSE" and ctx.role != Role.SUPER_ADMIN:
        raise ScopeForbidden("Only Super Admin can edit global course-level semester schedules.")

    batch_id = _safe_uuid(payload.get("batchId")) if payload.get("batchId") else None
    student_user_id = _safe_uuid(payload.get("studentUserId")) if payload.get("studentUserId") else None

    if scope_type == "BATCH" and not batch_id:
        raise ValidationError("batchId is required for BATCH scope schedules.")
    if scope_type == "STUDENT" and not student_user_id:
        raise ValidationError("studentUserId is required for STUDENT scope schedules.")
    if scope_type == "COURSE":
        batch_id = None
        student_user_id = None
    elif scope_type == "BATCH":
        student_user_id = None

    start_date = _parse_date(payload.get("startDate"))
    end_date = _parse_date(payload.get("endDate"))
    upgrade_date = _parse_date(payload.get("upgradeEligibilityDate"))
    if start_date and end_date and end_date < start_date:
        raise ValidationError("endDate cannot be earlier than startDate.")

    status = str(payload.get("status") or "DRAFT").upper()
    if status not in VALID_STATUSES:
        raise ValidationError(f"status must be one of {', '.join(VALID_STATUSES)}.")

    auto_prog = bool(payload.get("autoProgressionEnabled", False))
    fee_required = bool(payload.get("feeRequired", True))
    fee_exempt = bool(payload.get("feeExempt", False))
    fee_exempt_reason = (payload.get("feeExemptReason") or "").strip() or None
    notes = (payload.get("notes") or "").strip() or None
    reason = (payload.get("reason") or "Semester schedule updated").strip()

    raw_fee = payload.get("feeAmount")
    fee_amount = None
    if raw_fee is not None and raw_fee != "":
        fee_amount = float(raw_fee)
        if fee_amount < 0:
            raise ValidationError("feeAmount cannot be negative.")

    actor_id = _safe_uuid(ctx.user_id)
    inst_id = _safe_uuid(ctx.college_id)

    async with get_pg_connection() as conn:
        async with conn.transaction():
            course = await conn.fetchrow("SELECT id, semester_fee FROM courses WHERE id = $1 AND deleted_at IS NULL", course_id)
            if not course:
                raise NotFound("Course not found.")

            target_inst_id = inst_id
            if batch_id:
                b_row = await conn.fetchrow("SELECT id, institution_id FROM batches WHERE id = $1 AND deleted_at IS NULL", batch_id)
                if not b_row:
                    raise NotFound("Batch not found.")
                if ctx.role == Role.ADMIN and inst_id and b_row["institution_id"] != inst_id:
                    raise ScopeForbidden("You cannot configure schedules for another institution's batch.")
                target_inst_id = b_row["institution_id"]

            if student_user_id:
                u_row = await conn.fetchrow("SELECT id, institution_id FROM users WHERE id = $1 AND deleted_at IS NULL", student_user_id)
                if not u_row:
                    raise NotFound("Student not found.")
                if ctx.role == Role.ADMIN and inst_id and u_row["institution_id"] != inst_id:
                    raise ScopeForbidden("You cannot configure schedules for another institution's student.")
                target_inst_id = u_row["institution_id"]

            if scope_type == "COURSE":
                prev = await conn.fetchrow(
                    "SELECT * FROM semester_schedules WHERE course_id = $1 AND semester_number = $2 AND scope_type = 'COURSE'",
                    course_id, semester_number,
                )
            elif scope_type == "BATCH":
                prev = await conn.fetchrow(
                    "SELECT * FROM semester_schedules WHERE course_id = $1 AND semester_number = $2 AND scope_type = 'BATCH' AND batch_id = $3",
                    course_id, semester_number, batch_id,
                )
            else:
                prev = await conn.fetchrow(
                    "SELECT * FROM semester_schedules WHERE course_id = $1 AND semester_number = $2 AND scope_type = 'STUDENT' AND student_user_id = $3",
                    course_id, semester_number, student_user_id,
                )

            prev_state = {
                "startDate": prev["start_date"].isoformat() if prev and prev["start_date"] else None,
                "endDate": prev["end_date"].isoformat() if prev and prev["end_date"] else None,
                "status": prev["status"] if prev else None,
                "feeAmount": float(prev["fee_amount"]) if prev and prev["fee_amount"] is not None else None,
            } if prev else {}

            if prev:
                saved = await conn.fetchrow(
                    """
                    UPDATE semester_schedules
                    SET start_date = $1,
                        end_date = $2,
                        upgrade_eligibility_date = $3,
                        status = $4,
                        auto_progression_enabled = $5,
                        fee_required = $6,
                        fee_amount = $7,
                        fee_exempt = $8,
                        fee_exempt_reason = $9,
                        notes = $10,
                        institution_id = $11,
                        updated_by = $12,
                        updated_at = NOW()
                    WHERE id = $13
                    RETURNING *
                    """,
                    start_date, end_date, upgrade_date, status, auto_prog,
                    fee_required, fee_amount, fee_exempt, fee_exempt_reason,
                    notes, target_inst_id, actor_id, prev["id"],
                )
            else:
                saved = await conn.fetchrow(
                    """
                    INSERT INTO semester_schedules (
                        course_id, semester_number, scope_type, institution_id, batch_id, student_user_id,
                        start_date, end_date, upgrade_eligibility_date, status,
                        auto_progression_enabled, fee_required, fee_amount,
                        fee_exempt, fee_exempt_reason, notes, updated_by
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17)
                    RETURNING *
                    """,
                    course_id, semester_number, scope_type, target_inst_id, batch_id, student_user_id,
                    start_date, end_date, upgrade_date, status,
                    auto_prog, fee_required, fee_amount, fee_exempt, fee_exempt_reason, notes, actor_id,
                )

            serialized = _serialize_schedule(
                dict(saved),
                semester_number=semester_number,
                course_default_fee=float(course["semester_fee"]) if course["semester_fee"] is not None else None,
            )

            await conn.execute(
                """
                INSERT INTO semester_progression_events (
                    student_user_id, institution_id, batch_id, course_id,
                    from_semester, to_semester, action, previous_state, new_state,
                    actor_user_id, actor_role, reason
                )
                VALUES ($1, $2, $3, $4, $5, $5, 'SCHEDULE_SET', $6::jsonb, $7::jsonb, $8, $9, $10)
                """,
                student_user_id, target_inst_id, batch_id, course_id,
                semester_number, json.dumps(prev_state), json.dumps(serialized),
                actor_id, ctx.role.value, reason,
            )

            return serialized


async def get_student_semester_lifecycle(user_id: uuid.UUID, enrollment_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Return authoritative semester lifecycle snapshot for a student (never invents dates)."""
    today = _today_ist()
    async with get_pg_connection() as conn:
        if enrollment_id:
            enr = await conn.fetchrow(
                """
                SELECT e.id, e.participant_user_id, e.course_id, e.institution_id, e.batch_id,
                       e.current_semester, e.enrollment_status::text AS enrollment_status,
                       e.access_status::text AS access_status, e.payment_status::text AS payment_status,
                       c.title AS course_title, c.semester_fee, c.total_periods
                FROM enrollments e
                JOIN courses c ON c.id = e.course_id
                WHERE e.id = $1 AND e.participant_user_id = $2
                """,
                enrollment_id, user_id,
            )
        else:
            enr = await conn.fetchrow(
                """
                SELECT e.id, e.participant_user_id, e.course_id, e.institution_id, e.batch_id,
                       e.current_semester, e.enrollment_status::text AS enrollment_status,
                       e.access_status::text AS access_status, e.payment_status::text AS payment_status,
                       c.title AS course_title, c.semester_fee, c.total_periods
                FROM enrollments e
                JOIN courses c ON c.id = e.course_id
                WHERE e.participant_user_id = $1
                ORDER BY e.updated_at DESC
                LIMIT 1
                """,
                user_id,
            )

        if not enr:
            sp_sem = await conn.fetchval("SELECT current_semester FROM student_profiles WHERE user_id = $1", user_id)
            return {
                "hasEnrollment": False,
                "currentSemester": int(sp_sem or 1),
                "nextSemester": int(sp_sem or 1) + 1 if int(sp_sem or 1) < 8 else None,
                "effectiveStatus": "DRAFT",
                "isExpired": False,
                "upgradeEligible": False,
                "upgradeEligibilityReason": "No active course enrollment found.",
                "feeStatus": "NOT_APPLICABLE",
            }

        cur_sem = int(enr["current_semester"] or 1)
        max_sem = min(8, int(enr["total_periods"] or 8))
        next_sem = cur_sem + 1 if cur_sem < max_sem else None
        course_default_fee = float(enr["semester_fee"]) if enr["semester_fee"] is not None else None

        cur_row = await _resolve_schedule_row(
            conn,
            course_id=enr["course_id"],
            semester_number=cur_sem,
            batch_id=enr["batch_id"],
            student_user_id=user_id,
        )
        cur_sched = _serialize_schedule(cur_row, semester_number=cur_sem, course_default_fee=course_default_fee)

        next_sched = None
        fee_status = "NOT_APPLICABLE"
        next_payment = None
        if next_sem is not None:
            next_row = await _resolve_schedule_row(
                conn,
                course_id=enr["course_id"],
                semester_number=next_sem,
                batch_id=enr["batch_id"],
                student_user_id=user_id,
            )
            next_sched = _serialize_schedule(next_row, semester_number=next_sem, course_default_fee=course_default_fee)

            pay_row = await conn.fetchrow(
                """
                SELECT id, status::text AS status, amount, created_at
                FROM payments
                WHERE participant_user_id = $1 AND course_id = $2 AND semester = $3
                  AND status::text IN ('VERIFIED', 'PENDING', 'PROCESSING')
                ORDER BY CASE status::text WHEN 'VERIFIED' THEN 0 WHEN 'PROCESSING' THEN 1 ELSE 2 END, created_at DESC
                LIMIT 1
                """,
                user_id, enr["course_id"], next_sem,
            )
            if pay_row:
                next_payment = {
                    "id": str(pay_row["id"]),
                    "status": pay_row["status"],
                    "amount": float(pay_row["amount"] or 0),
                }
            if next_sched["feeExempt"] or not next_sched["feeRequired"] or (next_sched["feeAmount"] or 0) <= 0:
                fee_status = "EXEMPT"
            elif pay_row and pay_row["status"] == "VERIFIED":
                fee_status = "PAID"
            elif pay_row and pay_row["status"] in ("PENDING", "PROCESSING"):
                fee_status = "PENDING"
            else:
                fee_status = "PAYMENT_REQUIRED"

        # Upgrade eligibility: current semester expired AND next semester exists & eligibility date reached
        elig_date_ok = True
        if next_sched and next_sched["upgradeEligibilityDate"]:
            elig_date_ok = today >= date.fromisoformat(next_sched["upgradeEligibilityDate"])

        upgrade_eligible = False
        reason = None
        if next_sem is None:
            reason = "You are in the final semester."
        elif not cur_sched["isExpired"]:
            reason = "Current semester has not expired yet."
        elif not next_sched or not next_sched["isConfigured"]:
            reason = f"Semester {next_sem} schedule has not been configured yet."
        elif not elig_date_ok:
            reason = f"Upgrade opens on {next_sched['upgradeEligibilityDate']}."
        else:
            upgrade_eligible = True
            reason = (
                "Ready to upgrade immediately."
                if fee_status in ("PAID", "EXEMPT")
                else "Payment verification required before activating the next semester."
                if fee_status == "PENDING"
                else "Complete semester fee payment to unlock the next semester."
            )

        return {
            "hasEnrollment": True,
            "enrollmentId": str(enr["id"]),
            "courseId": str(enr["course_id"]),
            "courseTitle": enr["course_title"],
            "batchId": str(enr["batch_id"]) if enr["batch_id"] else None,
            "currentSemester": cur_sem,
            "nextSemester": next_sem,
            "currentSchedule": cur_sched,
            "nextSchedule": next_sched,
            "effectiveStatus": cur_sched["effectiveStatus"],
            "isExpired": cur_sched["isExpired"],
            "remainingDays": cur_sched["remainingDays"],
            "upgradeEligible": upgrade_eligible,
            "upgradeEligibilityReason": reason,
            "feeStatus": fee_status,
            "feeAmount": next_sched["feeAmount"] if next_sched else None,
            "nextPayment": next_payment,
        }


async def request_semester_upgrade(user_id: uuid.UUID, enrollment_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Server-enforced, concurrency-safe transactional semester upgrade workflow."""
    today = _today_ist()
    async with get_pg_connection() as conn:
        async with conn.transaction():
            # Lock the student's enrollment row to prevent concurrent duplicate upgrades
            if enrollment_id:
                enr = await conn.fetchrow(
                    """
                    SELECT e.id, e.participant_user_id, e.course_id, e.institution_id, e.batch_id,
                           e.current_semester, c.semester_fee, c.total_periods
                    FROM enrollments e
                    JOIN courses c ON c.id = e.course_id
                    WHERE e.id = $1 AND e.participant_user_id = $2
                    FOR UPDATE
                    """,
                    enrollment_id, user_id,
                )
            else:
                enr = await conn.fetchrow(
                    """
                    SELECT e.id, e.participant_user_id, e.course_id, e.institution_id, e.batch_id,
                           e.current_semester, c.semester_fee, c.total_periods
                    FROM enrollments e
                    JOIN courses c ON c.id = e.course_id
                    WHERE e.participant_user_id = $1
                    ORDER BY e.updated_at DESC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    user_id,
                )

            if not enr:
                raise NotFound("No active enrollment found for semester upgrade.")

            cur_sem = int(enr["current_semester"] or 1)
            max_sem = min(8, int(enr["total_periods"] or 8))
            if cur_sem >= max_sem:
                raise BusinessRuleViolation("Already at the final semester.")

            next_sem = cur_sem + 1
            cur_row = await _resolve_schedule_row(
                conn, course_id=enr["course_id"], semester_number=cur_sem,
                batch_id=enr["batch_id"], student_user_id=user_id,
            )
            cur_sched = _serialize_schedule(cur_row, semester_number=cur_sem)
            if not cur_sched["isExpired"]:
                raise BusinessRuleViolation(
                    f"Semester {cur_sem} has not expired yet. Upgrade is not permitted."
                )

            next_row = await _resolve_schedule_row(
                conn, course_id=enr["course_id"], semester_number=next_sem,
                batch_id=enr["batch_id"], student_user_id=user_id,
            )
            default_fee = float(enr["semester_fee"]) if enr["semester_fee"] is not None else 0.0
            next_sched = _serialize_schedule(next_row, semester_number=next_sem, course_default_fee=default_fee)
            if not next_sched["isConfigured"]:
                raise BusinessRuleViolation(f"Semester {next_sem} has not been configured yet.")
            if next_sched["upgradeEligibilityDate"] and today < date.fromisoformat(next_sched["upgradeEligibilityDate"]):
                raise BusinessRuleViolation(f"Upgrade to Semester {next_sem} opens on {next_sched['upgradeEligibilityDate']}.")

            pay_row = await conn.fetchrow(
                """
                SELECT id, status::text AS status, amount
                FROM payments
                WHERE participant_user_id = $1 AND course_id = $2 AND semester = $3
                  AND status::text IN ('VERIFIED', 'PENDING', 'PROCESSING')
                ORDER BY CASE status::text WHEN 'VERIFIED' THEN 0 ELSE 1 END, created_at DESC
                LIMIT 1
                """,
                user_id, enr["course_id"], next_sem,
            )

            fee_required = next_sched["feeRequired"] and not next_sched["feeExempt"] and (next_sched["feeAmount"] or 0) > 0
            verified_payment_id = pay_row["id"] if (pay_row and pay_row["status"] == "VERIFIED") else None

            if fee_required and not verified_payment_id:
                status_code = "PAYMENT_PENDING" if (pay_row and pay_row["status"] in ("PENDING", "PROCESSING")) else "PAYMENT_REQUIRED"
                return {
                    "upgraded": False,
                    "status": status_code,
                    "currentSemester": cur_sem,
                    "nextSemester": next_sem,
                    "feeAmount": next_sched["feeAmount"],
                    "paymentId": str(pay_row["id"]) if pay_row else None,
                    "message": (
                        f"Your payment for Semester {next_sem} is pending verification."
                        if status_code == "PAYMENT_PENDING"
                        else f"Payment of ₹{next_sched['feeAmount']:.2f} is required to activate Semester {next_sem}."
                    ),
                }

            idem_key = f"upgrade:{enr['id']}:{cur_sem}->{next_sem}"
            existing_event = await conn.fetchval(
                "SELECT id FROM semester_progression_events WHERE idempotency_key = $1",
                idem_key,
            )
            if existing_event:
                return {
                    "upgraded": True,
                    "alreadyUpgraded": True,
                    "status": "ACTIVE",
                    "currentSemester": next_sem,
                    "message": f"Already upgraded to Semester {next_sem}.",
                }

            # Close previous period as read-only history (preserve all records!)
            await conn.execute(
                """
                UPDATE enrollment_periods
                SET period_status = 'COMPLETED'
                WHERE enrollment_id = $1 AND COALESCE(period_number, semester) = $2
                """,
                enr["id"], cur_sem,
            )

            # Advance existing enrollment & student_profiles (never split batch!)
            await conn.execute(
                """
                UPDATE enrollments
                SET current_semester = $1,
                    current_period = $1,
                    current_period_name = $2,
                    access_status = 'ACTIVE'::access_status_enum,
                    enrollment_status = 'ACTIVE'::enrollment_status_enum,
                    updated_at = NOW()
                WHERE id = $3
                """,
                next_sem, f"Semester {next_sem}", enr["id"],
            )
            await conn.execute(
                """
                UPDATE student_profiles
                SET current_semester = $1,
                    updated_at = NOW()
                WHERE user_id = $2
                """,
                next_sem, user_id,
            )

            await conn.execute(
                """
                INSERT INTO semester_progression_events (
                    enrollment_id, student_user_id, institution_id, batch_id, course_id,
                    from_semester, to_semester, action, previous_state, new_state,
                    payment_id, actor_user_id, actor_role, reason, idempotency_key
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, 'UPGRADE_COMPLETED', $8::jsonb, $9::jsonb, $10, $2, 'STUDENT', $11, $12)
                """,
                enr["id"], user_id, enr["institution_id"], enr["batch_id"], enr["course_id"],
                cur_sem, next_sem,
                json.dumps({"semester": cur_sem, "status": "EXPIRED"}),
                json.dumps({"semester": next_sem, "status": "ACTIVE"}),
                verified_payment_id,
                "Fee verified upgrade" if verified_payment_id else "Exempt/free semester upgrade",
                idem_key,
            )

            return {
                "upgraded": True,
                "status": "ACTIVE",
                "previousSemester": cur_sem,
                "currentSemester": next_sem,
                "message": f"Successfully upgraded from Semester {cur_sem} to Semester {next_sem}.",
            }


async def manual_reopen_semester(payload: dict[str, Any], ctx: ScopeContext) -> dict[str, Any]:
    """Manually reopen an expired semester for a student/batch with mandatory audit reason."""
    if ctx.role not in (Role.SUPER_ADMIN, Role.ADMIN):
        raise ScopeForbidden("Only Super Admin or authorized Admin can reopen semester access.")
    reason = (payload.get("reason") or "").strip()
    if len(reason) < 5:
        raise ValidationError("A clear reason (at least 5 characters) is required for manual reopening.")
    course_id = _safe_uuid(payload.get("courseId"))
    student_user_id = _safe_uuid(payload.get("studentUserId"))
    semester_number = int(payload.get("semesterNumber") or 0)
    reopen_until_raw = payload.get("reopenedUntil")
    if not course_id or not student_user_id or not 1 <= semester_number <= 8 or not reopen_until_raw:
        raise ValidationError("courseId, studentUserId, semesterNumber (1-8), and reopenedUntil are required.")

    reopened_until = datetime.fromisoformat(str(reopen_until_raw).replace("Z", "+00:00"))
    actor_id = _safe_uuid(ctx.user_id)
    inst_id = _safe_uuid(ctx.college_id)

    async with get_pg_connection() as conn:
        async with conn.transaction():
            u_row = await conn.fetchrow("SELECT id, institution_id FROM users WHERE id = $1 AND deleted_at IS NULL", student_user_id)
            if not u_row:
                raise NotFound("Student not found.")
            if ctx.role == Role.ADMIN and inst_id and u_row["institution_id"] != inst_id:
                raise ScopeForbidden("You cannot reopen semester access for another institution's student.")

            saved = await conn.fetchrow(
                """
                INSERT INTO semester_schedules (
                    course_id, semester_number, scope_type, institution_id, student_user_id,
                    status, reopened_until, updated_by
                )
                VALUES ($1, $2, 'STUDENT', $3, $4, 'ACTIVE', $5, $6)
                ON CONFLICT (course_id, semester_number, student_user_id) WHERE scope_type = 'STUDENT'
                DO UPDATE SET reopened_until = EXCLUDED.reopened_until,
                              status = 'ACTIVE',
                              updated_by = EXCLUDED.updated_by,
                              updated_at = NOW()
                RETURNING *
                """,
                course_id, semester_number, u_row["institution_id"], student_user_id, reopened_until, actor_id,
            )
            await conn.execute(
                """
                INSERT INTO semester_progression_events (
                    student_user_id, institution_id, course_id, from_semester, to_semester,
                    action, previous_state, new_state, actor_user_id, actor_role, reason
                )
                VALUES ($1, $2, $3, $4, $4, 'MANUAL_REOPEN', '{"status":"EXPIRED"}'::jsonb, $5::jsonb, $6, $7, $8)
                """,
                student_user_id, u_row["institution_id"], course_id, semester_number,
                json.dumps({"status": "ACTIVE", "reopenedUntil": reopened_until.isoformat()}),
                actor_id, ctx.role.value, reason,
            )
            return _serialize_schedule(dict(saved), semester_number=semester_number)


async def list_schedules(ctx: ScopeContext, course_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    if ctx.role not in (Role.SUPER_ADMIN, Role.ADMIN):
        raise ScopeForbidden("Not authorized to view semester schedules.")
    conds = ["1=1"]
    params: list[Any] = []
    if ctx.role == Role.ADMIN:
        inst_uuid = _safe_uuid(ctx.college_id)
        if not inst_uuid:
            raise ScopeForbidden("Institution scope required.")
        params.append(inst_uuid)
        conds.append(f"(ss.institution_id = ${len(params)} OR ss.scope_type = 'COURSE')")
    if course_id:
        params.append(course_id)
        conds.append(f"ss.course_id = ${len(params)}")
    where_sql = " AND ".join(conds)

    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT ss.*, c.title AS course_title, b.name AS batch_name, u.name AS student_name
            FROM semester_schedules ss
            JOIN courses c ON c.id = ss.course_id
            LEFT JOIN batches b ON b.id = ss.batch_id
            LEFT JOIN users u ON u.id = ss.student_user_id
            WHERE {where_sql}
            ORDER BY ss.course_id, ss.semester_number ASC, ss.scope_type ASC
            """,
            *params,
        )
        out = []
        for r in rows:
            item = _serialize_schedule(dict(r), semester_number=int(r["semester_number"]))
            item["courseTitle"] = r["course_title"]
            item["batchName"] = r["batch_name"]
            item["studentName"] = r["student_name"]
            out.append(item)
        return out


async def list_progression_history(ctx: ScopeContext, limit: int = 50) -> list[dict[str, Any]]:
    if ctx.role not in (Role.SUPER_ADMIN, Role.ADMIN):
        raise ScopeForbidden("Not authorized to view semester progression history.")
    conds = ["1=1"]
    params: list[Any] = []
    if ctx.role == Role.ADMIN:
        inst_uuid = _safe_uuid(ctx.college_id)
        if not inst_uuid:
            raise ScopeForbidden("Institution scope required.")
        params.append(inst_uuid)
        conds.append(f"e.institution_id = ${len(params)}")
    params.append(min(200, max(1, limit)))
    where_sql = " AND ".join(conds)
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT e.*, u.name AS student_name, a.name AS actor_name, c.title AS course_title
            FROM semester_progression_events e
            LEFT JOIN users u ON u.id = e.student_user_id
            LEFT JOIN users a ON a.id = e.actor_user_id
            LEFT JOIN courses c ON c.id = e.course_id
            WHERE {where_sql}
            ORDER BY e.created_at DESC
            LIMIT ${len(params)}
            """,
            *params,
        )
        return [
            {
                "id": str(r["id"]),
                "action": r["action"],
                "studentName": r["student_name"],
                "actorName": r["actor_name"],
                "actorRole": r["actor_role"],
                "courseTitle": r["course_title"],
                "fromSemester": r["from_semester"],
                "toSemester": r["to_semester"],
                "reason": r["reason"],
                "createdAt": r["created_at"].isoformat() if r["created_at"] else None,
            }
            for r in rows
        ]


async def assert_semester_content_access(
    conn: Any,
    *,
    user_id: uuid.UUID,
    course_id: uuid.UUID | None = None,
    enrollment_id: uuid.UUID | None = None,
    action: str = "access active learning content",
) -> None:
    """Server-side semester deadline enforcement.

    Raises BusinessRuleViolation when the student's current semester is EXPIRED
    and not manually reopened via ``reopened_until``.
    Safely allows access when:
      - Migration 051 tables are not yet deployed, OR
      - No active deadline schedule is configured (DRAFT / NULL dates), OR
      - A Super Admin / Admin has manually reopened the semester.
    Never blocks login, profile, payment history, or historical academic records.
    """
    has_table = await conn.fetchval("SELECT to_regclass('public.semester_schedules')")
    if not has_table:
        return

    if enrollment_id:
        enr = await conn.fetchrow(
            "SELECT id, course_id, batch_id, current_semester FROM enrollments WHERE id = $1 AND participant_user_id = $2",
            enrollment_id,
            user_id,
        )
    elif course_id:
        enr = await conn.fetchrow(
            "SELECT id, course_id, batch_id, current_semester FROM enrollments WHERE course_id = $1 AND participant_user_id = $2 LIMIT 1",
            course_id,
            user_id,
        )
    else:
        enr = await conn.fetchrow(
            "SELECT id, course_id, batch_id, current_semester FROM enrollments WHERE participant_user_id = $1 ORDER BY updated_at DESC LIMIT 1",
            user_id,
        )

    if not enr:
        return

    cur_sem = int(enr["current_semester"] or 1)
    sched_row = await _resolve_schedule_row(
        conn,
        course_id=enr["course_id"],
        semester_number=cur_sem,
        batch_id=enr["batch_id"],
        student_user_id=user_id,
    )
    sched = _serialize_schedule(sched_row, semester_number=cur_sem)
    if sched["isExpired"]:
        raise BusinessRuleViolation(
            f"Semester {cur_sem} has expired on {sched['endDate']}. "
            f"You cannot {action} until you upgrade to the next semester or an administrator reopens access."
        )


async def run_auto_progression_sweep(limit: int = 200) -> dict[str, Any]:
    """Scheduled/cron-safe automatic progression sweep.

    Explicitly never charges students and never advances students whose payment is
    pending or missing. Advances ONLY expired enrollments whose resolved schedule
    has ``auto_progression_enabled = TRUE`` AND whose next semester is paid/exempt/free.
    Uses ``request_semester_upgrade`` for row-level locking and idempotency.
    """
    summary = {
        "scanned": 0,
        "upgraded": 0,
        "skippedPaymentRequired": 0,
        "skippedNotEligible": 0,
        "errors": 0,
    }
    async with get_pg_connection() as conn:
        candidates = await conn.fetch(
            """
            SELECT e.id AS enrollment_id, e.participant_user_id, e.course_id, e.batch_id, e.current_semester
            FROM enrollments e
            WHERE e.current_semester < 8
              AND e.enrollment_status::text = 'ACTIVE'
            ORDER BY e.updated_at ASC
            LIMIT $1
            """,
            max(1, min(1000, limit)),
        )
        for c in candidates:
            sched_row = await _resolve_schedule_row(
                conn,
                course_id=c["course_id"],
                semester_number=int(c["current_semester"]),
                batch_id=c["batch_id"],
                student_user_id=c["participant_user_id"],
            )
            sched = _serialize_schedule(sched_row, semester_number=int(c["current_semester"]))
            if not sched["autoProgressionEnabled"] or not sched["isExpired"]:
                continue

            summary["scanned"] += 1
            try:
                res = await request_semester_upgrade(c["participant_user_id"], c["enrollment_id"])
                if res.get("upgraded"):
                    summary["upgraded"] += 1
                elif res.get("status") in ("PAYMENT_REQUIRED", "PAYMENT_PENDING"):
                    summary["skippedPaymentRequired"] += 1
                else:
                    summary["skippedNotEligible"] += 1
            except BusinessRuleViolation:
                summary["skippedNotEligible"] += 1
            except Exception:
                summary["errors"] += 1

    return summary
