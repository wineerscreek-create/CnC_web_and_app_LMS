"""Careers & Recruitment Workflow Router (Public + Super Admin Exclusive)."""
from __future__ import annotations

import json
import math
import os
import re
import uuid
from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.authz.context import ScopeContext
from app.authz.guards import require_role
from app.authz.roles import Role
from app.core.errors import Conflict, NotFound, RoleForbidden, ServiceUnavailable, ValidationError
from app.core.logging import get_logger
from app.core.security import decode_token
from app.db.postgres import get_pg_connection
from app.authz.audit import write_audit
from app.services.storage import get_storage, put_object

log = get_logger("app.careers")


def _optional_user_uuid(request: Request) -> uuid.UUID | None:
    auth = request.headers.get("Authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    try:
        payload = decode_token(auth.split(" ", 1)[1].strip())
        sub = payload.get("sub")
        return uuid.UUID(str(sub)) if sub else None
    except Exception:
        return None

router = APIRouter()
SuperAdminOnly = Depends(require_role(Role.SUPER_ADMIN))

MAX_RESUME_BYTES = 10 * 1024 * 1024
ALLOWED_RESUME_EXTS = (".pdf", ".doc", ".docx")
VALID_JOB_STATUSES = {"DRAFT", "OPEN", "PAUSED", "CLOSED", "ARCHIVED"}
VALID_STAGES = {"APPLIED", "SCREENING", "INTERVIEWING", "SELECTED", "OFFERED", "HIRED", "REJECTED", "WITHDRAWN"}
VALID_OFFER_STATUSES = {"PENDING", "SENT", "ACCEPTED", "DECLINED"}
VALID_ONBOARDING_STATUSES = {"NOT_STARTED", "IN_PROGRESS", "COMPLETED"}


class JobCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    department: str = Field(..., min_length=2, max_length=120)
    location: str = Field(..., min_length=2, max_length=160)
    employmentType: str = Field(..., min_length=2, max_length=60)
    experienceLevel: str = Field(..., min_length=2, max_length=80)
    salaryRange: Optional[str] = Field(None, max_length=100)
    description: str = Field(..., min_length=10)
    eligibilityCriteria: Optional[str] = None
    requiredSkills: list[str] = Field(default_factory=list)
    openingsCount: int = Field(1, ge=1, le=500)
    applicationDeadline: Optional[str] = None
    status: str = Field("DRAFT")


class JobUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=2, max_length=200)
    department: Optional[str] = None
    location: Optional[str] = None
    employmentType: Optional[str] = None
    experienceLevel: Optional[str] = None
    salaryRange: Optional[str] = None
    description: Optional[str] = None
    eligibilityCriteria: Optional[str] = None
    requiredSkills: Optional[list[str]] = None
    openingsCount: Optional[int] = Field(None, ge=1, le=500)
    applicationDeadline: Optional[str] = None
    status: Optional[str] = None


class ApplicationUpdate(BaseModel):
    currentStage: Optional[str] = None
    offerStatus: Optional[str] = None
    onboardingStatus: Optional[str] = None
    reviewerNotes: Optional[str] = Field(None, max_length=4000)


class InterviewCreate(BaseModel):
    roundNumber: int = Field(1, ge=1, le=20)
    roundName: str = Field(..., min_length=2, max_length=140)
    interviewerName: str = Field(..., min_length=2, max_length=160)
    interviewerEmail: Optional[str] = None
    scheduledAt: Optional[str] = None
    meetingLink: Optional[str] = None
    mode: str = Field("ONLINE")


class InterviewUpdate(BaseModel):
    status: Optional[str] = None
    score: Optional[float] = Field(None, ge=0, le=100)
    feedback: Optional[str] = Field(None, max_length=4000)
    recommendation: Optional[str] = None


def _slugify(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or "opening"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _ser_job(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["id"] = str(d["id"])
    if d.get("created_by"):
        d["created_by"] = str(d["created_by"])
    if isinstance(d.get("required_skills"), str):
        d["required_skills"] = json.loads(d["required_skills"])
    if d.get("application_deadline"):
        d["application_deadline"] = d["application_deadline"].isoformat()
    d["created_at"] = d["created_at"].isoformat()
    d["updated_at"] = d["updated_at"].isoformat()
    return d


# --------------------------------------------------------------------------- Public Careers
@router.get("/jobs")
async def list_public_jobs(department: Optional[str] = Query(None)) -> dict[str, Any]:
    """List published OPEN job postings for the About Us -> Career page."""
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, slug, title, department, location, employment_type, experience_level,
                   salary_range, description, eligibility_criteria, required_skills,
                   openings_count, application_deadline, status, created_at, updated_at
            FROM job_postings
            WHERE status = 'OPEN'
              AND ($1::text IS NULL OR LOWER(department) = LOWER($1::text))
              AND (application_deadline IS NULL OR application_deadline >= CURRENT_DATE)
            ORDER BY created_at DESC
            """,
            department,
        )
        return {"success": True, "data": [_ser_job(r) for r in rows]}


@router.get("/jobs/{slug_or_id}")
async def get_public_job(slug_or_id: str) -> dict[str, Any]:
    """Retrieve a single OPEN job posting by slug or UUID."""
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, slug, title, department, location, employment_type, experience_level,
                   salary_range, description, eligibility_criteria, required_skills,
                   openings_count, application_deadline, status, created_at, updated_at
            FROM job_postings
            WHERE (slug = $1 OR id::text = $1) AND status = 'OPEN'
            """,
            slug_or_id,
        )
        if not row:
            raise NotFound("Job opening not found.")
        return {"success": True, "data": _ser_job(row)}


def _sanitize_resume_filename(raw_name: str | None) -> str:
    base = os.path.basename((raw_name or "resume.pdf").replace("\\", "/")).strip()
    if not base:
        return "resume.pdf"
    stem, ext = os.path.splitext(base)
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:80] or "resume"
    return f"{safe_stem}{ext.lower()}"


@router.post("/jobs/{job_id}/apply")
async def apply_to_job(
    job_id: str,
    request: Request,
    candidateName: str = Form(..., min_length=2, max_length=160),
    candidateEmail: str = Form(..., min_length=4, max_length=255),
    phone: Optional[str] = Form(None),
    portfolioUrl: Optional[str] = Form(None),
    coverLetter: Optional[str] = Form(None),
    experienceYears: float = Form(0.0),
    resume: UploadFile = File(...),
) -> dict[str, Any]:
    """Submit a job application with validated resume upload (stored privately)."""
    try:
        j_uuid = uuid.UUID(job_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid job ID.")

    email_norm = candidateEmail.strip().lower()
    if "@" not in email_norm or "." not in email_norm.split("@", 1)[-1]:
        raise ValidationError("Please provide a valid email address.")
    if not math.isfinite(experienceYears) or experienceYears < 0 or experienceYears > 80:
        raise ValidationError("Experience years must be between 0 and 80.")

    fname = _sanitize_resume_filename(resume.filename)
    if not fname.endswith(ALLOWED_RESUME_EXTS):
        raise ValidationError("Resume must be a PDF, DOC, or DOCX file.")
    raw = await resume.read(MAX_RESUME_BYTES + 1)
    if not raw:
        raise ValidationError("Uploaded resume file is empty.")
    if len(raw) > MAX_RESUME_BYTES:
        raise ValidationError("Resume exceeds 10 MB limit.")
    if fname.endswith(".pdf") and not raw.startswith(b"%PDF"):
        raise ValidationError("Uploaded PDF file is invalid.")

    user_uuid = _optional_user_uuid(request)
    tracking = f"APP-{uuid.uuid4().hex[:8].upper()}"
    app_id = uuid.uuid4()
    storage_key = f"careers/resumes/{j_uuid}/{app_id}/{fname}"

    # Verify job availability, duplicate application, and optional user_id BEFORE uploading to object storage
    async with get_pg_connection() as conn:
        job = await conn.fetchrow("SELECT id, title, status, application_deadline FROM job_postings WHERE id = $1", j_uuid)
        if not job or job["status"] != "OPEN":
            raise NotFound("This job opening is not currently accepting applications.")
        if job["application_deadline"] and job["application_deadline"] < date.today():
            raise ValidationError("The application deadline for this opening has passed.")

        dup = await conn.fetchval(
            """
            SELECT 1 FROM job_applications
            WHERE job_id = $1 AND LOWER(candidate_email) = LOWER($2)
            LIMIT 1
            """,
            j_uuid,
            email_norm,
        )
        if dup:
            raise Conflict("You have already applied for this position with this email address.")

        if user_uuid is not None:
            user_exists = await conn.fetchval("SELECT 1 FROM users WHERE id = $1", user_uuid)
            if not user_exists:
                user_uuid = None

    try:
        await put_object(storage_key, raw, content_type=resume.content_type or "application/pdf")
    except (ValidationError, ServiceUnavailable):
        raise
    except Exception as exc:
        log.error("career_resume_upload_failed", extra={"job_id": str(j_uuid), "error_type": type(exc).__name__, "error": str(exc)})
        raise ServiceUnavailable("Resume upload service is temporarily unavailable. Please try again shortly.") from exc

    try:
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO job_applications (
                    id, job_id, user_id, tracking_code, candidate_name, candidate_email,
                    phone, portfolio_url, resume_storage_key, resume_filename, cover_letter,
                    experience_years, current_stage
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, 'APPLIED')
                RETURNING id, tracking_code, current_stage, created_at
                """,
                app_id,
                j_uuid,
                user_uuid,
                tracking,
                candidateName.strip(),
                email_norm,
                phone.strip() if phone else None,
                portfolioUrl.strip() if portfolioUrl else None,
                storage_key,
                fname,
                coverLetter.strip() if coverLetter else None,
                float(experienceYears),
            )
    except Exception:
        try:
            await get_storage().delete(storage_key)
        except Exception:
            pass
        raise

    return {
        "success": True,
        "data": {
            "id": str(row["id"]),
            "trackingCode": row["tracking_code"],
            "jobTitle": job["title"],
            "currentStage": row["current_stage"],
            "createdAt": row["created_at"].isoformat(),
        },
    }


@router.get("/applications/track")
async def track_application(
    trackingCode: str = Query(..., min_length=4),
    email: str = Query(..., min_length=4),
) -> dict[str, Any]:
    """Candidate-only tracking using trackingCode + candidateEmail (never leaks resume or other candidates)."""
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT ja.id, ja.tracking_code, ja.candidate_name, ja.candidate_email, ja.current_stage,
                   ja.offer_status, ja.onboarding_status, ja.created_at, ja.updated_at,
                   jp.title AS job_title, jp.department, jp.location
            FROM job_applications ja
            JOIN job_postings jp ON jp.id = ja.job_id
            WHERE UPPER(ja.tracking_code) = UPPER($1) AND LOWER(ja.candidate_email) = LOWER($2)
            """,
            trackingCode.strip(),
            email.strip(),
        )
        if not row:
            raise NotFound("Application not found for the provided tracking code and email.")
        rounds = await conn.fetch(
            "SELECT round_number, round_name, scheduled_at, mode, status FROM interview_rounds WHERE application_id = $1 ORDER BY round_number",
            row["id"],
        )
        d = dict(row)
        d["id"] = str(d["id"])
        d["created_at"] = d["created_at"].isoformat()
        d["updated_at"] = d["updated_at"].isoformat()
        d["interviews"] = [
            {**dict(ir), "scheduled_at": ir["scheduled_at"].isoformat() if ir["scheduled_at"] else None}
            for ir in rounds
        ]
        return {"success": True, "data": d}


@router.get("/applications/my")
async def my_applications(ctx: ScopeContext = Depends(require_role(Role.STUDENT, Role.TRAINER, Role.HOD, Role.ADMIN, Role.SUPER_ADMIN))) -> dict[str, Any]:
    """Authenticated user's own job applications only."""
    u_uuid = uuid.UUID(str(ctx.user_id))
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT ja.id, ja.tracking_code, ja.current_stage, ja.offer_status, ja.onboarding_status,
                   ja.created_at, jp.title AS job_title, jp.department, jp.location
            FROM job_applications ja
            JOIN job_postings jp ON jp.id = ja.job_id
            WHERE ja.user_id = $1
            ORDER BY ja.created_at DESC
            """,
            u_uuid,
        )
        return {"success": True, "data": [{**dict(r), "id": str(r["id"]), "created_at": r["created_at"].isoformat()} for r in rows]}


# --------------------------------------------------------------------------- Super Admin Exclusive Management
@router.get("/admin/jobs")
async def sa_list_jobs(ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    if ctx.role != Role.SUPER_ADMIN.value:
        raise RoleForbidden("Only Super Admin can manage recruitment.")
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT jp.*,
                   (SELECT COUNT(*) FROM job_applications ja WHERE ja.job_id = jp.id) AS application_count
            FROM job_postings jp
            ORDER BY jp.created_at DESC
            """
        )
        return {"success": True, "data": [_ser_job(r) for r in rows]}


@router.post("/admin/jobs")
async def sa_create_job(payload: JobCreate, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    st = payload.status.strip().upper()
    if st not in VALID_JOB_STATUSES:
        raise ValidationError(f"Invalid job status. Allowed: {', '.join(sorted(VALID_JOB_STATUSES))}")
    deadline = date.fromisoformat(payload.applicationDeadline) if payload.applicationDeadline else None
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO job_postings (
                slug, title, department, location, employment_type, experience_level,
                salary_range, description, eligibility_criteria, required_skills,
                openings_count, application_deadline, status, created_by
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10::jsonb, $11, $12, $13, $14)
            RETURNING *
            """,
            _slugify(payload.title),
            payload.title.strip(),
            payload.department.strip(),
            payload.location.strip(),
            payload.employmentType.strip(),
            payload.experienceLevel.strip(),
            payload.salaryRange,
            payload.description.strip(),
            payload.eligibilityCriteria,
            json.dumps(payload.requiredSkills),
            payload.openingsCount,
            deadline,
            st,
            uuid.UUID(str(ctx.user_id)),
        )
    await write_audit(ctx, action="create_job_posting", entity_type="job_postings", entity_id=str(row["id"]), detail=payload.title)
    return {"success": True, "data": _ser_job(row)}


@router.patch("/admin/jobs/{job_id}")
async def sa_update_job(job_id: str, payload: JobUpdate, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    try:
        j_uuid = uuid.UUID(job_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid job ID.")
    st = payload.status.strip().upper() if payload.status else None
    if st and st not in VALID_JOB_STATUSES:
        raise ValidationError("Invalid job status.")
    deadline = date.fromisoformat(payload.applicationDeadline) if payload.applicationDeadline else None
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            UPDATE job_postings
            SET title = COALESCE($2, title),
                department = COALESCE($3, department),
                location = COALESCE($4, location),
                employment_type = COALESCE($5, employment_type),
                experience_level = COALESCE($6, experience_level),
                salary_range = COALESCE($7, salary_range),
                description = COALESCE($8, description),
                eligibility_criteria = COALESCE($9, eligibility_criteria),
                required_skills = COALESCE($10::jsonb, required_skills),
                openings_count = COALESCE($11, openings_count),
                application_deadline = COALESCE($12, application_deadline),
                status = COALESCE($13, status),
                updated_at = NOW()
            WHERE id = $1
            RETURNING *
            """,
            j_uuid,
            payload.title,
            payload.department,
            payload.location,
            payload.employmentType,
            payload.experienceLevel,
            payload.salaryRange,
            payload.description,
            payload.eligibilityCriteria,
            json.dumps(payload.requiredSkills) if payload.requiredSkills is not None else None,
            payload.openingsCount,
            deadline,
            st,
        )
        if not row:
            raise NotFound("Job posting not found.")
    await write_audit(ctx, action="update_job_posting", entity_type="job_postings", entity_id=job_id, detail=f"status={st}")
    return {"success": True, "data": _ser_job(row)}


@router.get("/admin/applications")
async def sa_list_applications(
    jobId: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    ctx: ScopeContext = SuperAdminOnly,
) -> dict[str, Any]:
    j_uuid = uuid.UUID(jobId) if jobId else None
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            """
            SELECT ja.*, jp.title AS job_title, jp.department
            FROM job_applications ja
            JOIN job_postings jp ON jp.id = ja.job_id
            WHERE ($1::uuid IS NULL OR ja.job_id = $1::uuid)
              AND ($2::text IS NULL OR ja.current_stage = UPPER($2::text))
            ORDER BY ja.created_at DESC
            """,
            j_uuid,
            stage,
        )
        items = []
        for r in rows:
            d = dict(r)
            d["id"] = str(d["id"])
            d["job_id"] = str(d["job_id"])
            if d.get("user_id"):
                d["user_id"] = str(d["user_id"])
            d["experience_years"] = float(d["experience_years"] or 0)
            d["created_at"] = d["created_at"].isoformat()
            d["updated_at"] = d["updated_at"].isoformat()
            items.append(d)
        return {"success": True, "data": items}


@router.get("/admin/applications/{app_id}/resume")
async def sa_download_resume(app_id: str, ctx: ScopeContext = SuperAdminOnly) -> Response:
    try:
        a_uuid = uuid.UUID(app_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid application ID.")
    async with get_pg_connection() as conn:
        row = await conn.fetchrow("SELECT resume_storage_key, resume_filename FROM job_applications WHERE id = $1", a_uuid)
        if not row or not row["resume_storage_key"]:
            raise NotFound("Resume not found.")
    try:
        data = await get_storage().get(row["resume_storage_key"])
    except Exception as exc:
        log.error("career_resume_download_failed", extra={"app_id": app_id, "error_type": type(exc).__name__, "error": str(exc)})
        raise ServiceUnavailable("Resume storage is temporarily unavailable.") from exc
    fn = _sanitize_resume_filename(row["resume_filename"] or "resume.pdf")
    return Response(content=data, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{fn}"'})


@router.patch("/admin/applications/{app_id}")
async def sa_update_application(app_id: str, payload: ApplicationUpdate, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    try:
        a_uuid = uuid.UUID(app_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid application ID.")
    stage = payload.currentStage.strip().upper() if payload.currentStage else None
    if stage and stage not in VALID_STAGES:
        raise ValidationError("Invalid application stage.")
    offer = payload.offerStatus.strip().upper() if payload.offerStatus else None
    if offer and offer not in VALID_OFFER_STATUSES:
        raise ValidationError("Invalid offer status.")
    onb = payload.onboardingStatus.strip().upper() if payload.onboardingStatus else None
    if onb and onb not in VALID_ONBOARDING_STATUSES:
        raise ValidationError("Invalid onboarding status.")

    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            UPDATE job_applications
            SET current_stage = COALESCE($2, current_stage),
                offer_status = COALESCE($3, offer_status),
                onboarding_status = COALESCE($4, onboarding_status),
                reviewer_notes = COALESCE($5, reviewer_notes),
                updated_at = NOW()
            WHERE id = $1
            RETURNING id, current_stage, offer_status, onboarding_status, reviewer_notes, updated_at
            """,
            a_uuid,
            stage,
            offer,
            onb,
            payload.reviewerNotes,
        )
        if not row:
            raise NotFound("Application not found.")
    await write_audit(ctx, action="update_job_application", entity_type="job_applications", entity_id=app_id, detail=f"stage={stage}")
    return {"success": True, "data": {**dict(row), "id": str(row["id"]), "updated_at": row["updated_at"].isoformat()}}


@router.get("/admin/applications/{app_id}/interviews")
async def sa_list_interviews(app_id: str, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    try:
        a_uuid = uuid.UUID(app_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid application ID.")
    async with get_pg_connection() as conn:
        rows = await conn.fetch(
            "SELECT * FROM interview_rounds WHERE application_id = $1 ORDER BY round_number ASC, created_at ASC",
            a_uuid,
        )
        items = []
        for r in rows:
            d = dict(r)
            d["id"] = str(d["id"])
            d["application_id"] = str(d["application_id"])
            if d.get("created_by"):
                d["created_by"] = str(d["created_by"])
            if d.get("score") is not None:
                d["score"] = float(d["score"])
            if d.get("scheduled_at"):
                d["scheduled_at"] = d["scheduled_at"].isoformat()
            d["created_at"] = d["created_at"].isoformat()
            d["updated_at"] = d["updated_at"].isoformat()
            items.append(d)
        return {"success": True, "data": items}


@router.post("/admin/applications/{app_id}/interviews")
async def sa_schedule_interview(app_id: str, payload: InterviewCreate, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    try:
        a_uuid = uuid.UUID(app_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid application ID.")
    sched = datetime.fromisoformat(payload.scheduledAt) if payload.scheduledAt else None
    async with get_pg_connection() as conn:
        exists = await conn.fetchval("SELECT 1 FROM job_applications WHERE id = $1", a_uuid)
        if not exists:
            raise NotFound("Application not found.")
        row = await conn.fetchrow(
            """
            INSERT INTO interview_rounds (
                application_id, round_number, round_name, interviewer_name,
                interviewer_email, scheduled_at, meeting_link, mode, status, created_by
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'SCHEDULED', $9)
            RETURNING *
            """,
            a_uuid,
            payload.roundNumber,
            payload.roundName.strip(),
            payload.interviewerName.strip(),
            payload.interviewerEmail,
            sched,
            payload.meetingLink,
            payload.mode.upper(),
            uuid.UUID(str(ctx.user_id)),
        )
        await conn.execute("UPDATE job_applications SET current_stage = 'INTERVIEWING', updated_at = NOW() WHERE id = $1 AND current_stage IN ('APPLIED', 'SCREENING')", a_uuid)
    await write_audit(ctx, action="schedule_interview", entity_type="interview_rounds", entity_id=str(row["id"]), detail=payload.roundName)
    return {"success": True, "data": {**dict(row), "id": str(row["id"]), "application_id": str(row["application_id"]), "created_at": row["created_at"].isoformat()}}


@router.patch("/admin/interviews/{round_id}")
async def sa_update_interview(round_id: str, payload: InterviewUpdate, ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    try:
        r_uuid = uuid.UUID(round_id)
    except (ValueError, TypeError):
        raise NotFound("Invalid interview round ID.")
    async with get_pg_connection() as conn:
        row = await conn.fetchrow(
            """
            UPDATE interview_rounds
            SET status = COALESCE($2, status),
                score = COALESCE($3, score),
                feedback = COALESCE($4, feedback),
                recommendation = COALESCE($5, recommendation),
                updated_at = NOW()
            WHERE id = $1
            RETURNING *
            """,
            r_uuid,
            payload.status.upper() if payload.status else None,
            payload.score,
            payload.feedback,
            payload.recommendation.upper() if payload.recommendation else None,
        )
        if not row:
            raise NotFound("Interview round not found.")
    return {"success": True, "data": {**dict(row), "id": str(row["id"]), "application_id": str(row["application_id"]), "updated_at": row["updated_at"].isoformat()}}


@router.get("/admin/analytics")
async def sa_career_analytics(ctx: ScopeContext = SuperAdminOnly) -> dict[str, Any]:
    async with get_pg_connection() as conn:
        by_stage = await conn.fetch("SELECT current_stage, COUNT(*) AS cnt FROM job_applications GROUP BY current_stage")
        open_jobs = await conn.fetchval("SELECT COUNT(*) FROM job_postings WHERE status = 'OPEN'") or 0
        total_apps = await conn.fetchval("SELECT COUNT(*) FROM job_applications") or 0
        return {
            "success": True,
            "data": {
                "openJobs": int(open_jobs),
                "totalApplications": int(total_apps),
                "byStage": {r["current_stage"]: int(r["cnt"]) for r in by_stage},
            },
        }
