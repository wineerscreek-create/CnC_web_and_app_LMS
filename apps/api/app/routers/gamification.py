"""Gamification, Adaptive Engine, Question Sets, and EEDI API Router.

Strict PostgreSQL `cnc` data layer integration.
Role-based access control: SUPER_ADMIN, TRAINER, PARTICIPANT (STUDENT).
Participant and SPOC terminology compliant.
"""
from __future__ import annotations

import io
from datetime import datetime, timezone, timedelta
from typing import Any
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.authz.audit import write_audit
from app.authz.context import ScopeContext
from app.authz.guards import require_role
from app.authz.roles import Role
from app.core.errors import AppError, Conflict, NotFound, RoleForbidden, ScopeForbidden, ValidationError
from app.repositories.game_repo import GameRepository, VALID_ASSIGNMENT_STATUSES
from app.services.game_csv_service import GameCSVService
from app.services.game_engine import GameEngine
from app.db.postgres import get_pg_connection

router = APIRouter()

StudentCtx = Depends(require_role(Role.STUDENT))
TrainerCtx = Depends(require_role(Role.TRAINER, Role.SUPER_ADMIN))
SuperAdminCtx = Depends(require_role(Role.SUPER_ADMIN))
AdminCtx = Depends(require_role(Role.ADMIN, Role.SUPER_ADMIN))


# -----------------------------------------------------------------------------
# Request & Response Schemas
# -----------------------------------------------------------------------------

class AnswerSubmissionRequest(BaseModel):
    question_id: str
    selected_option: int = Field(..., ge=0, le=3)
    response_time_ms: int = Field(0, ge=0)


class FinishAttemptRequest(BaseModel):
    duration_seconds: int = Field(0, ge=0)


class StartAttemptRequest(BaseModel):
    assignment_id: str | None = None
    assignmentId: str | None = None


class GameEventRequest(BaseModel):
    event_type: str | None = None
    type: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class GameAssignmentRequest(BaseModel):
    game_id: str | None = None
    gameCode: str | None = None
    batch_id: str | None = None
    batchId: str | None = None
    batch_ids: list[str] | None = None
    batchIds: list[str] | None = None
    question_set_id: str | None = None
    questionSetId: str | None = None
    start_date: str | None = None
    startDate: str | None = None
    deadline: str | None = None
    dueDate: str | None = None
    max_attempts: int = Field(3, ge=1, le=20)
    pass_score: float | None = Field(None, ge=0, le=100)
    passScore: float | None = Field(None, ge=0, le=100)
    notes: str | None = None
    eedi_config: dict[str, Any] | None = None
    eediConfig: dict[str, Any] | None = None


class UpdateGameAssignmentRequest(BaseModel):
    startDate: str | None = None
    start_date: str | None = None
    deadline: str | None = None
    dueDate: str | None = None
    maxAttempts: int | None = Field(None, ge=1, le=20)
    max_attempts: int | None = Field(None, ge=1, le=20)
    passScore: float | None = Field(None, ge=0, le=100)
    pass_score: float | None = Field(None, ge=0, le=100)
    notes: str | None = None
    questionSetId: str | None = None
    question_set_id: str | None = None
    status: str | None = None


class GameFeedbackRequest(BaseModel):
    attempt_id: str | None = None
    attemptId: str | None = None
    overall_rating: int | None = Field(None, ge=1, le=5)
    overallRating: int | None = Field(None, ge=1, le=5)
    difficulty: str = Field(..., description="Easy, Moderate, or Difficult")
    question_quality_rating: int | None = Field(None, ge=1, le=5)
    questionQualityRating: int | None = Field(None, ge=1, le=5)
    time_management: str | None = Field(None, description="Sufficient or Insufficient")
    timeManagement: str | None = Field(None, description="Sufficient or Insufficient")
    written_feedback: str | None = Field(None, max_length=2000)
    writtenFeedback: str | None = Field(None, max_length=2000)


class UpdateGameStatusRequest(BaseModel):
    status: str = Field(..., description="DRAFT, UNDER_REVIEW, APPROVED, PUBLISHED, UNPUBLISHED, ARCHIVED")


class CreateGameRequest(BaseModel):
    code: str
    title: str
    description: str
    category: str = "Reading Comprehension"
    supported_parameters: list[str] = ["COM04", "COM06"]
    duration_minutes: int = 10
    xp_reward: int = 150
    config: dict[str, Any] = {}


# =============================================================================
# PARTICIPANT / STUDENT GAME RUNNER ENDPOINTS
# =============================================================================

@router.get("/student/games")
async def participant_list_games(
    category: str | None = Query(None),
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """List ONLY games assigned to the authenticated student's batch enrollment(s).

    Also returns the student's own privacy-safe Batch, College, and Global rankings.
    Never exposes unassigned games, other batches' assignments, or other students' data.
    """
    p_uuid = UUID(str(ctx.user_id))
    now = datetime.now(timezone.utc)
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    ends_at = (now + timedelta(days=(6 - now.weekday()))).replace(hour=23, minute=59, second=59)

    assigned_rows = await GameRepository.list_participant_assigned_games(ctx.user_id, category=category)

    async with get_pg_connection() as conn:
        xp_row = await conn.fetchrow(
            """
            SELECT COALESCE(SUM(xp_earned), 0) AS total_xp,
                   COALESCE(SUM(xp_earned) FILTER (WHERE started_at >= $2 AND started_at <= $3), 0) AS weekly_xp,
                   COUNT(*) AS total_played
            FROM game_attempts
            WHERE participant_user_id = $1
            """,
            p_uuid,
            week_start,
            ends_at,
        )
        total_xp = int(xp_row["total_xp"] or 0) if xp_row else 0
        weekly_earned = int(xp_row["weekly_xp"] or 0) if xp_row else 0
        total_played = int(xp_row["total_played"] or 0) if xp_row else 0

        date_rows = await conn.fetch(
            """
            SELECT DISTINCT DATE(started_at AT TIME ZONE 'UTC') AS d
            FROM game_attempts
            WHERE participant_user_id = $1 AND started_at >= NOW() - INTERVAL '60 days'
            ORDER BY d DESC
            """,
            p_uuid,
        )
        active_dates = {r["d"] for r in date_rows if r["d"] is not None}
        today_utc = now.date()
        cursor_date = today_utc if today_utc in active_dates else (today_utc - timedelta(days=1))
        streak_days = 0
        while cursor_date in active_dates:
            streak_days += 1
            cursor_date -= timedelta(days=1)

    rankings = await GameRepository.get_student_game_rankings(ctx.user_id)

    items = []
    for r in assigned_rows:
        gid = str(r["game_id"])
        asgn_id = str(r["assignment_id"])
        start_dt = r.get("start_date")
        deadline_dt = r.get("deadline")
        eff_status = GameRepository.resolve_effective_assignment_status(
            r.get("assignment_status"), start_dt, deadline_dt, now=now
        )
        attempts_cnt = int(r.get("active_attempts") or 0)
        finished_cnt = int(r.get("finished_attempts") or 0)
        in_progress_cnt = int(r.get("in_progress_cnt") or 0)
        best_score = float(r["best_score"]) if r.get("best_score") is not None else None
        max_att = int(r.get("max_attempts") or 3)
        attempts_remaining = max(0, max_att - finished_cnt)
        prog = min(100, int((attempts_cnt / max_att) * 100)) if attempts_cnt > 0 and max_att > 0 else 0
        params_list = r.get("supported_parameters") or []
        if int(r.get("completed_pos_cnt") or 0) > 0:
            attempt_status = "COMPLETED_POSITIVE"
        elif int(r.get("completed_cnt") or 0) > 0:
            attempt_status = "COMPLETED_ZERO"
        elif in_progress_cnt > 0:
            attempt_status = "IN_PROGRESS"
        else:
            attempt_status = "NOT_ATTEMPTED"

        # Determine playability strictly from assignment lifecycle & attempt limit
        if in_progress_cnt > 0:
            can_play = True
        elif eff_status == "ACTIVE" and attempts_remaining > 0:
            can_play = True
        else:
            can_play = False

        if eff_status == "SCHEDULED":
            status_label = "Upcoming"
        elif eff_status == "ACTIVE":
            status_label = "Active"
        elif eff_status == "ARCHIVED":
            status_label = "Archived"
        else:
            status_label = "Ended"

        items.append({
            "id": gid,
            "assignmentId": asgn_id,
            "code": r["code"],
            "title": r["title"],
            "description": r.get("description") or "",
            "category": r.get("category") or "General",
            "difficulty": "Adaptive",
            "version": r.get("version") or "1.0.0",
            "status": r.get("game_status") or "PUBLISHED",
            "assignmentStatus": eff_status,
            "assignmentStatusLabel": status_label,
            "canPlay": can_play,
            "hasInProgress": in_progress_cnt > 0,
            "attemptsRemaining": attempts_remaining,
            "durationMinutes": r.get("duration_minutes") or 10,
            "xpReward": r.get("xp_reward") or 100,
            "skills": params_list,
            "skillsTrained": params_list,
            "supportedParameters": params_list,
            "bestScore": best_score,
            "attempts": attempts_cnt,
            "attemptStatus": attempt_status,
            "progressPercent": prog,
            "isAssigned": True,
            "assignment": {
                "id": asgn_id,
                "batchId": str(r["batch_id"]) if r.get("batch_id") else None,
                "batchName": r.get("batch_name"),
                "status": eff_status,
                "startDate": start_dt.isoformat() if start_dt else None,
                "deadline": deadline_dt.isoformat() if deadline_dt else None,
                "maxAttempts": max_att,
                "passScore": float(r["pass_score"]) if r.get("pass_score") is not None else None,
                "notes": r.get("notes"),
            },
            "config": r.get("config") or {},
        })

    categories = sorted(list({r.get("category") for r in assigned_rows if r.get("category")}))

    # Badges for participant
    from app.routers.student import _earned_badges
    badges = await _earned_badges(ctx)

    level = max(1, (total_xp // 500) + 1)
    level_floor = (level - 1) * 500
    level_ceiling = level * 500
    weekly_target = 500

    return {
        "success": True,
        "data": {
            "games": items,
            "categories": categories,
            "totalPlayed": total_played,
            "xp": {"total": total_xp, "level": level, "levelFloor": level_floor, "levelCeiling": level_ceiling},
            "streak": {"days": streak_days},
            "weeklyQuest": {
                "earned": weekly_earned,
                "target": weekly_target,
                "percent": round(min(100.0, (weekly_earned / weekly_target) * 100.0), 1),
                "endsAt": ends_at.isoformat(),
            },
            "badges": badges,
            "rankings": rankings,
            # Privacy: never expose other students' leaderboard rows
            "leaderboard": [],
        }
    }


@router.get("/student/games/{game_id}")
async def participant_get_game(
    game_id: str,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Get single game metadata and active question set summary."""
    try:
        g = await GameRepository.get_game_by_id(game_id)
    except Exception:
        g = await GameRepository.get_game_by_code(game_id)

    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    if g["status"] not in ("PUBLISHED", "APPROVED") and ctx.role not in ("SUPER_ADMIN", "ADMIN"):
        raise RoleForbidden("This game is not currently published.")

    qset = await GameRepository.get_active_question_set(g["id"])
    assignment = await GameRepository.get_participant_any_assignment(ctx.user_id, g["id"])
    history = await GameRepository.get_participant_game_history(ctx.user_id, limit=20)
    game_history = [h for h in history if str(h["game_id"]) == str(g["id"])]

    if not assignment and not game_history and ctx.role == "STUDENT":
        raise ScopeForbidden("This game is not assigned to your batch.")

    eff_status = (
        GameRepository.resolve_effective_assignment_status(
            assignment.get("status"), assignment.get("start_date"), assignment.get("deadline")
        )
        if assignment else None
    )

    # Dynamic indicator metadata and rubric instructions
    indicator_codes = g.get("supported_parameters") or []
    eedi_cfg = (assignment.get("eedi_config") or {}) if assignment else {}
    if isinstance(eedi_cfg, str):
        import json
        try:
            eedi_cfg = json.loads(eedi_cfg)
        except Exception:
            eedi_cfg = {}
    cfg_weights = eedi_cfg.get("weights") or {}
    cfg_rubric = eedi_cfg.get("rubric") or {
        "scale": "1-5 per question normalized to 0-100 overall",
        "description": "Adaptive rubric weighting questions by difficulty and parameter impact."
    }

    indicators = []
    async with get_pg_connection() as conn:
        if indicator_codes:
            rows = await conn.fetch(
                "SELECT code, label, pillar, description FROM evaluation_parameters WHERE code = ANY($1)",
                indicator_codes
            )
            for r in rows:
                code = r["code"]
                indicators.append({
                    "code": code,
                    "name": r["label"],
                    "label": r["label"],
                    "pillar": r["pillar"],
                    "description": r["description"],
                    "weight": float(cfg_weights.get(code, 1.0))
                })

    max_att = assignment.get("max_attempts") if assignment else 3
    dur_min = g.get("duration_minutes") or 10

    instructions = {
        "eediIndicators": indicators,
        "configuredWeights": cfg_weights,
        "scoringRubric": cfg_rubric,
        "mapping": {
            "COM": "Communication",
            "BEH": "Behaviour",
            "CNF": "Confidence",
            "INT": "Interview",
            "PRB": "Problem Solving",
            "CAR": "Career Readiness",
            "LDR": "Leadership",
            "TEC": "Technical",
        },
        "attemptRules": {
            "maxAttempts": max_att,
            "durationMinutes": dur_min,
            "lives": 3,
            "passingScore": float(eedi_cfg.get("pass_score", 60.0)),
        }
    }

    return {
        "success": True,
        "data": {
            "id": str(g["id"]),
            "code": g["code"],
            "title": g["title"],
            "description": g["description"],
            "category": g["category"],
            "version": g["version"],
            "status": g["status"],
            "durationMinutes": dur_min,
            "xpReward": g["xp_reward"],
            "skills": g["supported_parameters"],
            "config": g["config"],
            "questionSet": {
                "id": str(qset["id"]),
                "version": qset["version"],
                "totalQuestions": qset["total_questions"],
            } if qset else None,
            "isAssigned": assignment is not None,
            "assignmentStatus": eff_status,
            "canPlay": eff_status == "ACTIVE" if eff_status else False,
            "assignment": assignment,
            "instructions": instructions,
            "attemptsCount": len(game_history),
            "bestScore": max([h["raw_score"] for h in game_history], default=0),
        }
    }


@router.get("/student/games/{game_id}/instructions")
async def participant_get_instructions(
    game_id: str,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Return explicit instructions, rubric, and indicator measurement settings for a game."""
    game_res = await participant_get_game(game_id=game_id, ctx=ctx)
    return {
        "success": True,
        "data": game_res["data"]["instructions"]
    }


@router.post("/student/games/{game_id}/start")
async def participant_start_attempt(
    game_id: str,
    payload: StartAttemptRequest | None = None,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Initialize a game attempt, strictly enforcing batch assignment ownership, timeline, and limits."""
    try:
        g = await GameRepository.get_game_by_id(game_id)
    except Exception:
        g = await GameRepository.get_game_by_code(game_id)

    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    requested_asgn_id = (payload.assignment_id or payload.assignmentId) if payload else None

    # 1. Resolve assignment strictly within the student's verified batch enrollment(s)
    if requested_asgn_id:
        assignment = await GameRepository.get_participant_assignment_by_id(
            ctx.user_id, requested_asgn_id, g["id"]
        )
        if not assignment:
            raise ScopeForbidden("This game assignment is not available for your batch.")
    else:
        assignment = await GameRepository.get_participant_assignment(ctx.user_id, g["id"])

    # 2. Check for an existing IN_PROGRESS attempt to resume (safe even after assignment ends)
    past_attempts = await GameRepository.get_participant_game_history(ctx.user_id, limit=50)
    game_attempts = [a for a in past_attempts if str(a.get("game_id")) == str(g["id"])]
    if requested_asgn_id:
        in_progress = next(
            (a for a in game_attempts if a.get("status") == "IN_PROGRESS" and str(a.get("assignment_id")) == str(requested_asgn_id)),
            None,
        )
    else:
        in_progress = next((a for a in game_attempts if a.get("status") == "IN_PROGRESS"), None)

    if in_progress:
        qset = await GameRepository.get_question_set_by_id(in_progress["question_set_id"])
        first_question = await GameEngine.get_next_question(in_progress["id"])
        return {
            "success": True,
            "data": {
                "attemptId": str(in_progress["id"]),
                "gameId": str(g["id"]),
                "gameCode": g["code"],
                "gameTitle": g["title"],
                "assignmentId": str(in_progress["assignment_id"]) if in_progress.get("assignment_id") else None,
                "questionSetId": str(qset["id"]) if qset else None,
                "livesRemaining": in_progress["lives_remaining"],
                "currentDifficulty": in_progress["current_difficulty"],
                "rawScore": float(in_progress["raw_score"] or 0),
                "elapsedSeconds": int(in_progress["duration_seconds"] or 0),
                "firstQuestion": first_question,
                "timeLimitSeconds": g.get("duration_minutes", 10) * 60,
                "config": g.get("config", {}),
            }
        }

    # 3. No IN_PROGRESS attempt: enforce strict assignment existence, status, and timeline window
    if not assignment:
        any_asgn = await GameRepository.get_participant_any_assignment(ctx.user_id, g["id"])
        if any_asgn:
            eff = GameRepository.resolve_effective_assignment_status(
                any_asgn.get("status"), any_asgn.get("start_date"), any_asgn.get("deadline")
            )
            if eff == "SCHEDULED":
                raise ValidationError("This game assignment has not started yet.")
            if eff in ("ENDED", "ARCHIVED"):
                raise ValidationError("This game assignment has ended and is no longer accepting new attempts.")
        raise ScopeForbidden("This game is not assigned to your batch.")

    eff_status = GameRepository.resolve_effective_assignment_status(
        assignment.get("status"), assignment.get("start_date"), assignment.get("deadline")
    )
    if eff_status == "SCHEDULED":
        raise ValidationError("This game assignment has not started yet.")
    if eff_status in ("ENDED", "ARCHIVED"):
        raise ValidationError("This game assignment has ended and is no longer accepting new attempts.")

    # 4. Enforce attempt limit strictly for this assignment
    matching_finished = [
        a for a in past_attempts
        if str(a.get("assignment_id")) == str(assignment["id"]) and a.get("status") in ("COMPLETED", "FAILED", "TIMED_OUT")
    ]
    if len(matching_finished) >= assignment["max_attempts"]:
        raise ValidationError(f"Maximum attempt limit ({assignment['max_attempts']}) reached for this assignment.")

    # 5. Authoritative question set resolution: priority to assignment.question_set_id
    qset = None
    if assignment.get("question_set_id"):
        qset = await GameRepository.get_question_set_by_id(assignment["question_set_id"])
        if not qset:
            raise NotFound("Assigned question set could not be found.")
        if str(qset["game_id"]) != str(g["id"]):
            raise ValidationError("Assigned question set does not belong to this game.")

    # Fallback to active question set if no specific question set assigned
    if not qset:
        qset = await GameRepository.get_active_question_set(g["id"])

    if not qset:
        raise ValidationError("No active or assigned question set available for this game.")

    attempt = await GameRepository.create_attempt(
        game_id=g["id"],
        question_set_id=qset["id"],
        participant_id=ctx.user_id,
        assignment_id=assignment["id"],
        institution_id=ctx.college_id,
        department_id=ctx.department_id
    )

    first_question = await GameEngine.get_next_question(attempt["id"])

    return {
        "success": True,
        "data": {
            "attemptId": str(attempt["id"]),
            "gameId": str(g["id"]),
            "gameCode": g["code"],
            "gameTitle": g["title"],
            "assignmentId": str(assignment["id"]),
            "questionSetId": str(qset["id"]),
            "livesRemaining": attempt["lives_remaining"],
            "currentDifficulty": attempt["current_difficulty"],
            "firstQuestion": first_question,
            "timeLimitSeconds": g.get("duration_minutes", 10) * 60,
            "config": g.get("config", {}),
        }
    }


@router.get("/student/games/{attempt_id}/next-question")
async def participant_next_question(
    attempt_id: str,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Fetch next adaptive unconsumed question for this attempt."""
    attempt = await GameRepository.get_attempt(attempt_id)
    if not attempt:
        raise NotFound("Attempt not found.")

    if str(attempt["participant_user_id"]) != str(ctx.user_id) and ctx.role != "SUPER_ADMIN":
        raise RoleForbidden("Access denied to this attempt.")

    question = await GameEngine.get_next_question(attempt_id)
    return {
        "success": True,
        "data": {
            "question": question,
            "isCompleted": question is None,
            "livesRemaining": attempt["lives_remaining"],
            "rawScore": attempt["raw_score"],
            "currentDifficulty": attempt["current_difficulty"]
        }
    }


@router.post("/student/games/{attempt_id}/submit")
async def participant_submit_answer(
    attempt_id: str,
    payload: AnswerSubmissionRequest,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Submit answer server-side, evaluate correctness, calculate score, and adapt difficulty."""
    attempt = await GameRepository.get_attempt(attempt_id)
    if not attempt:
        raise NotFound("Attempt not found.")

    if str(attempt["participant_user_id"]) != str(ctx.user_id) and ctx.role != "SUPER_ADMIN":
        raise RoleForbidden("Access denied to this attempt.")

    try:
        result = await GameEngine.submit_answer(
            attempt_id=attempt_id,
            question_id=payload.question_id,
            selected_option=payload.selected_option,
            response_time_ms=payload.response_time_ms
        )
    except ValueError as e:
        raise ValidationError(str(e))

    return {
        "success": True,
        "data": result
    }


@router.post("/student/games/{attempt_id}/finish")
async def participant_finish_attempt(
    attempt_id: str,
    payload: FinishAttemptRequest,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Conclude attempt, calculate real traceable EEDI scores and award XP."""
    attempt = await GameRepository.get_attempt(attempt_id)
    if not attempt:
        raise NotFound("Attempt not found.")

    if str(attempt["participant_user_id"]) != str(ctx.user_id) and ctx.role != "SUPER_ADMIN":
        raise RoleForbidden("Access denied to this attempt.")

    report = await GameEngine.finish_attempt(
        attempt_id=attempt_id,
        duration_seconds=payload.duration_seconds
    )

    return {
        "success": True,
        "data": report
    }


@router.post("/student/games/{attempt_id}/event")
async def participant_record_event(
    attempt_id: str,
    payload: GameEventRequest,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Persist a runtime game event for audit, anti-cheat, and gameplay traceability."""
    attempt = await GameRepository.get_attempt(attempt_id)
    if not attempt:
        raise NotFound("Attempt not found.")

    if str(attempt["participant_user_id"]) != str(ctx.user_id) and ctx.role != "SUPER_ADMIN":
        raise RoleForbidden("Access denied to this attempt.")

    if attempt["status"] != "IN_PROGRESS":
        raise ValidationError("Cannot log events for a concluded attempt.")

    event_type = (payload.event_type or payload.type or "").strip()
    if not event_type:
        raise ValidationError("event_type is required.")

    # Disallow overriding authoritative scores or EEDI via event payload
    event_payload = dict(payload.payload or {})
    event_payload.pop("final_eedi", None)
    event_payload.pop("raw_score", None)
    event_payload.pop("xp_earned", None)

    saved = await GameRepository.record_event(
        attempt_id=attempt_id,
        event_type=event_type,
        payload=event_payload
    )

    return {
        "success": True,
        "data": {
            "eventId": str(saved["id"]) if saved.get("id") else None,
            "eventType": event_type,
            "recorded": True
        }
    }


@router.get("/student/games/{attempt_id}/report")
async def participant_get_report(
    attempt_id: str,
    ctx: ScopeContext = StudentCtx
) -> dict[str, Any]:
    """Retrieve full traceable evaluation report for an attempt."""
    attempt = await GameRepository.get_attempt(attempt_id)
    if not attempt:
        raise NotFound("Attempt not found.")

    if str(attempt["participant_user_id"]) != str(ctx.user_id) and ctx.role not in ("SUPER_ADMIN", "TRAINER", "ADMIN"):
        raise RoleForbidden("Access denied to this attempt report.")

    answers = await GameRepository.get_attempt_answers(attempt_id)

    return {
        "success": True,
        "data": {
            "attempt": attempt,
            "answers": answers,
            "metrics": attempt.get("performance_metrics", {}),
            "finalEedi": float(attempt["final_eedi"]) if attempt.get("final_eedi") else 0.0,
            "rawScore": attempt["raw_score"],
            "xpEarned": attempt["xp_earned"],
            "status": attempt["status"],
            "completedAt": attempt["completed_at"].isoformat() if attempt.get("completed_at") else None,
        }
    }


# =============================================================================
# TRAINER QUESTION CSV WORKFLOW & ASSIGNMENT ENDPOINTS
# =============================================================================

@router.get("/trainer/games")
async def trainer_list_games(ctx: ScopeContext = TrainerCtx) -> dict[str, Any]:
    """List games and question set status for Trainer."""
    games = await GameRepository.list_games(status="PUBLISHED")
    out = []
    for g in games:
        qset = await GameRepository.get_active_question_set(g["id"])
        params_list = g.get("supported_parameters") or []
        out.append({
            "id": str(g["id"]),
            "code": g["code"],
            "title": g["title"],
            "description": g.get("description") or "",
            "category": g.get("category") or "General",
            "version": g.get("version") or "1.0.0",
            "durationMinutes": g.get("duration_minutes") or 10,
            "xpReward": g.get("xp_reward") or 100,
            "supportedParameters": params_list,
            "skillsTrained": params_list,
            "skills": params_list,
            "active": bool(qset),
            "activeQuestionSet": {
                "id": str(qset["id"]),
                "version": qset["version"],
                "totalQuestions": qset["total_questions"],
            } if qset else None,
        })
    return {"success": True, "data": out}


@router.post("/trainer/games/validate-csv")
async def trainer_validate_csv(
    file: UploadFile = File(...),
    ctx: ScopeContext = TrainerCtx
) -> dict[str, Any]:
    """Validate question CSV file without saving to database. Provides instant row-by-row feedback."""
    content = await file.read()
    report = await GameCSVService.validate_csv(content)
    return {
        "success": True,
        "data": report
    }


@router.get("/trainer/games/{game_id}/csv-schema")
async def trainer_get_game_csv_schema(
    game_id: str,
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    """Return game-specific CSV schema, valid values, and 2 sample rows."""
    g = await GameRepository.get_game_by_id(game_id) or await GameRepository.get_game_by_code(game_id)
    if not g:
        raise NotFound(f"Game '{game_id}' not found.")
    schema = await GameCSVService.get_template_schema(g)
    schema.pop("csvContent", None)
    return {"success": True, "data": schema}


@router.get("/trainer/games/{game_id}/csv-template")
async def trainer_download_game_csv_template(
    game_id: str,
    ctx: ScopeContext = TrainerCtx,
) -> StreamingResponse:
    """Download a validator-compatible CSV template tailored to the selected game."""
    g = await GameRepository.get_game_by_id(game_id) or await GameRepository.get_game_by_code(game_id)
    if not g:
        raise NotFound(f"Game '{game_id}' not found.")
    schema = await GameCSVService.get_template_schema(g)
    csv_bytes = schema["csvContent"].encode("utf-8")
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{schema["filename"]}"'},
    )


@router.post("/trainer/games/{game_id}/questions/csv")
async def trainer_upload_questions_csv(
    game_id: str,
    file: UploadFile = File(...),
    title: str = Form("Trainer Uploaded Question Set"),
    description: str | None = Form(None),
    activate: bool = Form(True),
    ctx: ScopeContext = TrainerCtx
) -> dict[str, Any]:
    """Upload, server-validate, and activate question CSV for a game."""
    try:
        g = await GameRepository.get_game_by_id(game_id)
    except Exception:
        g = await GameRepository.get_game_by_code(game_id)

    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    content = await file.read()
    report = await GameCSVService.validate_csv(content)

    if not report["is_valid"]:
        raise ValidationError(
            f"CSV validation failed with {report['invalid_count']} error(s). Please review row-level errors."
        )

    # Ingest validated rows
    qset = await GameRepository.create_question_set(
        game_id=g["id"],
        trainer_id=ctx.user_id,
        institution_id=ctx.college_id,
        title=title,
        description=description,
        questions=report["valid_rows"],
        activate_immediately=activate
    )

    return {
        "success": True,
        "message": f"Successfully imported and activated {len(report['valid_rows'])} questions for {g['title']}.",
        "data": {
            "questionSetId": str(qset["id"]),
            "version": qset["version"],
            "totalQuestions": qset["total_questions"],
            "isActive": qset["is_active"]
        }
    }


@router.get("/trainer/games/{game_id}/question-sets")
async def trainer_list_question_sets(
    game_id: str,
    ctx: ScopeContext = TrainerCtx
) -> dict[str, Any]:
    """List all question sets created for a game."""
    try:
        g = await GameRepository.get_game_by_id(game_id)
    except Exception:
        g = await GameRepository.get_game_by_code(game_id)

    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    qsets = await GameRepository.list_question_sets_for_game(g["id"])
    return {
        "success": True,
        "data": [
            {
                "id": str(qs["id"]),
                "version": qs["version"],
                "title": qs["title"],
                "description": qs["description"],
                "isActive": qs["is_active"],
                "totalQuestions": qs["total_questions"],
                "trainerName": qs.get("trainer_name"),
                "createdAt": qs["created_at"].isoformat() if qs.get("created_at") else None,
            }
            for qs in qsets
        ]
    }


@router.post("/trainer/games/assign")
async def trainer_assign_game(
    payload: GameAssignmentRequest,
    ctx: ScopeContext = TrainerCtx
) -> dict[str, Any]:
    """Assign game and active question set to one or multiple authorized participant batches."""
    from app.db.postgres import get_pg_connection

    gid = payload.game_id or payload.gameCode
    if not gid:
        raise ValidationError("game_id or gameCode is required.")
    
    target_batches = []
    if payload.batch_ids or payload.batchIds:
        target_batches = [str(b).strip() for b in (payload.batch_ids or payload.batchIds) if str(b).strip()]
    elif payload.batch_id or payload.batchId:
        target_batches = [str(payload.batch_id or payload.batchId).strip()]

    if not target_batches:
        raise ValidationError("At least one batch_id is required.")

    g = await GameRepository.get_game_by_id(gid)
    if not g:
        g = await GameRepository.get_game_by_code(gid)

    if not g:
        raise NotFound(f"Game '{gid}' not found.")

    if g.get("status") != "PUBLISHED":
        raise ValidationError("Only published games can be assigned to batches.")

    trainer_uuid = UUID(str(ctx.user_id))
    sd = payload.start_date or payload.startDate
    sd_parsed = None
    if sd:
        try:
            sd_parsed = datetime.fromisoformat(str(sd).replace("Z", "+00:00"))
        except Exception:
            sd_parsed = None
    dl = payload.deadline or payload.dueDate
    dl_parsed = None
    if dl:
        try:
            dl_parsed = datetime.fromisoformat(str(dl).replace("Z", "+00:00"))
        except Exception:
            dl_parsed = None
    if sd_parsed and dl_parsed and dl_parsed < sd_parsed:
        raise ValidationError("End date/deadline cannot be earlier than start date.")

    ps_val = payload.pass_score if payload.pass_score is not None else payload.passScore
    eedi_cfg = payload.eedi_config or payload.eediConfig or {}
    created_assignments = []

    async with get_pg_connection() as conn:
        for bid in target_batches:
            batch_uuid = UUID(str(bid))
            batch_row = await conn.fetchrow(
                "SELECT id, institution_id, department_id, status, name FROM batches WHERE id = $1 AND deleted_at IS NULL",
                batch_uuid
            )
            if not batch_row:
                raise NotFound(f"Batch '{bid}' not found.")
            if str(batch_row["status"]) != "ACTIVE":
                raise ValidationError(f"Batch '{batch_row['name']}' is not active.")

            # Check trainer assigned to this batch with active status & valid date window
            is_assigned = await conn.fetchval(
                """
                SELECT 1 FROM batch_trainers 
                WHERE batch_id = $1 AND trainer_user_id = $2
                  AND (status IS NULL OR status = 'ACTIVE')
                  AND (start_date IS NULL OR start_date <= CURRENT_DATE)
                  AND (end_date IS NULL OR end_date >= CURRENT_DATE)
                """,
                batch_uuid, trainer_uuid
            )
            if not is_assigned and ctx.role != "SUPER_ADMIN":
                raise ScopeForbidden(f"Trainer is not actively assigned to batch '{batch_row['name']}'.")

            try:
                assignment = await GameRepository.create_game_assignment(
                    game_id=g["id"],
                    question_set_id=payload.question_set_id or payload.questionSetId,
                    trainer_id=ctx.user_id,
                    institution_id=batch_row["institution_id"] or ctx.college_id,
                    department_id=batch_row["department_id"] or ctx.department_id,
                    batch_id=batch_uuid,
                    start_date=sd_parsed,
                    deadline=dl_parsed,
                    max_attempts=payload.max_attempts,
                    pass_score=ps_val,
                    notes=payload.notes,
                    eedi_config=eedi_cfg
                )
            except Conflict:
                if len(target_batches) == 1:
                    raise
                continue
            await write_audit(
                ctx,
                action="assign_game",
                entity_type="game_assignments",
                entity_id=str(assignment["id"]),
                detail=f"game={g['code']} batch={batch_row['name']} status={assignment['status']}",
            )
            created_assignments.append({
                "id": str(assignment["id"]),
                "assignmentId": str(assignment["id"]),
                "gameId": str(g["id"]),
                "questionSetId": str(assignment["question_set_id"]) if assignment.get("question_set_id") else None,
                "batchId": str(assignment["batch_id"]),
                "batchName": batch_row["name"],
                "status": assignment["status"],
                "startDate": assignment["start_date"].isoformat() if assignment.get("start_date") else None,
                "deadline": assignment["deadline"].isoformat() if assignment.get("deadline") else None,
                "passScore": float(assignment["pass_score"]) if assignment.get("pass_score") is not None else None,
                "maxAttempts": assignment["max_attempts"],
                "notes": assignment.get("notes"),
                "eediConfig": eedi_cfg
            })

    if not created_assignments and target_batches:
        raise Conflict("All selected batches already have active assignments for this game.")

    first_item = created_assignments[0] if created_assignments else {}
    return {
        "success": True,
        "message": f"Game '{g['title']}' successfully assigned to {len(created_assignments)} batch(es).",
        "data": {
            **first_item,
            "assignments": created_assignments,
            "assignedBatchCount": len(created_assignments)
        }
    }


@router.get("/trainer/games/analytics")
async def trainer_game_analytics(
    game_id: str | None = Query(None),
    batchId: str | None = Query(None),
    dateFrom: str | None = Query(None),
    dateTo: str | None = Query(None),
    status: str | None = Query(None),
    ctx: ScopeContext = TrainerCtx
) -> dict[str, Any]:
    """Aggregate analytics for Trainer with strict batch_trainers authorization."""
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    allowed_batches = await GameRepository.get_authorized_batch_ids(ctx.user_id, is_super_admin=is_sa)
    if batchId and not is_sa:
        async with get_pg_connection() as conn:
            if not await GameRepository.check_trainer_batch_access(conn, ctx.user_id, batchId, is_super_admin=False):
                raise ScopeForbidden("You are not authorized to view analytics for this batch.")

    df_parsed = None
    dt_parsed = None
    if dateFrom:
        try:
            df_parsed = datetime.fromisoformat(dateFrom.replace("Z", "+00:00"))
        except Exception:
            df_parsed = None
    if dateTo:
        try:
            dt_parsed = datetime.fromisoformat(dateTo.replace("Z", "+00:00"))
        except Exception:
            dt_parsed = None

    analytics = await GameRepository.get_game_analytics(
        game_id=game_id,
        institution_id=ctx.college_id if not is_sa else None,
        batch_id=batchId,
        allowed_batch_ids=allowed_batches,
        date_from=df_parsed,
        date_to=dt_parsed,
        assignment_status=status,
    )
    return {
        "success": True,
        "data": analytics
    }


# =============================================================================
# GAME MANAGEMENT SYSTEM: ASSIGNMENTS, PARTICIPANTS, FEEDBACK & EXCEL EXPORT
# =============================================================================

@router.post("/student/games/{game_id}/feedback")
async def student_submit_game_feedback(
    game_id: str,
    payload: GameFeedbackRequest,
    ctx: ScopeContext = StudentCtx,
) -> dict[str, Any]:
    """Submit optional student feedback for an explicitly owned attempt_id."""
    att_id = (payload.attempt_id or payload.attemptId or "").strip()
    if not att_id:
        raise ValidationError("attempt_id is required to submit game feedback.")
    overall = payload.overall_rating if payload.overall_rating is not None else payload.overallRating
    quality = payload.question_quality_rating if payload.question_quality_rating is not None else payload.questionQualityRating
    time_mgmt = (payload.time_management or payload.timeManagement or "").strip()
    if overall is None or quality is None:
        raise ValidationError("overall_rating and question_quality_rating (1-5) are required.")
    diff = payload.difficulty.strip().title()
    if diff not in ("Easy", "Moderate", "Difficult"):
        raise ValidationError("difficulty must be Easy, Moderate, or Difficult.")
    tm = time_mgmt.title()
    if tm not in ("Sufficient", "Insufficient"):
        raise ValidationError("time_management must be Sufficient or Insufficient.")

    g = await GameRepository.get_game_by_id(game_id) or await GameRepository.get_game_by_code(game_id)
    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    fb = await GameRepository.upsert_game_feedback(
        game_id=g["id"],
        attempt_id=att_id,
        participant_user_id=ctx.user_id,
        overall_rating=overall,
        difficulty=diff,
        question_quality_rating=quality,
        time_management=tm,
        written_feedback=payload.written_feedback if payload.written_feedback is not None else payload.writtenFeedback,
    )
    return {"success": True, "data": fb}


@router.get("/student/games/{game_id}/feedback")
async def student_get_game_feedback(
    game_id: str,
    attempt_id: str = Query(..., min_length=4),
    ctx: ScopeContext = StudentCtx,
) -> dict[str, Any]:
    """Retrieve student's own submitted feedback for an explicit attempt_id."""
    g = await GameRepository.get_game_by_id(game_id) or await GameRepository.get_game_by_code(game_id)
    if not g:
        raise NotFound(f"Game '{game_id}' not found.")
    fb = await GameRepository.get_student_game_feedback(g["id"], attempt_id, ctx.user_id)
    return {"success": True, "data": fb}


@router.get("/trainer/games/assignments")
async def trainer_list_game_assignments(
    batchId: str | None = Query(None),
    gameId: str | None = Query(None),
    gameName: str | None = Query(None),
    batchName: str | None = Query(None),
    status: str | None = Query(None),
    search: str | None = Query(None),
    startFrom: str | None = Query(None),
    startTo: str | None = Query(None),
    endFrom: str | None = Query(None),
    endTo: str | None = Query(None),
    createdFrom: str | None = Query(None),
    createdTo: str | None = Query(None),
    participation: str | None = Query(None),
    sortBy: str = Query("created_at"),
    sortDir: str = Query("desc"),
    page: int = Query(1, ge=1),
    pageSize: int = Query(25, ge=1, le=100),
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    allowed = await GameRepository.get_authorized_batch_ids(ctx.user_id, is_super_admin=is_sa)
    if batchId and not is_sa:
        async with get_pg_connection() as conn:
            if not await GameRepository.check_trainer_batch_access(conn, ctx.user_id, batchId, is_super_admin=False):
                raise ScopeForbidden("You are not authorized to view assignments for this batch.")

    def _opt_dt(val: str | None, end_of_day: bool = False) -> datetime | None:
        if not val or not val.strip():
            return None
        s = val.strip()
        try:
            if len(s) == 10:
                s = f"{s}T{'23:59:59+00:00' if end_of_day else '00:00:00+00:00'}"
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None

    data = await GameRepository.list_assignments(
        allowed_batch_ids=allowed,
        batch_id=batchId,
        game_id=gameId,
        game_name=gameName,
        batch_name=batchName,
        status=status,
        search=search,
        start_from=_opt_dt(startFrom),
        start_to=_opt_dt(startTo, end_of_day=True),
        end_from=_opt_dt(endFrom),
        end_to=_opt_dt(endTo, end_of_day=True),
        created_from=_opt_dt(createdFrom),
        created_to=_opt_dt(createdTo, end_of_day=True),
        participation=participation,
        sort_by=sortBy,
        sort_dir=sortDir,
        page=page,
        page_size=pageSize,
    )
    return {"success": True, "data": data}


@router.get("/trainer/games/assignments/{assignment_id}")
async def trainer_get_game_assignment_detail(
    assignment_id: str,
    includeUnassigned: bool = Query(False),
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    data = await GameRepository.get_assignment_detail(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        include_unassigned=includeUnassigned,
    )
    return {"success": True, "data": data}


@router.patch("/trainer/games/assignments/{assignment_id}")
async def trainer_update_game_assignment(
    assignment_id: str,
    payload: UpdateGameAssignmentRequest,
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    fields = payload.model_fields_set

    def _parse_dt(val: str | None) -> datetime | None:
        if not val:
            return None
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))

    sd_arg: Any = ...
    if "startDate" in fields or "start_date" in fields:
        sd_arg = _parse_dt(payload.startDate if "startDate" in fields else payload.start_date)
    dl_arg: Any = ...
    if "deadline" in fields or "dueDate" in fields:
        dl_arg = _parse_dt(payload.deadline if "deadline" in fields else payload.dueDate)
    ps_arg: Any = ...
    if "passScore" in fields or "pass_score" in fields:
        ps_arg = payload.passScore if "passScore" in fields else payload.pass_score
    notes_arg: Any = ... if "notes" not in fields else payload.notes
    max_att = payload.maxAttempts if payload.maxAttempts is not None else payload.max_attempts
    qs_id = payload.questionSetId if payload.questionSetId is not None else payload.question_set_id

    updated = await GameRepository.update_assignment(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        start_date=sd_arg,
        deadline=dl_arg,
        max_attempts=max_att,
        pass_score=ps_arg,
        notes=notes_arg,
        question_set_id=qs_id,
        status=payload.status,
    )
    await write_audit(
        ctx,
        action="update_game_assignment",
        entity_type="game_assignments",
        entity_id=assignment_id,
        detail=f"status={updated['status']} qset={updated['questionSetId']}",
    )
    return {"success": True, "data": updated}


@router.post("/trainer/games/assignments/{assignment_id}/end")
async def trainer_end_game_assignment(
    assignment_id: str,
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    res = await GameRepository.end_assignment(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
    )
    await write_audit(
        ctx,
        action="end_game_assignment",
        entity_type="game_assignments",
        entity_id=assignment_id,
        detail=f"in_progress_sessions={res['inProgressSessions']}",
    )
    return {"success": True, "data": res}


@router.get("/trainer/games/assignments/{assignment_id}/participants")
async def trainer_get_game_assignment_participants(
    assignment_id: str,
    includeUnassigned: bool = Query(False),
    search: str | None = Query(None),
    filter: str | None = Query("all"),
    sortBy: str = Query("name"),
    sortDir: str = Query("asc"),
    page: int = Query(1, ge=1),
    pageSize: int = Query(50, ge=1, le=500),
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    data = await GameRepository.get_assignment_participants(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        include_unassigned=includeUnassigned,
        search=search,
        filter_status=filter,
        sort_by=sortBy,
        sort_dir=sortDir,
        page=page,
        page_size=pageSize,
    )
    data.pop("_allItems", None)
    return {"success": True, "data": data}


@router.get("/trainer/games/assignments/{assignment_id}/students/{student_id}/attempts")
async def trainer_get_student_game_attempts(
    assignment_id: str,
    student_id: str,
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    items = await GameRepository.get_student_assignment_attempts(
        assignment_id=assignment_id,
        student_id=student_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
    )
    return {"success": True, "data": items}


@router.get("/trainer/games/assignments/{assignment_id}/feedback")
async def trainer_get_game_assignment_feedback(
    assignment_id: str,
    latestPerStudent: bool = Query(True),
    rating: int | None = Query(None, ge=1, le=5),
    ctx: ScopeContext = TrainerCtx,
) -> dict[str, Any]:
    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    data = await GameRepository.get_assignment_feedback(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        latest_per_student=latestPerStudent,
        rating_filter=rating,
    )
    return {"success": True, "data": data}


@router.get("/trainer/games/assignments/{assignment_id}/export.xlsx")
async def trainer_export_game_assignment_excel(
    assignment_id: str,
    includeUnassigned: bool = Query(False),
    ctx: ScopeContext = TrainerCtx,
) -> StreamingResponse:
    """Batch-wide 4-sheet openpyxl export including ALL unplayed students with true NULL blanks."""
    import re
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    is_sa = ctx.role == Role.SUPER_ADMIN.value or ctx.role == Role.SUPER_ADMIN
    detail = await GameRepository.get_assignment_detail(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        include_unassigned=includeUnassigned,
    )
    roster = await GameRepository.get_assignment_participants(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        include_unassigned=includeUnassigned,
        page=1,
        page_size=0,
    )
    all_students = roster.pop("_allItems")
    fb = await GameRepository.get_assignment_feedback(
        assignment_id=assignment_id,
        trainer_user_id=ctx.user_id,
        is_super_admin=is_sa,
        latest_per_student=False,
    )

    asgn = detail["assignment"]
    stats = detail["stats"]
    wb = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")

    def _style_header(ws: Any, headers: list[str]) -> None:
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill

    # Sheet 1: Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    _style_header(ws_sum, ["Metric", "Value"])
    summary_rows = [
        ("Game", asgn["gameTitle"]),
        ("Batch", asgn["batchName"]),
        ("Status", asgn["status"]),
        ("Question Set Version", f"v{asgn['questionSetVersion']}" if asgn.get("questionSetVersion") else None),
        ("Start Date", asgn["startDate"]),
        ("End Date / Deadline", asgn["deadline"]),
        ("Max Attempts", asgn["maxAttempts"]),
        ("Pass Score (%)", asgn["passScore"]),
        ("Total Assigned Students", stats["totalStudents"]),
        ("Students Played", stats["playedStudents"]),
        ("Students Not Played", stats["notPlayedStudents"]),
        ("Participation Rate (%)", stats["participationRate"]),
        ("Total Attempts", stats["totalAttempts"]),
        ("Pass Count", stats["passCount"]),
        ("Fail Count", stats["failCount"]),
        ("Pass Ratio (%)", stats["passRatio"]),
        ("Avg Best Accuracy (%)", stats["avgBestAccuracy"]),
        ("Avg EEDI Score", stats["avgEedi"]),
        ("Optional Feedback Count", stats["feedbackCount"]),
        ("Avg Feedback Rating", stats["avgOverallRating"]),
    ]
    for metric, val in summary_rows:
        ws_sum.append([metric, val])

    # Sheet 2: Participants (ALL batch students; unplayed keep true None/blank cells)
    ws_part = wb.create_sheet("Participants")
    _style_header(
        ws_part,
        [
            "Student Name", "Student ID / Roll No", "Batch", "Game Name",
            "Play Status", "Total Attempts", "First Played At", "Last Played At",
            "Best Score (pts)", "Latest Score (pts)", "Best Accuracy (%)", "Latest Accuracy (%)",
            "Pass / Fail Status", "EEDI Evaluation", "EEDI Score",
        ],
    )
    play_label = {
        "PLAYED": "Played",
        "NOT_PLAYED": "Not Played",
        "IN_PROGRESS": "In Progress",
        "ABANDONED": "Abandoned",
    }
    for s in all_students:
        is_unplayed = s["playStatus"] == "NOT_PLAYED"
        ws_part.append([
            s["studentName"],
            s["rollNumber"] or None,
            s["batchName"],
            s["gameTitle"],
            play_label.get(s["playStatus"], s["playStatus"]),
            0 if is_unplayed else s["totalAttempts"],
            None if is_unplayed else s["firstPlayedAt"],
            None if is_unplayed else s["lastPlayedAt"],
            None if is_unplayed else s["bestScore"],
            None if is_unplayed else s["latestScore"],
            None if is_unplayed else s["bestAccuracy"],
            None if is_unplayed else s["latestAccuracy"],
            None if is_unplayed else s["passFail"],
            None if is_unplayed else s["eediStatus"],
            None if is_unplayed else s["eediScore"],
        ])

    # Sheet 3: Attempt History
    ws_att = wb.create_sheet("Attempt History")
    _style_header(
        ws_att,
        [
            "Student Name", "Student ID / Roll No", "Attempt ID", "Status",
            "Question Set Version", "Raw Score (pts)", "Correct Answers", "Total Questions",
            "Accuracy (%)", "Highest Difficulty", "Duration (s)", "XP Earned",
            "EEDI Score", "Started At", "Completed At",
        ],
    )
    async with get_pg_connection() as conn:
        att_rows = await conn.fetch(
            """
            SELECT ga.*, u.name AS student_name, COALESCE(sp.roll_number, '') AS roll_number,
                   qs.version AS qset_version
            FROM game_attempts ga
            JOIN users u ON u.id = ga.participant_user_id
            LEFT JOIN student_profiles sp ON sp.user_id = u.id
            LEFT JOIN game_question_sets qs ON qs.id = ga.question_set_id
            WHERE ga.assignment_id = $1
            ORDER BY ga.started_at DESC
            """,
            UUID(str(assignment_id)),
        )
    for r in att_rows:
        tq = int(r["total_questions"] or 0)
        acc = round((int(r["correct_answers"] or 0) / tq) * 100.0, 2) if tq > 0 else None
        ws_att.append([
            r["student_name"],
            r["roll_number"] or None,
            str(r["id"]),
            str(r["status"]),
            f"v{r['qset_version']}" if r.get("qset_version") else None,
            int(r["raw_score"] or 0),
            int(r["correct_answers"] or 0),
            tq,
            acc,
            str(r["highest_difficulty"]),
            int(r["duration_seconds"] or 0),
            int(r["xp_earned"] or 0),
            float(r["final_eedi"]) if r["final_eedi"] is not None else None,
            r["started_at"].isoformat() if r.get("started_at") else None,
            r["completed_at"].isoformat() if r.get("completed_at") else None,
        ])

    # Sheet 4: Feedback
    ws_fb = wb.create_sheet("Feedback")
    _style_header(
        ws_fb,
        [
            "Student Name", "Student ID / Roll No", "Attempt ID",
            "Overall Rating", "Difficulty", "Question Quality Rating",
            "Time Management", "Written Feedback", "Submitted At",
        ],
    )
    for item in fb["items"]:
        ws_fb.append([
            item["studentName"],
            item["rollNumber"] or None,
            item["attemptId"],
            item["overallRating"],
            item["difficulty"],
            item["questionQualityRating"],
            item["timeManagement"],
            item["writtenFeedback"],
            item["createdAt"],
        ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    safe_game = re.sub(r"[^A-Za-z0-9_-]+", "_", asgn["gameTitle"] or "game")[:40]
    safe_batch = re.sub(r"[^A-Za-z0-9_-]+", "_", asgn["batchName"] or "batch")[:30]
    filename = f"{safe_game}_{safe_batch}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =============================================================================
# SUPER ADMIN LIFECYCLE & GOVERNANCE ENDPOINTS
# =============================================================================




@router.patch("/super-admin/games/{game_id}/status")
async def super_admin_update_status(
    game_id: str,
    payload: UpdateGameStatusRequest,
    ctx: ScopeContext = SuperAdminCtx
) -> dict[str, Any]:
    """
    Transition game lifecycle state:
    DRAFT -> UNDER_REVIEW -> APPROVED -> PUBLISHED -> UNPUBLISHED -> ARCHIVED.
    """
    allowed_statuses = {"DRAFT", "UNDER_REVIEW", "APPROVED", "PUBLISHED", "UNPUBLISHED", "ARCHIVED"}
    target_status = payload.status.upper()
    if target_status not in allowed_statuses:
        raise ValidationError(f"Invalid status '{payload.status}'. Allowed: {', '.join(allowed_statuses)}")

    try:
        g = await GameRepository.get_game_by_id(game_id)
    except Exception:
        g = await GameRepository.get_game_by_code(game_id)

    if not g:
        raise NotFound(f"Game '{game_id}' not found.")

    updated = await GameRepository.update_game_status(g["id"], target_status)

    return {
        "success": True,
        "message": f"Game '{g['title']}' status updated to {target_status}.",
        "data": {
            "id": str(updated["id"]),
            "code": updated["code"],
            "status": updated["status"]
        }
    }
