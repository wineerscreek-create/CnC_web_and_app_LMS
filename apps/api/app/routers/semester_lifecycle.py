"""Semester Lifecycle Management API router.

Student endpoints derive identity strictly from the authenticated JWT session (`ctx.user_id`),
never trusting client-supplied student IDs or target semesters.
Admin endpoints are strictly institution-scoped; Super Admin has global scope.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.authz.context import ScopeContext
from app.authz.guards import require_role
from app.authz.roles import Role
from app.core.errors import ValidationError
from app.services import semester_lifecycle_service as svc

router = APIRouter(tags=["semester-lifecycle"])

StudentCtx = Depends(require_role(Role.STUDENT))
AdminOrSuperCtx = Depends(require_role(Role.ADMIN, Role.SUPER_ADMIN))


@router.get("/student/semester-lifecycle")
async def get_my_semester_lifecycle(
    enrollmentId: str | None = Query(None),
    ctx: ScopeContext = StudentCtx,
) -> dict[str, Any]:
    u_uuid = uuid.UUID(str(ctx.user_id))
    e_uuid = uuid.UUID(str(enrollmentId)) if enrollmentId else None
    data = await svc.get_student_semester_lifecycle(u_uuid, e_uuid)
    return {"success": True, "data": data}


@router.post("/student/semester-lifecycle/upgrade")
async def upgrade_my_semester(
    payload: dict[str, Any] | None = None,
    ctx: ScopeContext = StudentCtx,
) -> dict[str, Any]:
    body = payload or {}
    u_uuid = uuid.UUID(str(ctx.user_id))
    e_uuid = uuid.UUID(str(body["enrollmentId"])) if body.get("enrollmentId") else None
    data = await svc.request_semester_upgrade(u_uuid, e_uuid)
    return {"success": True, "data": data}


@router.get("/semester-lifecycle/schedules")
async def list_semester_schedules(
    courseId: str | None = Query(None),
    ctx: ScopeContext = AdminOrSuperCtx,
) -> dict[str, Any]:
    c_uuid = None
    if courseId:
        try:
            c_uuid = uuid.UUID(str(courseId))
        except ValueError:
            raise ValidationError("Invalid courseId.")
    items = await svc.list_schedules(ctx, c_uuid)
    return {"success": True, "data": items, "items": items}


@router.put("/semester-lifecycle/schedules")
async def upsert_semester_schedule(
    payload: dict[str, Any],
    ctx: ScopeContext = AdminOrSuperCtx,
) -> dict[str, Any]:
    data = await svc.upsert_semester_schedule(payload, ctx)
    return {"success": True, "data": data, "message": "Semester schedule saved."}


@router.post("/semester-lifecycle/reopen")
async def reopen_expired_semester(
    payload: dict[str, Any],
    ctx: ScopeContext = AdminOrSuperCtx,
) -> dict[str, Any]:
    data = await svc.manual_reopen_semester(payload, ctx)
    return {"success": True, "data": data, "message": "Semester access reopened."}


@router.get("/semester-lifecycle/history")
async def get_semester_progression_history(
    limit: int = Query(50, ge=1, le=200),
    ctx: ScopeContext = AdminOrSuperCtx,
) -> dict[str, Any]:
    items = await svc.list_progression_history(ctx, limit=limit)
    return {"success": True, "data": items, "items": items}


@router.post("/semester-lifecycle/run-auto-progression")
async def trigger_auto_progression_sweep(
    limit: int = Query(200, ge=1, le=1000),
    ctx: ScopeContext = Depends(require_role(Role.SUPER_ADMIN)),
) -> dict[str, Any]:
    """Super Admin / Cron trigger for automatic progression of eligible expired semesters."""
    summary = await svc.run_auto_progression_sweep(limit=limit)
    return {"success": True, "data": summary}
