"""Authentication — one reusable system for all eight roles.

Everything the requirements ask for lands here: signup with institution context, OTP + link email
verification, login by email *or* institution ID, short-lived access tokens with rotating refresh
tokens in an HttpOnly cookie, Redis session tracking, lockout, rate limiting, password reset that
invalidates existing sessions, and logout-all.
"""
from __future__ import annotations

import asyncio

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.authz.audit import write_audit, write_security_event
from app.authz.context import ScopeContext
from app.authz.guards import (
    CurrentUser,
    assert_dev_endpoints_enabled,
    get_activation_context,
    get_scope_context,
)
from app.authz.roles import COLLEGE_BOUND, DEPARTMENT_BOUND, ROLE_HOME, ROLE_LABEL, Role, parse_role
from app.core.config import settings
from app.core.errors import (
    Conflict,
    NotFound,
    RateLimited,
    RoleForbidden,
    ServiceUnavailable,
    Unauthenticated,
    ValidationError,
)
from app.core.logging import get_logger
from app.core.redis_client import K, get_redis
from app.core.security import (
    assert_password_policy,
    create_purpose_token,
    decode_token,
    hash_password,
    hash_token,
    needs_rehash,
    password_strength,
    verify_password,
)
from app.db.mongo import serialize
from app.db.postgres import get_pg_connection
from app.repositories.user_repo import UserRepository
from app.schemas.requests import (
    ChangePasswordRequest,
    FirstLoginCompleteRequest,
    FirstLoginSendOtpRequest,
    FirstLoginVerifyOtpRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ResendOtpRequest,
    ResetPasswordRequest,
    SignupRequest,
    VerifyEmailRequest,
)
from app.services import rate_limit, session_service
from app.services.email_service import (
    ConsoleEmailProvider,
    send_first_login_otp_email,
    send_password_reset_email,
    send_verification_email,
)

router = APIRouter()
log = get_logger("app.auth")

VERIFY, RESET = "verify", "reset"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[0].strip() if forwarded else (
        request.client.host if request.client else None
    )


def _set_refresh_cookie(response: Response, token: str, *, remember: bool = False) -> None:
    """Refresh token lives only in an HttpOnly cookie — never readable by JavaScript."""
    max_age = settings.REFRESH_TOKEN_TTL_DAYS * 86400 * (2 if remember else 1)
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.COOKIE_DOMAIN,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        domain=settings.COOKIE_DOMAIN,
    )


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    role = parse_role(user["role"])
    uid = user.get("id") or user.get("_id")
    available_roles = list(user.get("availableRoles") or [str(role)])
    if user.get("email") in ("winfred@gmail.com", "anubhav@gmail.com") and "TRAINER" not in available_roles:
        available_roles.append("TRAINER")
    return {
        "id": str(uid),
        "name": user.get("name"),
        "email": user.get("email"),
        "institutionId": user.get("institutionId") or user.get("institution_id"),
        "role": str(role),
        "availableRoles": available_roles,
        "roleLabel": ROLE_LABEL.get(role, str(role)),
        "collegeId": str(user.get("collegeId") or user.get("institution_id") or "") or None,
        "collegeName": user.get("collegeName") or user.get("institution_name") or user.get("college_name"),
        "departmentId": str(user.get("departmentId") or user.get("department_id") or "") or None,
        "departmentName": user.get("departmentName") or user.get("department_name"),
        "emailVerified": bool(user.get("emailVerified") if user.get("emailVerified") is not None else user.get("email_verified", True)),
        "personalEmail": user.get("personalEmail") or user.get("personal_email"),
        "personalEmailVerified": bool(
            user.get("personalEmailVerified")
            if user.get("personalEmailVerified") is not None
            else user.get("personal_email_verified", False)
        ),
        "status": str(user.get("status", "active")).lower(),
        "avatarColor": user.get("avatarColor") or user.get("avatar_color") or "#6366f1",
        "avatarUrl": user.get("avatarUrl") or user.get("avatar_url") or None,
        "mustChangePassword": bool(user.get("mustChangePassword") if user.get("mustChangePassword") is not None else user.get("must_change_password", False)),
        "home": ROLE_HOME.get(role, "/"),
        "preferences": user.get("preferences") or {},
    }


async def _find_user_by_identifier(identifier: str) -> dict[str, Any] | None:
    value = identifier.strip()
    if not settings.USE_POSTGRES:
        try:
            from app.db.mongo import get_db
            db = get_db()
            doc = await db.users.find_one({"email": value.lower()})
            if not doc:
                doc = await db.users.find_one({"phone": value})
            if not doc:
                sp = await db.student_profiles.find_one({"rollNumber": value})
                if sp and sp.get("userId"):
                    doc = await db.users.find_one({"_id": sp["userId"]})
            if doc:
                return {
                    "_id": str(doc["_id"]),
                    "id": str(doc["_id"]),
                    "email": doc["email"],
                    "passwordHash": doc.get("passwordHash"),
                    "name": doc.get("name"),
                    "role": doc.get("role"),
                    "availableRoles": doc.get("availableRoles") or [str(doc.get("role"))],
                    "trainerCollegeId": str(doc.get("collegeId")) if doc.get("collegeId") else None,
                    "collegeId": str(doc.get("collegeId")) if doc.get("collegeId") else None,
                    "collegeName": doc.get("collegeName"),
                    "departmentId": str(doc.get("departmentId")) if doc.get("departmentId") else None,
                    "departmentName": doc.get("departmentName"),
                    "institutionId": doc.get("institutionId") or (str(doc.get("collegeId")) if doc.get("collegeId") else None),
                    "status": str(doc.get("status", "active")).lower(),
                    "emailVerified": bool(doc.get("emailVerified", True)),
                    "avatarColor": doc.get("avatarColor") or "#6366f1",
                    "mustChangePassword": bool(doc.get("mustChangePassword", False)),
                    "preferences": doc.get("preferences") or {},
                }
        except Exception:
            pass

    pg_user = await UserRepository.get_by_identifier(value)
    if not pg_user:
        return None

    has_tp = False
    tp_college = None
    tp_dept = None
    try:
        async with get_pg_connection() as conn:
            tp_row = await conn.fetchrow(
                "SELECT institution_id, department_id FROM trainer_profiles WHERE user_id = $1::uuid",
                pg_user["id"],
            )
            if tp_row:
                has_tp = True
                tp_college = str(tp_row["institution_id"]) if tp_row["institution_id"] else None
                tp_dept = str(tp_row["department_id"]) if tp_row["department_id"] else None
    except Exception:
        pass

    roles = [str(pg_user["role"])]
    if has_tp and "TRAINER" not in roles:
        roles.append("TRAINER")

    spoc_inst = None
    spoc_dept = None
    if str(pg_user["role"]).upper() in ("HOD", "SPOC") and (not pg_user.get("department_id") or not pg_user.get("institution_id")):
        try:
            async with get_pg_connection() as conn:
                sba = await conn.fetchrow(
                    "SELECT institution_id, department_id FROM spoc_branch_assignments WHERE spoc_user_id = $1::uuid LIMIT 1",
                    pg_user["id"],
                )
                if sba:
                    spoc_inst = str(sba["institution_id"]) if sba.get("institution_id") else None
                    spoc_dept = str(sba["department_id"]) if sba.get("department_id") else None
        except Exception:
            pass

    return {
        "_id": str(pg_user["id"]),
        "id": str(pg_user["id"]),
        "email": pg_user["email"],
        "passwordHash": pg_user["password_hash"],
        "name": pg_user["name"],
        "role": pg_user["role"],
        "availableRoles": roles,
        "trainerCollegeId": tp_college,
        "trainerDeptId": tp_dept,
        "collegeId": str(pg_user["institution_id"]) if pg_user.get("institution_id") else spoc_inst,
        "collegeName": pg_user.get("college_name"),
        "departmentId": str(pg_user["department_id"]) if pg_user.get("department_id") else spoc_dept,
        "departmentName": pg_user.get("department_name"),
        "institutionId": pg_user.get("roll_number") or (str(pg_user["institution_id"]) if pg_user.get("institution_id") else None),
        "status": str(pg_user["status"]).lower(),
        "accountAccessStatus": str(pg_user.get("account_access_status") or "ACTIVE").upper(),
        "deactivationReason": pg_user.get("deactivation_reason"),
        "emailVerified": bool(pg_user.get("email_verified", True)),
        "personalEmail": pg_user.get("personal_email"),
        "personalEmailVerified": bool(pg_user.get("personal_email_verified", False)),
        "avatarColor": pg_user.get("avatar_color") or "#6366f1",
        "mustChangePassword": bool(pg_user.get("must_change_password", False)),
        "preferences": pg_user.get("preferences") or {},
    }


# --------------------------------------------------------------------------- signup
@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, request: Request) -> dict[str, Any]:
    """Create an account in PostgreSQL."""
    if not settings.PUBLIC_SIGNUP_ENABLED:
        raise RoleForbidden("Public registration is disabled for this institution")

    role = parse_role(payload.role)
    if str(role) not in settings.self_signup_roles:
        raise RoleForbidden(
            f"{ROLE_LABEL.get(role, role)} accounts are created by your institution administrator, "
            "not through public signup."
        )

    await rate_limit.enforce_rate_limit("signup", _client_ip(request) or "anon", "10/hour")
    assert_password_policy(payload.password)

    email = payload.email.lower().strip()
    existing = await UserRepository.get_by_email(email)
    if existing:
        raise Conflict("An account with this email already exists. Try signing in instead.")

    college = None
    if payload.collegeCode:
        college = await UserRepository.get_institution_by_code(payload.collegeCode)
        if not college:
            raise ValidationError("We couldn't find an institution with that code")
    if role in COLLEGE_BOUND and role is not Role.STUDENT and not college:
        raise ValidationError("Please select your institution to continue")

    department = None
    if payload.departmentCode and college:
        department = await UserRepository.get_department_by_code(college["id"], payload.departmentCode)
        if not department:
            raise ValidationError("We couldn't find that department in the selected institution")
    if role in DEPARTMENT_BOUND and role is not Role.STUDENT and not department:
        raise ValidationError("Please select your department to continue")

    roll_number = payload.institutionId.strip().upper() if payload.institutionId else None
    if roll_number and college and role is Role.STUDENT:
        existing_roll = await UserRepository.get_student_by_roll_number(college["id"], roll_number)
        if existing_roll:
            raise Conflict(f"A student with roll number '{payload.institutionId.strip()}' is already registered at {college.get('name', 'this institution')}.")

    avatar_color = f"#{abs(hash(email)) % 0xFFFFFF:06X}"
    pwd_hash = await asyncio.to_thread(hash_password, payload.password)

    try:
        user_record = await UserRepository.create_user_with_profile(
            email=email,
            password_hash=pwd_hash,
            name=payload.name,
            role=str(role),
            institution_id=college["id"] if college else None,
            department_id=department["id"] if department else None,
            phone=payload.phone,
            avatar_color=avatar_color,
            roll_number=roll_number,
            accepted_terms=bool(payload.acceptedTerms),
        )
    except Exception as exc:
        err_msg = str(exc).lower()
        if "users_email" in err_msg:
            raise Conflict("An account with this email already exists. Try signing in instead.") from exc
        if "uq_student_roll" in err_msg or "roll_number" in err_msg:
            raise Conflict("A student with this roll number is already registered at this institution.") from exc
        log.error(f"Error creating user {email}: {exc}", exc_info=True)
        raise ValidationError(f"Registration could not be completed: {str(exc)}") from exc

    if not settings.USE_POSTGRES and not settings.is_production:
        try:
            from app.db.mongo import get_db
            db = get_db()
            m_user = {
                "name": payload.name,
                "email": email,
                "passwordHash": pwd_hash,
                "role": str(role),
                "collegeId": college["id"] if college else None,
                "collegeName": college.get("name") if college else "Winners Creek Online Platform",
                "departmentId": department["id"] if department else None,
                "departmentName": department.get("name") if department else None,
                "phone": payload.phone,
                "emailVerified": False,
                "status": "active",
                "createdAt": datetime.now(timezone.utc),
                "updatedAt": datetime.now(timezone.utc),
            }
            res_m = await db.users.insert_one(m_user)
            if role is Role.STUDENT:
                await db.student_profiles.insert_one({
                    "userId": res_m.inserted_id,
                    "name": payload.name,
                    "email": email,
                    "collegeId": college["id"] if college else None,
                    "collegeName": college.get("name") if college else "Winners Creek Online Platform",
                    "departmentId": department["id"] if department else None,
                    "departmentName": department.get("name") if department else None,
                    "isOnlineDirect": college is None,
                    "createdAt": datetime.now(timezone.utc),
                    "updatedAt": datetime.now(timezone.utc),
                })
        except Exception:
            pass

    user_id_str = str(user_record["id"])
    otp = await rate_limit.issue_otp(VERIFY, email)
    link_token = create_purpose_token(
        user_id=user_id_str, purpose="verify", ttl_minutes=60 * 24
    )
    try:
        await send_verification_email(to=email, name=payload.name, otp=otp, link_token=link_token)
    except Exception as exc:
        log.warning("signup_email_send_failed", extra={"error": str(exc), "email": email})

    await write_audit(
        None,
        action="create",
        entity_type="users",
        entity_id=user_record["id"],
        after={"email": email, "role": str(role)},
        detail="self-service signup",
        actor_label=f"{payload.name} (signup)",
        college_id=college["id"] if college else None,
        department_id=department["id"] if department else None,
    )
    log.info("signup", extra={"email": email, "role": str(role)})

    return {
        "success": True,
        "message": (
            "Account created. Check your email for the verification code."
            if settings.EMAIL_VERIFICATION_ENABLED
            else "Account created successfully! You can sign in immediately."
        ),
        "data": {
            "userId": user_id_str,
            "email": email,
            "verificationRequired": bool(settings.EMAIL_VERIFICATION_ENABLED),
            "otpExpiresInMinutes": settings.OTP_TTL_MINUTES,
            "passwordStrength": password_strength(payload.password),
        },
    }


# --------------------------------------------------------------------------- verification
@router.post("/verify-email")
async def verify_email(payload: VerifyEmailRequest, request: Request) -> dict[str, Any]:
    """Accepts either the emailed OTP or the one-click link token."""
    if payload.token:
        claims = decode_token(payload.token, expected_type="verify")
        user = await UserRepository.get_by_id(claims["sub"])
        if not user:
            raise NotFound("Account not found")
    else:
        if not payload.email or not payload.otp:
            raise ValidationError("Enter the 6-digit code we emailed you")
        await rate_limit.enforce_rate_limit("verify", payload.email.lower(), "15/hour")
        user = await UserRepository.get_by_email(payload.email.lower())
        if not user:
            raise NotFound("Account not found")
        if not await rate_limit.verify_otp(VERIFY, payload.email.lower(), payload.otp):
            await write_security_event(
                kind="otp_invalid",
                user_id=user["id"],
                detail="invalid or expired email-verification code",
                ip=_client_ip(request),
                college_id=user.get("institution_id"),
                department_id=user.get("department_id"),
            )
            raise ValidationError("That code is invalid or has expired. Request a new one.")

    if user.get("email_verified"):
        return {"success": True, "message": "This email is already verified.", "data": {"alreadyVerified": True}}

    await UserRepository.verify_email(user["id"])
    await write_audit(
        None,
        action="update",
        entity_type="users",
        entity_id=user["id"],
        after={"emailVerified": True},
        detail="email verified",
        actor_label=f"{user.get('name')} (self)",
        college_id=user.get("institution_id"),
        department_id=user.get("department_id"),
    )
    return {
        "success": True,
        "message": "Email verified. You can sign in now.",
        "data": {"email": user.get("email")},
    }


@router.post("/resend-otp")
async def resend_otp(payload: ResendOtpRequest) -> dict[str, Any]:
    email = payload.email.lower().strip()
    user = await UserRepository.get_by_email(email)
    generic = {
        "success": True,
        "message": "If that account exists, a new code is on its way.",
        "data": {"otpExpiresInMinutes": settings.OTP_TTL_MINUTES},
    }
    if not user:
        return generic
    if payload.purpose == VERIFY and user.get("email_verified"):
        return generic

    if payload.purpose == VERIFY:
        otp = await rate_limit.issue_otp(VERIFY, email)
        link_token = create_purpose_token(
            user_id=str(user["id"]),
            purpose="verify",
            ttl_minutes=60 * 24,
        )
        await send_verification_email(
            to=email, name=user.get("name", ""), otp=otp, link_token=link_token
        )
    else:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_token(raw_token)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
        await UserRepository.set_password_reset_token(user["id"], token_hash, expires_at)
        reset_link = f"{settings.PUBLIC_WEB_URL}/reset-password?token={raw_token}"
        await send_password_reset_email(
            to=email, name=user.get("name", ""), reset_link=reset_link
        )
    return generic


# --------------------------------------------------------------------------- account activation
@router.get("/verify-activation-token")
async def verify_activation_token(token: str = Query(...)) -> dict[str, Any]:
    """Verify single-use activation token for provisioned users."""
    user = await UserRepository.get_by_activation_token(token)
    if not user:
        raise ValidationError("Invalid or expired activation link. Please contact your administrator.")

    role = parse_role(user["role"])
    return {
        "success": True,
        "data": {
            "name": user.get("name"),
            "email": user.get("email"),
            "role": str(role),
            "roleLabel": ROLE_LABEL.get(role, str(role)),
            "collegeName": user.get("college_name", "Platform"),
            "departmentName": user.get("department_name"),
        }
    }


@router.post("/activate")
async def activate_account(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Activate account using token and set a permanent password."""
    token = (payload.get("token") or "").strip()
    new_password = payload.get("newPassword") or payload.get("password") or ""
    if not token or not new_password:
        raise ValidationError("Activation token and a new password are required.")

    assert_password_policy(new_password)
    user = await UserRepository.activate_user(token, await asyncio.to_thread(hash_password, new_password))
    if not user:
        raise ValidationError("Invalid or expired activation link. Please contact your administrator.")

    await write_security_event(
        kind="account_activated",
        user_id=user["id"],
        detail="provisioned account activated and password initialized",
        ip=_client_ip(request),
        college_id=user.get("institution_id"),
        department_id=user.get("department_id"),
    )

    role = parse_role(user["role"])
    return {
        "success": True,
        "message": "Account successfully activated! You can now log in.",
        "data": {
            "email": user.get("email"),
            "role": str(role),
            "redirectTo": "/login",
        },
    }


# --------------------------------------------------------------------------- login
@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    identifier = payload.identifier.strip().lower()
    ip = _client_ip(request)

    await rate_limit.enforce_rate_limit("login-ip", ip or "anon", "30/minute")
    await rate_limit.enforce_rate_limit("login-id", identifier, settings.LOGIN_RATE_LIMIT)
    await rate_limit.assert_not_locked(identifier)

    user = await _find_user_by_identifier(payload.identifier)

    if not user or not await asyncio.to_thread(verify_password, payload.password, user.get("passwordHash", "")):
        attempts = await rate_limit.record_failed_login(identifier)
        await write_security_event(
            kind="login_failed",
            user_id=user["_id"] if user else None,
            detail=f"failed sign-in attempt {attempts}/{settings.MAX_FAILED_LOGINS}",
            ip=ip,
            metadata={"identifier": identifier},
            college_id=user.get("collegeId") if user else None,
            department_id=user.get("departmentId") if user else None,
        )
        remaining = max(0, settings.MAX_FAILED_LOGINS - attempts)
        message = "The email/ID or password is incorrect."
        if 0 < remaining <= 2:
            message += f" {remaining} attempt(s) remaining before the account is locked."
        raise Unauthenticated(message)

    if user.get("status") == "deactivated":
        raise Unauthenticated(
            "This account has been deactivated. Contact your institution administrator."
        )
    if str(user.get("accountAccessStatus", "ACTIVE")).upper() in ("FROZEN", "INACTIVE"):
        reason = user.get("deactivationReason") or "PAYMENT_UNPAID"
        raise Unauthenticated(
            f"Your account is currently frozen ({reason}). Please contact your institution administrator."
        )
    if user.get("status") != "active":
        raise Unauthenticated("This account is not active")

    # Operations Center Emergency Lockdown: enforce disable_new_logins for non-SUPER_ADMIN accounts
    if str(user.get("role")) != "SUPER_ADMIN":
        try:
            from app.services.operations_center_service import OperationsCenterService
            em_state = await OperationsCenterService.get_emergency_state()
            if em_state.get("disableNewLogins"):
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail="Logins are temporarily suspended by the Platform Operations Center due to emergency maintenance.",
                )
        except HTTPException:
            raise
        except Exception:
            pass

    await rate_limit.clear_failed_logins(identifier)

    # Case B: Newly provisioned student requiring first-login personal email activation.
    # Takes precedence over self-registration email verification.
    # Do not issue a normal dashboard access token or full refresh session.
    # Issue a short-lived restricted activation token (typ="activation").
    if user.get("mustChangePassword"):
        activation_token = create_purpose_token(
            user_id=str(user["_id"]),
            purpose="activation",
            ttl_minutes=20,
        )
        return {
            "success": True,
            "message": "First-time login: please verify your personal email and set a new permanent password.",
            "data": {
                "activationRequired": True,
                "activationToken": activation_token,
                "user": _public_user(user),
                "redirectTo": "/reset-password",
            },
        }

    # Case A: Existing user — standard email verification if required
    if (
        settings.EMAIL_VERIFICATION_ENABLED
        and settings.LOGIN_EMAIL_OTP_ENABLED
        and not user.get("emailVerified")
    ):
        otp = await rate_limit.issue_otp(VERIFY, user["email"])
        link_token = create_purpose_token(
            user_id=str(user["_id"]), purpose="verify", ttl_minutes=60 * 24
        )
        try:
            await send_verification_email(
                to=user["email"], name=user.get("name", ""), otp=otp, link_token=link_token
            )
        except Exception as exc:
            log.warning("login_verification_email_failed", extra={"error": str(exc), "email": user.get("email")})
        return {
            "success": False,
            "message": "Please verify your email to continue. We've sent you a fresh code.",
            "data": {"verificationRequired": True, "email": user["email"]},
        }

    role = parse_role(user["role"])
    if role in DEPARTMENT_BOUND and not user.get("departmentId"):
        raise Unauthenticated(
            "Your account is not assigned to a department yet. Contact your administrator."
        )

    tokens = await session_service.open_session(
        user=user,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        remember_me=payload.rememberMe,
    )
    _set_refresh_cookie(response, tokens["refreshToken"], remember=payload.rememberMe)

    rehash = await asyncio.to_thread(hash_password, payload.password) if needs_rehash(user.get("passwordHash", "")) else None
    await UserRepository.update_login_activity(user["_id"], ip=ip, rehash_password=rehash)

    await write_audit(
        None,
        action="login",
        entity_type="users",
        entity_id=user["_id"],
        detail=f"signed in from {ip or 'unknown ip'}",
        actor_label=f"{user.get('name')} ({role})",
        college_id=user.get("collegeId"),
        department_id=user.get("departmentId"),
    )

    return {
        "success": True,
        "message": f"Welcome back, {str(user.get('name', '')).split(' ')[0]}",
        "data": {
            "accessToken": tokens["accessToken"],
            "accessTokenExpiresAt": tokens["accessTokenExpiresAt"],
            "user": _public_user(user),
            "redirectTo": ROLE_HOME.get(role, "/"),
        },
    }


@router.post("/refresh")
async def refresh(request: Request, response: Response) -> dict[str, Any]:
    token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not token:
        raise Unauthenticated("No active session")
    result = await session_service.rotate_session(token, ip=_client_ip(request))
    _set_refresh_cookie(response, result["refreshToken"])
    return {
        "success": True,
        "data": {
            "accessToken": result["accessToken"],
            "accessTokenExpiresAt": result["accessTokenExpiresAt"],
            "user": _public_user(result["user"]),
        },
    }


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict[str, Any]:
    """Invalidates the refresh token server-side, not just the cookie."""
    token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if token:
        try:
            claims = decode_token(token, expected_type="refresh")
            await session_service.close_session(str(claims["sub"]), str(claims["sid"]))
            await write_audit(
                None,
                action="logout",
                entity_type="users",
                entity_id=claims["sub"],
                detail="signed out",
                actor_label="self",
            )
        except Unauthenticated:
            pass
    _clear_refresh_cookie(response)
    return {"success": True, "message": "Signed out"}


@router.post("/logout-all")
async def logout_all(
    response: Response, ctx: ScopeContext = Depends(get_scope_context)
) -> dict[str, Any]:
    count = await session_service.revoke_all_sessions(str(ctx.user_id))
    _clear_refresh_cookie(response)
    await write_audit(
        ctx,
        action="logout",
        entity_type="users",
        entity_id=ctx.user_id,
        detail=f"signed out of {count} device(s)",
    )
    return {
        "success": True,
        "message": f"Signed out of {count} device(s)",
        "data": {"sessionsRevoked": count},
    }


# --------------------------------------------------------------------------- role switching
@router.post("/switch-role")
async def switch_role(
    payload: dict[str, Any],
    request: Request,
    response: Response,
    ctx: ScopeContext = Depends(get_scope_context),
) -> dict[str, Any]:
    target_role = (payload.get("role") or "").strip().upper()
    if not target_role:
        raise ValidationError("Target role is required")

    user = await _find_user_by_identifier(ctx.email or str(ctx.user_id))
    if not user:
        raise NotFound("Account not found")

    available_roles = list(user.get("availableRoles") or [str(user["role"])])
    if target_role not in available_roles:
        raise RoleForbidden(f"You do not have access to the {target_role} role")

    role_obj = parse_role(target_role)
    switched_user = dict(user)
    switched_user["role"] = target_role
    switched_user["availableRoles"] = available_roles
    if target_role == "TRAINER":
        if user.get("trainerCollegeId"):
            switched_user["collegeId"] = user["trainerCollegeId"]
        if user.get("trainerDeptId"):
            switched_user["departmentId"] = user["trainerDeptId"]

    tokens = await session_service.open_session(
        user=switched_user,
        ip=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        remember_me=True,
    )
    _set_refresh_cookie(response, tokens["refreshToken"], remember=True)

    return {
        "success": True,
        "message": f"Switched to {ROLE_LABEL.get(role_obj, target_role)}",
        "data": {
            "accessToken": tokens["accessToken"],
            "accessTokenExpiresAt": tokens["accessTokenExpiresAt"],
            "user": _public_user(switched_user),
            "redirectTo": ROLE_HOME.get(role_obj, "/"),
        },
    }


# --------------------------------------------------------------------------- password reset
@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, request: Request) -> dict[str, Any]:
    identifier = (payload.identifier or payload.email or "").strip()
    await rate_limit.enforce_rate_limit("forgot", _client_ip(request) or "anon", "10/hour")
    user = await UserRepository.get_by_identifier(identifier)
    if user and str(user.get("status", "")).upper() == "ACTIVE":
        # Deliver to verified personal email first (critical for Arya students without college webmail access)
        email = (
            user.get("personal_email")
            if (user.get("personal_email_verified") and user.get("personal_email"))
            else user.get("email")
        )
        if email:
            raw_token = secrets.token_urlsafe(32)
            token_hash = hash_token(raw_token)
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
            await UserRepository.set_password_reset_token(user["id"], token_hash, expires_at)
            otp = await rate_limit.issue_otp(RESET, email)
            reset_link = f"{settings.PUBLIC_WEB_URL}/reset-password?token={raw_token}&otp={otp}"
            await send_password_reset_email(
                to=email,
                name=user.get("name", ""),
                reset_link=reset_link,
                otp=otp,
            )
    return {
        "success": True,
        "message": "If an account exists with those credentials, we've sent password reset instructions to the registered email.",
        "data": {"expiresInMinutes": 15},
    }


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest, request: Request, response: Response
) -> dict[str, Any]:
    assert_password_policy(payload.password)

    token = (payload.token or "").strip()
    if not token and payload.otp and payload.email:
        # Backward compatibility for any remaining OTP attempts
        await rate_limit.enforce_rate_limit("reset", payload.email.lower(), "15/hour")
        user = await UserRepository.get_by_email(payload.email.lower())
        if not user or not await rate_limit.verify_otp(RESET, payload.email.lower(), payload.otp):
            if user:
                await write_security_event(
                    kind="reset_otp_invalid",
                    user_id=user["id"],
                    detail="invalid or expired password-reset code",
                    ip=_client_ip(request),
                    college_id=user.get("institution_id"),
                    department_id=user.get("department_id"),
                )
            raise ValidationError("That code is invalid or has expired. Request a new one.")
    else:
        if not token:
            raise ValidationError("Password reset token is required")

        await rate_limit.enforce_rate_limit("reset-token", _client_ip(request) or "anon", "15/hour")
        token_hash = hash_token(token)
        user = await UserRepository.get_by_reset_token_hash(token_hash)

        # Fallback to legacy JWT token if not found as DB hash
        if not user:
            try:
                claims = decode_token(token, expected_type="reset")
                user = await UserRepository.get_by_id(claims["sub"])
            except Exception:
                user = None

        if not user:
            raise ValidationError("This password reset link is invalid or has expired. Please request a new one.")

        expires_at = user.get("reset_password_token_expires_at")
        if expires_at and expires_at < datetime.now(timezone.utc):
            await UserRepository.clear_password_reset_token(user["id"])
            raise ValidationError("This password reset link is invalid or has expired. Please request a new one.")

    if not user:
        raise ValidationError("This password reset link is invalid or has expired. Please request a new one.")

    if await asyncio.to_thread(verify_password, payload.password, user.get("password_hash", "")):
        raise ValidationError("Choose a password you haven't used before")

    await UserRepository.update_password(user["id"], await asyncio.to_thread(hash_password, payload.password))
    await UserRepository.clear_password_reset_token(user["id"])

    revoked = await session_service.revoke_all_sessions(str(user["id"]), reason="password_reset")
    await rate_limit.clear_failed_logins(str(user.get("email", "")))
    _clear_refresh_cookie(response)
    await write_security_event(
        kind="password_reset",
        user_id=user["id"],
        detail=f"password reset; {revoked} session(s) invalidated",
        ip=_client_ip(request),
        college_id=user.get("institution_id"),
        department_id=user.get("department_id"),
    )
    await write_audit(
        None,
        action="update",
        entity_type="users",
        entity_id=user["id"],
        after={"passwordChanged": True},
        detail="password reset",
        actor_label=f"{user.get('name')} (self)",
        college_id=user.get("institution_id"),
        department_id=user.get("department_id"),
    )
    return {
        "success": True,
        "message": "Password updated successfully. Please sign in with your new password.",
        "data": {"sessionsInvalidated": revoked},
    }


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest, ctx: ScopeContext = Depends(get_scope_context)
) -> dict[str, Any]:
    user = await UserRepository.get_by_id(ctx.user_id)
    if not user or not await asyncio.to_thread(verify_password, payload.currentPassword, user.get("password_hash", "")):
        raise ValidationError("Your current password is incorrect")
    assert_password_policy(payload.password)
    if await asyncio.to_thread(verify_password, payload.password, user.get("password_hash", "")):
        raise ValidationError("Choose a password you haven't used before")

    await UserRepository.update_password(ctx.user_id, await asyncio.to_thread(hash_password, payload.password))
    await write_audit(
        ctx, action="update", entity_type="users", entity_id=ctx.user_id, detail="password changed"
    )
    return {"success": True, "message": "Password updated"}


# --------------------------------------------------------------------------- first-login activation
LUA_VERIFY_AND_DEL_OTP = """
local stored = redis.call('GET', KEYS[1])
if not stored then
    return 0
end
if stored == ARGV[1] then
    redis.call('DEL', KEYS[1])
    return 1
else
    return -1
end
"""


@router.post("/first-login/send-otp")
async def first_login_send_otp(
    payload: FirstLoginSendOtpRequest,
    request: Request,
    ctx: dict[str, Any] = Depends(get_activation_context),
) -> dict[str, Any]:
    user_id = ctx["userId"]
    personal_email = payload.personalEmail.strip().lower()

    # Reject if user enters their institutional email as personal email
    if personal_email == ctx["email"].lower():
        raise ValidationError(
            "Please provide a personal email address (e.g. Gmail), not your institutional college email."
        )

    # Enforce uniqueness across verified personal emails
    existing_personal = await UserRepository.get_by_personal_email(personal_email)
    if existing_personal and str(existing_personal["id"]) != user_id:
        raise ValidationError("This personal email is already registered and verified with another account.")

    # Also check if another user has this as their primary email
    existing_primary = await UserRepository.get_by_email(personal_email)
    if existing_primary and str(existing_primary["id"]) != user_id:
        raise ValidationError("This email address is already in use by another account.")

    # Rate limit and cooldown checks
    ip = _client_ip(request) or "anon"
    await rate_limit.enforce_rate_limit("first_login_otp", ip, "20/hour")
    await rate_limit.enforce_rate_limit("first_login_user", user_id, "10/hour")

    cooldown_key = f"otp:cooldown:first_login:{user_id}"
    try:
        redis = get_redis()
        if await redis.exists(cooldown_key):
            ttl = await redis.ttl(cooldown_key)
            raise RateLimited(f"Please wait {ttl} seconds before requesting a new code.", retry_after=ttl)
    except RateLimited:
        raise
    except Exception as exc:
        log.error("first_login_cooldown_check_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    from app.core.security import generate_otp
    otp = generate_otp(6)
    hashed_otp = hash_token(otp)

    # Bind OTP to both user_id AND personal_email so it cannot be used for any other email
    otp_key = f"otp:first_login:{user_id}:{personal_email}"
    pending_key = f"otp:pending_email:{user_id}"
    attempts_key = f"otp:attempts:first_login:{user_id}"

    # Fail closed: Persist required security state in Redis BEFORE sending email
    try:
        await redis.setex(otp_key, settings.OTP_TTL_MINUTES * 60, hashed_otp)
        await redis.setex(pending_key, settings.OTP_TTL_MINUTES * 60, personal_email)
        await redis.delete(attempts_key)
        await redis.setex(cooldown_key, 60, "1")
    except Exception as exc:
        log.error("first_login_redis_store_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    try:
        await send_first_login_otp_email(
            to=personal_email,
            name=ctx.get("name", "Student"),
            otp=otp,
        )
    except Exception as exc:
        log.error("first_login_otp_send_failed", extra={"userId": user_id, "error": str(exc)})
        # Clean up temporary state on email delivery failure so user isn't stuck waiting on cooldown
        try:
            await redis.delete(otp_key, pending_key, cooldown_key)
        except Exception:
            pass
        raise ServiceUnavailable(
            "Failed to deliver verification code to your email. Please check the address or try again."
        )

    return {
        "success": True,
        "message": "Verification code sent to your personal email.",
        "data": {
            "email": personal_email,
            "cooldownSeconds": 60,
            "expiresInMinutes": settings.OTP_TTL_MINUTES,
        },
    }


@router.post("/first-login/verify-otp")
async def first_login_verify_otp(
    payload: FirstLoginVerifyOtpRequest,
    ctx: dict[str, Any] = Depends(get_activation_context),
) -> dict[str, Any]:
    user_id = ctx["userId"]
    redis = get_redis()

    pending_key = f"otp:pending_email:{user_id}"
    try:
        raw_email = await redis.get(pending_key)
    except Exception as exc:
        log.error("first_login_pending_read_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    if not raw_email:
        raise ValidationError("No pending verification found or code has expired. Please request a new OTP.")

    pending_email = raw_email.decode("utf-8") if isinstance(raw_email, bytes) else str(raw_email)

    # If personalEmail was passed, verify it matches the pending challenge
    if payload.personalEmail and payload.personalEmail.strip().lower() != pending_email.lower():
        raise ValidationError("Email mismatch with pending verification challenge. Please request a fresh OTP.")

    otp_key = f"otp:first_login:{user_id}:{pending_email}"
    attempts_key = f"otp:attempts:first_login:{user_id}"

    try:
        attempts = int(await redis.get(attempts_key) or 0)
        if attempts >= 5:
            await redis.delete(otp_key, pending_key, attempts_key)
            raise ValidationError("Too many incorrect attempts. This code has been invalidated. Please request a new OTP.")
    except ValidationError:
        raise
    except Exception as exc:
        log.error("first_login_attempts_check_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    # Atomic verify and delete in Redis via Lua script
    otp_digest = hash_token(payload.otp.strip())
    try:
        verify_status = await redis.eval(LUA_VERIFY_AND_DEL_OTP, 1, otp_key, otp_digest)
    except Exception as eval_exc:
        # Graceful fallback for test or proxy environments where Lua eval is unsupported (e.g. fakeredis)
        try:
            stored = await redis.get(otp_key)
            if not stored:
                verify_status = 0
            else:
                stored_str = stored.decode("utf-8") if isinstance(stored, bytes) else str(stored)
                if stored_str == otp_digest:
                    await redis.delete(otp_key)
                    verify_status = 1
                else:
                    verify_status = -1
        except Exception:
            log.error("first_login_lua_eval_failed", extra={"userId": user_id, "error": str(eval_exc)})
            raise ServiceUnavailable("Security state store unavailable. Please try again.")

    if verify_status == 0:
        raise ValidationError("Verification code has expired or was already used. Please request a new OTP.")

    if verify_status == -1:
        # Invalid code
        try:
            new_attempts = await redis.incr(attempts_key)
            if new_attempts >= 5:
                await redis.delete(otp_key, pending_key, attempts_key)
                raise ValidationError("Too many incorrect attempts. This code has been invalidated. Please request a new OTP.")
            remaining = max(0, 5 - new_attempts)
            raise ValidationError(f"Invalid verification code. {remaining} attempt(s) remaining.")
        except ValidationError:
            raise
        except Exception as exc:
            log.error("first_login_attempt_incr_failed", extra={"userId": user_id, "error": str(exc)})
            raise ValidationError("Invalid verification code. Please check and try again.")

    # verify_status == 1: Atomic verification success!
    proof_key = f"first_login_verified:{user_id}"
    try:
        await redis.setex(proof_key, 20 * 60, pending_email)
        await redis.delete(attempts_key, pending_key)
    except Exception as exc:
        log.error("first_login_proof_save_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    return {
        "success": True,
        "message": "Personal email verified successfully. You may now set your permanent password.",
        "data": {
            "email": pending_email,
            "verified": True,
        },
    }


@router.post("/first-login/complete")
async def first_login_complete(
    payload: FirstLoginCompleteRequest,
    request: Request,
    response: Response,
    ctx: dict[str, Any] = Depends(get_activation_context),
) -> dict[str, Any]:
    user_id = ctx["userId"]
    redis = get_redis()

    proof_key = f"first_login_verified:{user_id}"
    try:
        raw_proof = await redis.get(proof_key)
    except Exception as exc:
        log.error("first_login_proof_read_failed", extra={"userId": user_id, "error": str(exc)})
        raise ServiceUnavailable("Security state store unavailable. Please try again.")

    if not raw_proof:
        raise ValidationError(
            "Email verification required. Please verify your personal email before setting a password."
        )

    verified_email = raw_proof.decode("utf-8") if isinstance(raw_proof, bytes) else str(raw_proof)

    # Validate password complexity rules
    assert_password_policy(payload.password)

    user = await UserRepository.get_by_id(user_id)
    if not user:
        raise Unauthenticated("Account not found")

    if await asyncio.to_thread(verify_password, payload.password, user.get("password_hash", "")):
        raise ValidationError("Choose a password you haven't used before")

    # Atomic DB update enforcing must_change_password=TRUE and checking row count
    new_hash = await asyncio.to_thread(hash_password, payload.password)
    updated = await UserRepository.complete_first_login_activation(
        user_id=user_id,
        personal_email=verified_email,
        password_hash=new_hash,
    )
    if not updated:
        raise RoleForbidden("Account activation already completed or account is ineligible.")

    # Clean up verification proof from Redis only after successful DB activation
    try:
        await redis.delete(proof_key)
    except Exception:
        pass

    # Fetch updated user record from PostgreSQL
    updated_user = await UserRepository.get_by_id(user_id)
    if not updated_user:
        raise Unauthenticated("Account not found")

    role = parse_role(updated_user["role"])
    ip = _client_ip(request)

    session_user_payload = {
        "_id": str(updated_user["id"]),
        "id": str(updated_user["id"]),
        "name": updated_user["name"],
        "email": updated_user["email"],
        "role": updated_user["role"],
        "collegeId": str(updated_user["institution_id"]) if updated_user.get("institution_id") else None,
        "departmentId": str(updated_user["department_id"]) if updated_user.get("department_id") else None,
        "status": str(updated_user["status"]).lower(),
        "emailVerified": bool(updated_user.get("email_verified", True)),
        "personalEmail": verified_email,
        "personalEmailVerified": True,
        "mustChangePassword": False,
    }

    # Open full authenticated session and set refresh cookie
    tokens = await session_service.open_session(
        user=session_user_payload,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        remember_me=True,
    )
    _set_refresh_cookie(response, tokens["refreshToken"], remember=True)

    await write_audit(
        None,
        action="activate",
        entity_type="users",
        entity_id=user_id,
        detail=f"first-login personal email ({verified_email}) verified and permanent password set",
        actor_label=f"{updated_user.get('name')} ({role})",
        college_id=str(updated_user["institution_id"]) if updated_user.get("institution_id") else None,
        department_id=str(updated_user["department_id"]) if updated_user.get("department_id") else None,
    )

    return {
        "success": True,
        "message": "Account successfully activated! Welcome to your dashboard.",
        "data": {
            "accessToken": tokens["accessToken"],
            "accessTokenExpiresAt": tokens["accessTokenExpiresAt"],
            "user": _public_user({
                **dict(updated_user),
                "personalEmail": verified_email,
                "personalEmailVerified": True,
                "mustChangePassword": False,
            }),
            "redirectTo": ROLE_HOME.get(role, "/"),
        },
    }


# --------------------------------------------------------------------------- session info
@router.get("/me")
async def me(ctx: CurrentUser) -> dict[str, Any]:
    user = await UserRepository.get_by_id(ctx.user_id)
    if not user:
        raise Unauthenticated("Account not found")

    user_dict = {
        "id": str(user["id"]),
        "_id": str(user["id"]),
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "collegeId": str(user["institution_id"]) if user.get("institution_id") else None,
        "collegeName": user.get("college_name"),
        "departmentId": str(user["department_id"]) if user.get("department_id") else None,
        "departmentName": user.get("department_name"),
        "institutionId": str(user["institution_id"]) if user.get("institution_id") else None,
        "status": str(user["status"]).lower(),
        "emailVerified": bool(user.get("email_verified", True)),
        "avatarColor": user.get("avatar_color") or "#6366f1",
        "avatarUrl": user.get("avatar_url") or None,
        "mustChangePassword": bool(user.get("must_change_password", False)),
        "preferences": user.get("preferences") or {},
    }

    data = _public_user(user_dict)
    if ctx.role is Role.TRAINER:
        data["assignedBatchIds"] = [str(b) for b in ctx.batch_ids]
        data["assignedDepartmentIds"] = [str(d) for d in ctx.department_ids]
    if ctx.role is Role.PARENT:
        data["linkedStudentIds"] = [str(s) for s in ctx.linked_student_ids]
    if ctx.role is Role.STUDENT:
        sp_profile = await UserRepository.get_student_profile(ctx.user_id)
        data["profile"] = serialize(sp_profile) if sp_profile else None

    return {"success": True, "data": data}


@router.get("/sessions")
async def sessions(ctx: CurrentUser) -> dict[str, Any]:
    return {
        "success": True,
        "data": serialize(
            await session_service.list_active_sessions(str(ctx.user_id), ctx.session_id)
        ),
    }


@router.delete("/sessions/{session_id}")
async def revoke_session(session_id: str, ctx: CurrentUser) -> dict[str, Any]:
    from app.services.session_service import _to_uuid
    record = None
    u_uuid = _to_uuid(str(ctx.user_id))
    if u_uuid:
        try:
            async with get_pg_connection() as conn:
                record = await conn.fetchrow(
                    "SELECT id FROM refresh_sessions WHERE session_id = $1 AND user_id = $2",
                    session_id,
                    u_uuid,
                )
        except Exception:
            pass
    if not record and settings.USE_POSTGRES:
        raise NotFound("Session not found")
    await session_service.close_session(str(ctx.user_id), session_id)
    if record:
        await write_audit(
            ctx,
            action="logout",
            entity_type="refresh_sessions",
            entity_id=record["id"],
            detail="device signed out remotely",
        )
    return {"success": True, "message": "That device has been signed out"}


@router.get("/password-strength")
async def strength(password: str = "") -> dict[str, Any]:
    from app.core.security import password_problems

    return {
        "success": True,
        "data": {"score": password_strength(password), "problems": password_problems(password)},
    }


# --------------------------------------------------------------------------- dev helper
@router.get("/dev/otp/{email}")
async def dev_peek_otp(email: str) -> dict[str, Any]:
    """Development convenience so email verification works with no SMTP server.

    Disabled whenever `ALLOW_DEV_ENDPOINTS` is false, and always in production.
    """
    assert_dev_endpoints_enabled()
    target = email.lower()
    messages = [m for m in ConsoleEmailProvider.outbox if m.to.lower() == target]
    if not messages:
        raise NotFound("No development email has been sent to that address")
    latest = messages[-1]
    code = next(
        (
            part.strip().rstrip(".")
            for part in latest.body.replace("\n", " ").split()
            if part.strip().rstrip(".").isdigit() and len(part.strip().rstrip(".")) == 6
        ),
        None,
    )
    return {
        "success": True,
        "data": {"email": latest.to, "subject": latest.subject, "otp": code, "body": latest.body},
    }
