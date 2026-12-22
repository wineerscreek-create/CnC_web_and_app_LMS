"""Game & Adaptive Learning Engine Repository for PostgreSQL `cnc`."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID
from app.db.postgres import get_pg_connection, pg_transaction


def _safe_uuid(val: Any) -> UUID | None:
    """Safely convert any identifier (UUID, str, or MongoDB ObjectId hex) to a PostgreSQL UUID."""
    if val is None:
        return None
    if isinstance(val, UUID):
        return val
    s = str(val).strip()
    if not s:
        return None
    try:
        return UUID(s)
    except Exception:
        # If it's a 24-character hexadecimal ObjectId, pad it to 32 hex characters
        if len(s) == 24 and all(c in "0123456789abcdefABCDEF" for c in s):
            try:
                return UUID(s + "00000000")
            except Exception:
                pass
        return None


VALID_ASSIGNMENT_STATUSES = {"SCHEDULED", "ACTIVE", "ENDED", "ARCHIVED"}

VALID_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "SCHEDULED": {"ACTIVE", "ENDED", "ARCHIVED"},
    "ACTIVE": {"ENDED", "ARCHIVED"},
    "ENDED": {"ARCHIVED"},
    "ARCHIVED": set(),
}

# Deduplicated batch roster SQL fragment: UNION of active/pending enrollments and student_profiles
_DEDUP_BATCH_ROSTER_CTE = """
batch_roster AS (
    SELECT DISTINCT u.id AS user_id, u.name, u.email,
           COALESCE(sp.roll_number, '') AS roll_number
    FROM (
        SELECT e.participant_user_id AS user_id
        FROM enrollments e
        WHERE e.batch_id = $1 AND e.enrollment_status IN ('ACTIVE', 'PENDING')
        UNION
        SELECT sp_in.user_id
        FROM student_profiles sp_in
        WHERE sp_in.batch_id = $1
    ) r
    JOIN users u ON u.id = r.user_id AND u.deleted_at IS NULL
    LEFT JOIN student_profiles sp ON sp.user_id = u.id
)
"""


def _effective_pass_score(assign_row: dict[str, Any]) -> float | None:
    """Resolve explicit pass_score only. Never fabricate a default for historical assignments."""
    if assign_row.get("pass_score") is not None:
        return float(assign_row["pass_score"])
    cfg = assign_row.get("eedi_config") or {}
    if isinstance(cfg, str):
        try:
            cfg = json.loads(cfg)
        except Exception:
            cfg = {}
    if isinstance(cfg, dict) and cfg.get("pass_score") not in (None, ""):
        try:
            return float(cfg["pass_score"])
        except (TypeError, ValueError):
            return None
    return None


def _attempt_accuracy_pct(correct_answers: Any, total_questions: Any) -> float | None:
    tq = int(total_questions or 0)
    if tq <= 0:
        return None
    return round((int(correct_answers or 0) / tq) * 100.0, 2)


class GameRepository:
    @staticmethod
    async def list_games(status: str | None = None, category: str | None = None) -> list[dict[str, Any]]:
        """List games with optional filtering by lifecycle status and category."""
        async with get_pg_connection() as conn:
            query = "SELECT * FROM games WHERE 1=1"
            params: list[Any] = []
            if status:
                s_val = status.upper().strip()
                if s_val == "ACTIVE":
                    s_val = "PUBLISHED"
                elif s_val == "INACTIVE":
                    s_val = "UNPUBLISHED"
                params.append(s_val)
                query += f" AND status = ${len(params)}::game_status_enum"
            if category and category.lower() != "all":
                params.append(category)
                query += f" AND category = ${len(params)}"
            query += " ORDER BY created_at ASC"
            rows = await conn.fetch(query, *params)
            return [dict(r) for r in rows]




    @staticmethod
    async def get_game_by_code(code: str) -> dict[str, Any] | None:
        """Fetch game by unique code."""
        async with get_pg_connection() as conn:
            row = await conn.fetchrow("SELECT * FROM games WHERE code = $1", code)
            return dict(row) if row else None

    @staticmethod
    async def get_game_by_id(game_id: UUID | str) -> dict[str, Any] | None:
        """Fetch game by primary key UUID or code fallback."""
        g_uuid = _safe_uuid(game_id)
        if not g_uuid:
            return await GameRepository.get_game_by_code(str(game_id))
        async with get_pg_connection() as conn:
            row = await conn.fetchrow("SELECT * FROM games WHERE id = $1", g_uuid)
            if row:
                return dict(row)
            return await GameRepository.get_game_by_code(str(game_id))

    @staticmethod
    async def update_game_status(game_id: UUID | str, status: str) -> dict[str, Any] | None:
        """Update game lifecycle status (DRAFT, UNDER_REVIEW, APPROVED, PUBLISHED, UNPUBLISHED, ARCHIVED)."""
        g_uuid = _safe_uuid(game_id)
        if not g_uuid:
            return None
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                UPDATE games
                SET status = $2::game_status_enum, updated_at = NOW()
                WHERE id = $1
                RETURNING *
                """,
                g_uuid, status
            )
            return dict(row) if row else None

    @staticmethod
    async def get_active_question_set(game_id: UUID | str) -> dict[str, Any] | None:
        """Get currently active question set for a game."""
        g_uuid = _safe_uuid(game_id)
        if not g_uuid:
            g = await GameRepository.get_game_by_code(str(game_id))
            if not g:
                return None
            g_uuid = g["id"]

        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT * FROM game_question_sets
                WHERE game_id = $1 AND is_active = TRUE
                ORDER BY version DESC LIMIT 1
                """,
                g_uuid
            )
            return dict(row) if row else None

    @staticmethod
    async def get_question_set_by_id(question_set_id: UUID | str) -> dict[str, Any] | None:
        """Fetch question set by ID."""
        qs_uuid = _safe_uuid(question_set_id)
        if not qs_uuid:
            return None
        async with get_pg_connection() as conn:
            row = await conn.fetchrow("SELECT * FROM game_question_sets WHERE id = $1", qs_uuid)
            return dict(row) if row else None

    @staticmethod
    async def list_question_sets_for_game(game_id: UUID | str) -> list[dict[str, Any]]:
        """List all question sets created for a game."""
        g_uuid = _safe_uuid(game_id)
        if not g_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                """
                SELECT qs.*, u.name as trainer_name
                FROM game_question_sets qs
                LEFT JOIN users u ON qs.trainer_user_id = u.id
                WHERE qs.game_id = $1
                ORDER BY qs.created_at DESC
                """,
                g_uuid
            )
            return [dict(r) for r in rows]




    @staticmethod
    async def get_questions_by_set(question_set_id: UUID | str) -> list[dict[str, Any]]:
        """Fetch all questions belonging to a question set."""
        qs_uuid = _safe_uuid(question_set_id)
        if not qs_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                "SELECT * FROM game_questions WHERE question_set_id = $1 ORDER BY created_at ASC",
                qs_uuid
            )
            return [dict(r) for r in rows]




    @staticmethod
    async def create_question_set(
        game_id: UUID | str,
        trainer_id: UUID | str | None,
        institution_id: UUID | str | None,
        title: str,
        description: str | None,
        questions: list[dict[str, Any]],
        activate_immediately: bool = True
    ) -> dict[str, Any]:
        """Atomically create a question set and its questions."""
        async with pg_transaction() as conn:
            g_uuid = _safe_uuid(game_id)
            t_uuid = _safe_uuid(trainer_id) if trainer_id else None
            i_uuid = _safe_uuid(institution_id) if institution_id else None

            # Get next version number
            latest_version = await conn.fetchval(
                "SELECT COALESCE(MAX(version), 0) FROM game_question_sets WHERE game_id = $1",
                g_uuid
            )
            new_version = latest_version + 1

            if activate_immediately:
                await conn.execute(
                    "UPDATE game_question_sets SET is_active = FALSE WHERE game_id = $1",
                    g_uuid
                )

            qset_row = await conn.fetchrow(
                """
                INSERT INTO game_question_sets (
                    game_id, trainer_user_id, institution_id, title, description,
                    version, is_active, total_questions
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                RETURNING *
                """,
                g_uuid, t_uuid, i_uuid, title, description, new_version, activate_immediately, len(questions)
            )
            qset_id = qset_row["id"]

            for q in questions:
                diff = q.get("difficulty", "INTERMEDIATE").upper()
                if diff not in ("BEGINNER", "INTERMEDIATE", "ADVANCED"):
                    diff = "INTERMEDIATE"

                await conn.execute(
                    """
                    INSERT INTO game_questions (
                        question_set_id, difficulty, question,
                        option_a, option_b, option_c, option_d, answer_index,
                        tag, eedi_parameter, weight, explanation, scenario, passage, lock_type
                    )
                    VALUES ($1, $2::game_difficulty_enum, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
                    """,
                    qset_id, diff, q["question"],
                    q["option_a"], q["option_b"], q["option_c"], q["option_d"],
                    int(q["answer_index"]), q.get("tag", "General"),
                    q["eedi_parameter"], Decimal(str(q.get("weight", 1.0))),
                    q.get("explanation"), q.get("scenario"), q.get("passage"), q.get("lock_type")
                )

            return dict(qset_row)

    @staticmethod
    async def create_game_assignment(
        game_id: UUID | str,
        question_set_id: UUID | str | None,
        trainer_id: UUID | str,
        institution_id: UUID | str,
        department_id: UUID | str | None,
        batch_id: UUID | str,
        deadline: Any | None = None,
        max_attempts: int = 3,
        notes: str | None = None,
        eedi_config: dict[str, Any] | None = None,
        start_date: Any | None = None,
        pass_score: float | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """Assign game to batch with duplicate active/scheduled assignment protection."""
        from datetime import datetime, timezone
        from app.core.errors import Conflict
        async with get_pg_connection() as conn:
            g_uuid = _safe_uuid(game_id)
            b_uuid = _safe_uuid(batch_id)
            t_uuid = _safe_uuid(trainer_id)

            # Use transaction-scoped advisory lock keyed on (game_id, batch_id) to prevent
            # concurrent overlapping assignments from racing past the overlap check.
            async with pg_transaction() as tx:
                await tx.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended($1::text || ':' || $2::text, 0))",
                    str(g_uuid),
                    str(b_uuid),
                )

                if start_date and deadline and deadline < start_date:
                    from app.core.errors import ValidationError
                    raise ValidationError("End date/deadline cannot be earlier than start date.")

                conflict = await tx.fetchrow(
                    """
                    SELECT ga.id, ga.status, ga.start_date, ga.deadline, b.name AS batch_name
                    FROM game_assignments ga
                    LEFT JOIN batches b ON b.id = ga.batch_id
                    WHERE ga.game_id = $1
                      AND ga.batch_id = $2
                      AND ga.status IN ('SCHEDULED', 'ACTIVE')
                      AND COALESCE(ga.start_date, '-infinity'::timestamptz) < COALESCE($4::timestamptz, 'infinity'::timestamptz)
                      AND COALESCE($3::timestamptz, '-infinity'::timestamptz) < COALESCE(ga.deadline, 'infinity'::timestamptz)
                    ORDER BY ga.created_at DESC
                    LIMIT 1
                    """,
                    g_uuid, b_uuid, start_date, deadline,
                )
                if conflict:
                    c_start = conflict["start_date"].strftime("%Y-%m-%d") if conflict["start_date"] else "open start"
                    c_end = conflict["deadline"].strftime("%Y-%m-%d") if conflict["deadline"] else "open end"
                    b_label = conflict["batch_name"] or str(b_uuid)[:8]
                    raise Conflict(
                        f"Overlapping {conflict['status']} assignment already exists for batch '{b_label}' "
                        f"({c_start} to {c_end}, id: {str(conflict['id'])[:8]}). Choose a non-overlapping timeline or end the existing assignment."
                    )

                qs_uuid = _safe_uuid(question_set_id) if question_set_id else None
                if not qs_uuid:
                    qs_uuid = await tx.fetchval(
                        "SELECT id FROM game_question_sets WHERE game_id = $1 AND is_active = TRUE ORDER BY version DESC LIMIT 1",
                        g_uuid
                    )

                resolved_status = (status or "").strip().upper()
                if resolved_status not in VALID_ASSIGNMENT_STATUSES:
                    if start_date and isinstance(start_date, datetime):
                        sd_cmp = start_date if start_date.tzinfo else start_date.replace(tzinfo=timezone.utc)
                        resolved_status = "SCHEDULED" if sd_cmp > datetime.now(timezone.utc) else "ACTIVE"
                    else:
                        resolved_status = "ACTIVE"

                row = await tx.fetchrow(
                    """
                    INSERT INTO game_assignments (
                        game_id, question_set_id, trainer_user_id, institution_id,
                        department_id, batch_id, start_date, deadline, max_attempts,
                        pass_score, notes, status, eedi_config
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13::jsonb)
                    RETURNING *
                    """,
                    g_uuid, qs_uuid, t_uuid, _safe_uuid(institution_id),
                    _safe_uuid(department_id) if department_id else None,
                    b_uuid, start_date, deadline, max_attempts,
                    Decimal(str(pass_score)) if pass_score is not None else None,
                    notes, resolved_status,
                    json.dumps(eedi_config or {})
                )
                return dict(row)

    @staticmethod
    async def get_participant_assignment(participant_id: UUID | str, game_id: UUID | str) -> dict[str, Any] | None:
        """Find active, started assignment for participant via deduplicated batch membership."""
        p_uuid = _safe_uuid(participant_id)
        g_uuid = _safe_uuid(game_id)
        if not p_uuid or not g_uuid:
            return None
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT ga.*
                FROM game_assignments ga
                WHERE ga.game_id = $2
                  AND ga.status = 'ACTIVE'
                  AND (ga.start_date IS NULL OR ga.start_date <= NOW())
                  AND (ga.deadline IS NULL OR ga.deadline > NOW())
                  AND ga.batch_id IN (
                      SELECT e.batch_id FROM enrollments e
                      WHERE e.participant_user_id = $1 AND e.batch_id IS NOT NULL
                        AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                      UNION
                      SELECT sp.batch_id FROM student_profiles sp
                      WHERE sp.user_id = $1 AND sp.batch_id IS NOT NULL
                  )
                ORDER BY ga.created_at DESC LIMIT 1
                """,
                p_uuid, g_uuid
            )
            return dict(row) if row else None

    @staticmethod
    async def create_attempt(
        game_id: UUID | str,
        question_set_id: UUID | str,
        participant_id: UUID | str,
        assignment_id: UUID | str | None = None,
        institution_id: UUID | str | None = None,
        department_id: UUID | str | None = None
    ) -> dict[str, Any]:
        """Create new attempt record."""
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO game_attempts (
                    game_id, question_set_id, participant_user_id, assignment_id,
                    institution_id, department_id, current_difficulty, highest_difficulty
                )
                VALUES ($1, $2, $3, $4, $5, $6, 'BEGINNER', 'BEGINNER')
                RETURNING *
                """,
                _safe_uuid(game_id), _safe_uuid(question_set_id), _safe_uuid(participant_id),
                _safe_uuid(assignment_id) if assignment_id else None,
                _safe_uuid(institution_id) if institution_id else None,
                _safe_uuid(department_id) if department_id else None
            )
            return dict(row)

    @staticmethod
    async def get_attempt(attempt_id: UUID | str) -> dict[str, Any] | None:
        """Fetch attempt by ID."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return None
        async with get_pg_connection() as conn:
            row = await conn.fetchrow("SELECT * FROM game_attempts WHERE id = $1", a_uuid)
            return dict(row) if row else None

    @staticmethod
    async def get_consumed_question_ids(attempt_id: UUID | str) -> set[UUID]:
        """Get set of question IDs already answered in this attempt to enforce NO-REPEAT."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return set()
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                "SELECT question_id FROM game_attempt_answers WHERE attempt_id = $1",
                a_uuid
            )
            return {r["question_id"] for r in rows}

    @staticmethod
    async def get_available_questions(
        question_set_id: UUID | str,
        difficulty: str,
        excluded_ids: set[UUID]
    ) -> list[dict[str, Any]]:
        """Fetch unconsumed questions for a question set and target difficulty."""
        qs_uuid = _safe_uuid(question_set_id)
        if not qs_uuid:
            return []
        async with get_pg_connection() as conn:
            if excluded_ids:
                rows = await conn.fetch(
                    """
                    SELECT * FROM game_questions
                    WHERE question_set_id = $1
                      AND difficulty = $2::game_difficulty_enum
                      AND id NOT IN (SELECT unnest($3::uuid[]))
                    ORDER BY created_at ASC
                    """,
                    qs_uuid, difficulty, list(excluded_ids)
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT * FROM game_questions
                    WHERE question_set_id = $1
                      AND difficulty = $2::game_difficulty_enum
                    ORDER BY created_at ASC
                    """,
                    qs_uuid, difficulty
                )
            return [dict(r) for r in rows]




    @staticmethod
    async def record_answer(
        attempt_id: UUID | str,
        question_id: UUID | str,
        selected_option: int,
        is_correct: bool,
        response_time_ms: int,
        difficulty: str,
        eedi_parameter: str,
        weight: float,
        earned_score: int
    ) -> dict[str, Any]:
        """Record an individual answered question in this attempt."""
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO game_attempt_answers (
                    attempt_id, question_id, selected_option, is_correct,
                    response_time_ms, difficulty_at_submission, eedi_parameter,
                    weight, earned_score
                )
                VALUES ($1, $2, $3, $4, $5, $6::game_difficulty_enum, $7, $8, $9)
                RETURNING *
                """,
                _safe_uuid(attempt_id), _safe_uuid(question_id), selected_option, is_correct,
                response_time_ms, difficulty, eedi_parameter, Decimal(str(weight)), earned_score
            )
            return dict(row)

    @staticmethod
    async def get_attempt_answers(attempt_id: UUID | str) -> list[dict[str, Any]]:
        """Get all answers for an attempt in submission order."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                """
                SELECT a.*, q.question, q.explanation, q.tag, q.answer_index
                FROM game_attempt_answers a
                JOIN game_questions q ON a.question_id = q.id
                WHERE a.attempt_id = $1
                ORDER BY a.created_at ASC
                """,
                a_uuid
            )
            return [dict(r) for r in rows]




    @staticmethod
    async def update_attempt_state(
        attempt_id: UUID | str,
        current_difficulty: str,
        highest_difficulty: str,
        raw_score: int,
        total_questions: int,
        correct_answers: int,
        lives_remaining: int
    ) -> None:
        """Update live running attempt stats."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return
        async with get_pg_connection() as conn:
            await conn.execute(
                """
                UPDATE game_attempts
                SET current_difficulty = $2::game_difficulty_enum,
                    highest_difficulty = $3::game_difficulty_enum,
                    raw_score = $4,
                    total_questions = $5,
                    correct_answers = $6,
                    lives_remaining = $7
                WHERE id = $1
                """,
                a_uuid, current_difficulty, highest_difficulty,
                raw_score, total_questions, correct_answers, lives_remaining
            )

    @staticmethod
    async def complete_attempt(
        attempt_id: UUID | str,
        status: str,
        raw_score: int,
        final_eedi: float,
        xp_earned: int,
        duration_seconds: int,
        performance_metrics: dict[str, Any]
    ) -> dict[str, Any]:
        """Finalize attempt with calculated EEDI, XP, and detailed metrics."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return {}
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                UPDATE game_attempts
                SET status = $2::game_attempt_status_enum,
                    raw_score = $3,
                    final_eedi = $4,
                    xp_earned = $5,
                    duration_seconds = $6,
                    performance_metrics = $7::jsonb,
                    completed_at = NOW()
                WHERE id = $1
                RETURNING *
                """,
                a_uuid, status, raw_score, Decimal(str(round(final_eedi, 2))),
                xp_earned, duration_seconds, json.dumps(performance_metrics)
            )
            return dict(row)

    @staticmethod
    async def get_participant_game_history(participant_id: UUID | str, limit: int = 20) -> list[dict[str, Any]]:
        """Get participant's previous game attempts."""
        p_uuid = _safe_uuid(participant_id)
        if not p_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                """
                SELECT ga.*, g.title as game_title, g.code as game_code, g.category
                FROM game_attempts ga
                JOIN games g ON ga.game_id = g.id
                WHERE ga.participant_user_id = $1
                ORDER BY ga.started_at DESC
                LIMIT $2
                """,
                p_uuid, limit
            )
            return [dict(r) for r in rows]




    @staticmethod
    async def get_game_analytics(
        game_id: UUID | str | None = None,
        institution_id: UUID | str | None = None,
        batch_id: UUID | str | None = None,
        allowed_batch_ids: list[UUID] | None = None,
        date_from: Any | None = None,
        date_to: Any | None = None,
        assignment_status: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate analytics across attempts with batch_trainers scope and true accuracy %."""
        g_uuid = _safe_uuid(game_id) if game_id else None
        i_uuid = _safe_uuid(institution_id) if institution_id else None
        b_uuid = _safe_uuid(batch_id) if batch_id else None

        async with get_pg_connection() as conn:
            if allowed_batch_ids is not None and len(allowed_batch_ids) == 0:
                return {
                    "totalPlays": 0, "completedAttempts": 0, "totalStudentsPlayed": 0,
                    "avgScore": 0.0, "avgAccuracy": 0.0, "completionRate": 0.0,
                    "weakSkills": [], "topScorers": [], "gameComparison": [],
                    "trends": [], "atRiskStudents": [], "totalAssignments": 0,
                    "total_attempts": 0, "completed_attempts": 0, "avg_score": 0.0,
                    "avg_eedi": 0.0, "avg_duration_sec": 0, "total_xp_awarded": 0,
                }

            where_clauses = ["1=1"]
            params: list[Any] = []
            if g_uuid:
                params.append(g_uuid)
                where_clauses.append(f"ga.game_id = ${len(params)}")
            if i_uuid:
                params.append(i_uuid)
                where_clauses.append(f"ga.institution_id = ${len(params)}")
            if b_uuid:
                params.append(b_uuid)
                bn = len(params)
                where_clauses.append(
                    f"""ga.participant_user_id IN (
                        SELECT e.participant_user_id FROM enrollments e
                         WHERE e.batch_id = ${bn} AND e.enrollment_status IN ('ACTIVE','PENDING')
                        UNION
                        SELECT sp.user_id FROM student_profiles sp WHERE sp.batch_id = ${bn}
                    )"""
                )
            elif allowed_batch_ids is not None:
                params.append(allowed_batch_ids)
                abn = len(params)
                where_clauses.append(
                    f"""ga.participant_user_id IN (
                        SELECT e.participant_user_id FROM enrollments e
                         WHERE e.batch_id = ANY(${abn}::uuid[]) AND e.enrollment_status IN ('ACTIVE','PENDING')
                        UNION
                        SELECT sp.user_id FROM student_profiles sp WHERE sp.batch_id = ANY(${abn}::uuid[])
                    )"""
                )
            if date_from:
                params.append(date_from)
                where_clauses.append(f"ga.started_at >= ${len(params)}")
            if date_to:
                params.append(date_to)
                where_clauses.append(f"ga.started_at <= ${len(params)}")

            where_sql = " AND ".join(where_clauses)

            row = await conn.fetchrow(
                f"""
                SELECT
                    COUNT(*) AS total_attempts,
                    COUNT(CASE WHEN ga.status = 'COMPLETED' THEN 1 END) AS completed_attempts,
                    COALESCE(AVG(ga.raw_score), 0) AS avg_score,
                    COALESCE(AVG(CASE WHEN ga.total_questions > 0 THEN (ga.correct_answers::numeric / ga.total_questions) * 100.0 END), 0) AS avg_accuracy,
                    COALESCE(AVG(ga.final_eedi), 0) AS avg_eedi,
                    COALESCE(AVG(ga.duration_seconds), 0) AS avg_duration_sec,
                    COALESCE(SUM(ga.xp_earned), 0) AS total_xp_awarded,
                    COUNT(DISTINCT ga.participant_user_id) AS total_students_played
                FROM game_attempts ga
                WHERE {where_sql}
                """,
                *params,
            )
            base = dict(row) if row else {}
            total_attempts = int(base.get("total_attempts") or 0)
            completed_attempts = int(base.get("completed_attempts") or 0)
            avg_score = round(float(base.get("avg_score") or 0), 1)
            avg_accuracy = round(float(base.get("avg_accuracy") or 0), 1)
            avg_eedi = round(float(base.get("avg_eedi") or 0), 1)
            avg_duration_sec = int(base.get("avg_duration_sec") or 0)
            total_xp = int(base.get("total_xp_awarded") or 0)
            total_students = int(base.get("total_students_played") or 0)
            completion_rate = round((completed_attempts / max(1, total_attempts)) * 100, 1) if total_attempts else 0.0

            # True accuracy % weak skills joined with evaluation_parameters.label
            ws_rows = await conn.fetch(
                f"""
                SELECT
                    gaa.eedi_parameter AS skill_code,
                    COALESCE(ep.label, gaa.eedi_parameter, 'General') AS skill_label,
                    ROUND(AVG(CASE WHEN gaa.is_correct THEN 100.0 ELSE 0.0 END)::numeric, 1) AS accuracy_pct,
                    COUNT(*) AS answer_count,
                    COUNT(DISTINCT ga.participant_user_id) AS student_count
                FROM game_attempt_answers gaa
                JOIN game_attempts ga ON gaa.attempt_id = ga.id
                LEFT JOIN evaluation_parameters ep ON ep.code = gaa.eedi_parameter
                WHERE {where_sql}
                GROUP BY gaa.eedi_parameter, ep.label
                ORDER BY accuracy_pct ASC, answer_count DESC
                LIMIT 8
                """,
                *params,
            )
            weak_skills = [
                {
                    "skill": r["skill_label"] or r["skill_code"] or "General",
                    "skillCode": r["skill_code"] or "GEN",
                    "avgScore": float(r["accuracy_pct"] or 0),
                    "accuracyPct": float(r["accuracy_pct"] or 0),
                    "answerCount": int(r["answer_count"] or 0),
                    "studentCount": int(r["student_count"] or 0),
                }
                for r in ws_rows
            ]

            # Top scorers
            ts_rows = await conn.fetch(
                f"""
                SELECT
                    ga.participant_user_id AS student_id,
                    COALESCE(u.name, 'Participant') AS student_name,
                    ga.raw_score AS score,
                    g.title AS game_title
                FROM game_attempts ga
                JOIN games g ON ga.game_id = g.id
                LEFT JOIN users u ON ga.participant_user_id = u.id
                WHERE ga.status = 'COMPLETED' AND {where_sql}
                ORDER BY ga.raw_score DESC, ga.completed_at DESC
                LIMIT 5
                """,
                *params,
            )
            top_scorers = [
                {
                    "studentId": str(r["student_id"]),
                    "studentName": r["student_name"],
                    "score": int(r["score"] or 0),
                    "gameTitle": r["game_title"],
                }
                for r in ts_rows
            ]

            # Game comparison (strictly respecting assignment_id scope for assigned stats)
            a_where = ["1=1"]
            a_params: list[Any] = []
            if b_uuid:
                a_params.append(b_uuid)
                a_where.append(f"asgn.batch_id = ${len(a_params)}")
            elif allowed_batch_ids is not None:
                a_params.append(allowed_batch_ids)
                a_where.append(f"asgn.batch_id = ANY(${len(a_params)}::uuid[])")
            if g_uuid:
                a_params.append(g_uuid)
                a_where.append(f"asgn.game_id = ${len(a_params)}")
            if assignment_status and assignment_status.upper() in VALID_ASSIGNMENT_STATUSES:
                a_params.append(assignment_status.upper())
                a_where.append(f"asgn.status = ${len(a_params)}")

            asgn_rows = await conn.fetch(
                f"""
                SELECT
                    asgn.id, g.title AS game_title, b.name AS batch_name, asgn.status,
                    (SELECT COUNT(DISTINCT uid) FROM (
                        SELECT e.participant_user_id AS uid FROM enrollments e WHERE e.batch_id = asgn.batch_id AND e.enrollment_status IN ('ACTIVE','PENDING')
                        UNION
                        SELECT sp.user_id AS uid FROM student_profiles sp WHERE sp.batch_id = asgn.batch_id
                    ) r JOIN users u ON u.id = r.uid AND u.deleted_at IS NULL) AS total_students,
                    (SELECT COUNT(DISTINCT att.participant_user_id) FROM game_attempts att WHERE att.assignment_id = asgn.id) AS played_students,
                    (SELECT ROUND(AVG(CASE WHEN att.total_questions > 0 THEN (att.correct_answers::numeric / att.total_questions)*100.0 END)::numeric, 1)
                       FROM game_attempts att WHERE att.assignment_id = asgn.id AND att.status IN ('COMPLETED','TIMED_OUT')) AS avg_accuracy
                FROM game_assignments asgn
                JOIN games g ON g.id = asgn.game_id
                LEFT JOIN batches b ON b.id = asgn.batch_id
                WHERE {' AND '.join(a_where)}
                ORDER BY asgn.created_at DESC
                LIMIT 10
                """,
                *a_params,
            )
            game_comparison = [
                {
                    "assignmentId": str(r["id"]),
                    "gameTitle": r["game_title"],
                    "batchName": r["batch_name"] or "Batch",
                    "status": r["status"],
                    "totalStudents": int(r["total_students"] or 0),
                    "playedStudents": int(r["played_students"] or 0),
                    "notPlayedStudents": max(0, int(r["total_students"] or 0) - int(r["played_students"] or 0)),
                    "avgAccuracy": float(r["avg_accuracy"]) if r["avg_accuracy"] is not None else None,
                }
                for r in asgn_rows
            ]

            # Weekly performance & EEDI trend
            tr_rows = await conn.fetch(
                f"""
                SELECT
                    DATE_TRUNC('week', ga.started_at)::date AS week_start,
                    COUNT(*) AS attempts,
                    ROUND(AVG(CASE WHEN ga.total_questions > 0 THEN (ga.correct_answers::numeric / ga.total_questions)*100.0 END)::numeric, 1) AS avg_accuracy,
                    ROUND(AVG(ga.final_eedi)::numeric, 1) AS avg_eedi
                FROM game_attempts ga
                WHERE ga.status IN ('COMPLETED', 'TIMED_OUT') AND {where_sql}
                GROUP BY 1
                ORDER BY 1 ASC
                LIMIT 12
                """,
                *params,
            )
            trends = [
                {
                    "week": r["week_start"].isoformat(),
                    "attempts": int(r["attempts"] or 0),
                    "avgAccuracy": float(r["avg_accuracy"] or 0),
                    "avgEedi": float(r["avg_eedi"] or 0),
                }
                for r in tr_rows
            ]

            # Students needing attention (low accuracy < 50% on finalized attempts)
            ar_rows = await conn.fetch(
                f"""
                SELECT
                    ga.participant_user_id AS student_id,
                    COALESCE(u.name, 'Participant') AS student_name,
                    COALESCE(sp.roll_number, '') AS roll_number,
                    COUNT(*) AS attempts,
                    ROUND(AVG(CASE WHEN ga.total_questions > 0 THEN (ga.correct_answers::numeric / ga.total_questions)*100.0 END)::numeric, 1) AS avg_accuracy,
                    ROUND(AVG(ga.final_eedi)::numeric, 1) AS avg_eedi
                FROM game_attempts ga
                JOIN users u ON u.id = ga.participant_user_id AND u.deleted_at IS NULL
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                WHERE ga.status IN ('COMPLETED', 'TIMED_OUT') AND ga.total_questions > 0 AND {where_sql}
                GROUP BY ga.participant_user_id, u.name, sp.roll_number
                HAVING AVG((ga.correct_answers::numeric / ga.total_questions)*100.0) < 50.0
                ORDER BY avg_accuracy ASC
                LIMIT 10
                """,
                *params,
            )
            at_risk_students = [
                {
                    "studentId": str(r["student_id"]),
                    "studentName": r["student_name"],
                    "rollNumber": r["roll_number"],
                    "attempts": int(r["attempts"] or 0),
                    "avgAccuracy": float(r["avg_accuracy"] or 0),
                    "avgEedi": float(r["avg_eedi"]) if r["avg_eedi"] is not None else None,
                }
                for r in ar_rows
            ]

            return {
                "totalPlays": total_attempts,
                "completedAttempts": completed_attempts,
                "totalStudentsPlayed": total_students,
                "avgScore": avg_score,
                "avgAccuracy": avg_accuracy,
                "completionRate": completion_rate,
                "weakSkills": weak_skills,
                "topScorers": top_scorers,
                "gameComparison": game_comparison,
                "trends": trends,
                "atRiskStudents": at_risk_students,
                "totalAssignments": len(game_comparison),
                # Snake_case compatibility
                "total_attempts": total_attempts,
                "completed_attempts": completed_attempts,
                "avg_score": avg_score,
                "avg_eedi": avg_eedi,
                "avg_duration_sec": avg_duration_sec,
                "total_xp_awarded": total_xp,
            }

    @staticmethod
    async def record_event(
        attempt_id: UUID | str,
        event_type: str,
        payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Persist a validated gameplay event into game_events."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return {}
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO game_events (attempt_id, event_type, payload)
                VALUES ($1, $2, $3::jsonb)
                RETURNING *
                """,
                a_uuid, event_type, json.dumps(payload or {})
            )
            return dict(row) if row else {}

    @staticmethod
    async def get_attempt_events(attempt_id: UUID | str) -> list[dict[str, Any]]:
        """Fetch all events logged for an attempt in chronological order."""
        a_uuid = _safe_uuid(attempt_id)
        if not a_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                """
                SELECT * FROM game_events
                WHERE attempt_id = $1
                ORDER BY created_at ASC
                """,
                a_uuid
            )
            return [dict(r) for r in rows]

    # =========================================================================
    # GAME MANAGEMENT SYSTEM: AUTHORIZATION, ASSIGNMENTS, ROSTER, FEEDBACK
    # =========================================================================


    # =========================================================================
    # GAME MANAGEMENT SYSTEM: AUTHORIZATION, ASSIGNMENTS, ROSTER, FEEDBACK
    # =========================================================================

    @staticmethod
    async def get_authorized_batch_ids(trainer_user_id: UUID | str, is_super_admin: bool = False) -> list[UUID] | None:
        """Return active batch IDs for a trainer (or None for Super Admin = unrestricted)."""
        if is_super_admin:
            return None
        t_uuid = _safe_uuid(trainer_user_id)
        if not t_uuid:
            return []
        async with get_pg_connection() as conn:
            rows = await conn.fetch(
                """
                SELECT DISTINCT bt.batch_id
                FROM batch_trainers bt
                JOIN batches b ON b.id = bt.batch_id AND b.deleted_at IS NULL
                WHERE bt.trainer_user_id = $1
                  AND (bt.status IS NULL OR bt.status = 'ACTIVE')
                  AND (bt.start_date IS NULL OR bt.start_date <= CURRENT_DATE)
                  AND (bt.end_date IS NULL OR bt.end_date >= CURRENT_DATE)
                """,
                t_uuid,
            )
            return [r["batch_id"] for r in rows if r["batch_id"] is not None]

    @staticmethod
    async def check_trainer_batch_access(conn: Any, trainer_user_id: UUID | str, batch_id: UUID | str | None, is_super_admin: bool = False) -> bool:
        """Strict batch_trainers authorization check."""
        if is_super_admin:
            return True
        t_uuid = _safe_uuid(trainer_user_id)
        b_uuid = _safe_uuid(batch_id)
        if not t_uuid or not b_uuid:
            return False
        ok = await conn.fetchval(
            """
            SELECT 1 FROM batch_trainers
            WHERE batch_id = $1 AND trainer_user_id = $2
              AND (status IS NULL OR status = 'ACTIVE')
              AND (start_date IS NULL OR start_date <= CURRENT_DATE)
              AND (end_date IS NULL OR end_date >= CURRENT_DATE)
            LIMIT 1
            """,
            b_uuid,
            t_uuid,
        )
        return bool(ok)

    @staticmethod
    async def _fetch_assignment_row(conn: Any, assignment_id: UUID | str) -> dict[str, Any] | None:
        a_uuid = _safe_uuid(assignment_id)
        if not a_uuid:
            return None
        row = await conn.fetchrow(
            """
            SELECT ga.*,
                   g.code AS game_code, g.title AS game_title, g.description AS game_description,
                   g.category AS game_category, g.duration_minutes, g.xp_reward,
                   g.supported_parameters,
                   b.name AS batch_name, b.code AS batch_code,
                   qs.version AS question_set_version, qs.title AS question_set_title,
                   qs.total_questions AS question_set_total_questions,
                   u.name AS trainer_name
            FROM game_assignments ga
            JOIN games g ON g.id = ga.game_id
            LEFT JOIN batches b ON b.id = ga.batch_id
            LEFT JOIN game_question_sets qs ON qs.id = ga.question_set_id
            LEFT JOIN users u ON u.id = ga.trainer_user_id
            WHERE ga.id = $1
            """,
            a_uuid,
        )
        return dict(row) if row else None

    @staticmethod
    def _serialize_assignment_header(r: dict[str, Any]) -> dict[str, Any]:
        eff_pass = _effective_pass_score(r)
        return {
            "id": str(r["id"]),
            "gameId": str(r["game_id"]),
            "gameCode": r.get("game_code"),
            "gameTitle": r.get("game_title"),
            "gameDescription": r.get("game_description") or "",
            "gameCategory": r.get("game_category") or "General",
            "durationMinutes": r.get("duration_minutes") or 10,
            "xpReward": r.get("xp_reward") or 100,
            "supportedParameters": r.get("supported_parameters") or [],
            "batchId": str(r["batch_id"]) if r.get("batch_id") else None,
            "batchName": r.get("batch_name") or "Unassigned",
            "batchCode": r.get("batch_code") or "",
            "trainerUserId": str(r["trainer_user_id"]),
            "trainerName": r.get("trainer_name"),
            "questionSetId": str(r["question_set_id"]) if r.get("question_set_id") else None,
            "questionSetVersion": r.get("question_set_version"),
            "questionSetTitle": r.get("question_set_title"),
            "questionSetTotalQuestions": int(r.get("question_set_total_questions") or 0),
            "status": r["status"],
            "startDate": r["start_date"].isoformat() if r.get("start_date") else None,
            "deadline": r["deadline"].isoformat() if r.get("deadline") else None,
            "endedAt": r["ended_at"].isoformat() if r.get("ended_at") else None,
            "maxAttempts": int(r["max_attempts"]),
            "passScore": eff_pass,
            "notes": r.get("notes"),
            "createdAt": r["created_at"].isoformat() if r.get("created_at") else None,
            "updatedAt": r["updated_at"].isoformat() if r.get("updated_at") else None,
        }

    @staticmethod
    async def list_assignments(
        *,
        allowed_batch_ids: list[UUID] | None,
        batch_id: UUID | str | None = None,
        game_id: UUID | str | None = None,
        game_name: str | None = None,
        batch_name: str | None = None,
        status: str | None = None,
        search: str | None = None,
        start_from: Any | None = None,
        start_to: Any | None = None,
        end_from: Any | None = None,
        end_to: Any | None = None,
        created_from: Any | None = None,
        created_to: Any | None = None,
        participation: str | None = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        """List independent game assignments with full combined server-side filters, sort, and pagination."""
        if allowed_batch_ids is not None and len(allowed_batch_ids) == 0:
            return {"items": [], "total": 0, "page": page, "pageSize": page_size}

        where = ["1=1"]
        params: list[Any] = []
        if allowed_batch_ids is not None:
            params.append(allowed_batch_ids)
            where.append(f"ga.batch_id = ANY(${len(params)}::uuid[])")
        if batch_id:
            b_uuid = _safe_uuid(batch_id)
            if b_uuid:
                params.append(b_uuid)
                where.append(f"ga.batch_id = ${len(params)}")
        if game_id:
            g_uuid = _safe_uuid(game_id)
            if g_uuid:
                params.append(g_uuid)
                where.append(f"ga.game_id = ${len(params)}")
            else:
                params.append(str(game_id))
                where.append(f"g.code = ${len(params)}")
        if game_name and game_name.strip():
            params.append(f"%{game_name.strip()}%")
            where.append(f"(g.title ILIKE ${len(params)} OR g.code ILIKE ${len(params)})")
        if batch_name and batch_name.strip():
            params.append(f"%{batch_name.strip()}%")
            where.append(f"(b.name ILIKE ${len(params)} OR b.code ILIKE ${len(params)})")
        if status and status.upper() in VALID_ASSIGNMENT_STATUSES:
            params.append(status.upper())
            where.append(f"ga.status = ${len(params)}")
        if search and search.strip():
            params.append(f"%{search.strip()}%")
            sn = len(params)
            where.append(f"(g.title ILIKE ${sn} OR g.code ILIKE ${sn} OR b.name ILIKE ${sn} OR b.code ILIKE ${sn})")
        if start_from:
            params.append(start_from)
            where.append(f"ga.start_date >= ${len(params)}")
        if start_to:
            params.append(start_to)
            where.append(f"ga.start_date <= ${len(params)}")
        if end_from:
            params.append(end_from)
            where.append(f"ga.deadline >= ${len(params)}")
        if end_to:
            params.append(end_to)
            where.append(f"ga.deadline <= ${len(params)}")
        if created_from:
            params.append(created_from)
            where.append(f"ga.created_at >= ${len(params)}")
        if created_to:
            params.append(created_to)
            where.append(f"ga.created_at <= ${len(params)}")

        where_sql = " AND ".join(where)
        part_filter = (participation or "all").strip().lower()
        having_sql = ""
        if part_filter == "not_started":
            having_sql = "WHERE played_students = 0"
        elif part_filter == "in_progress":
            having_sql = "WHERE played_students > 0 AND played_students < total_students"
        elif part_filter == "completed":
            having_sql = "WHERE total_students > 0 AND played_students >= total_students"

        sort_map = {
            "created_at": "created_at",
            "game_title": "game_title",
            "batch_name": "batch_name",
            "start_date": "start_date",
            "deadline": "deadline",
            "status": "status",
            "participation_rate": "participation_rate",
        }
        sort_col = sort_map.get(sort_by, "created_at")
        sort_ord = "ASC" if sort_dir.lower() == "asc" else "DESC"
        offset = max(0, (page - 1) * page_size)

        cte_sql = f"""
            WITH enriched AS (
                SELECT ga.*,
                       g.code AS game_code, g.title AS game_title, g.description AS game_description,
                       g.category AS game_category, g.duration_minutes, g.xp_reward,
                       g.supported_parameters,
                       b.name AS batch_name, b.code AS batch_code,
                       qs.version AS question_set_version, qs.title AS question_set_title,
                       qs.total_questions AS question_set_total_questions,
                       u.name AS trainer_name,
                       (SELECT COUNT(DISTINCT uid) FROM (
                           SELECT e.participant_user_id AS uid FROM enrollments e
                            WHERE e.batch_id = ga.batch_id AND e.enrollment_status IN ('ACTIVE','PENDING')
                           UNION
                           SELECT sp.user_id AS uid FROM student_profiles sp WHERE sp.batch_id = ga.batch_id
                       ) r JOIN users usr ON usr.id = r.uid AND usr.deleted_at IS NULL) AS total_students,
                       (SELECT COUNT(DISTINCT att.participant_user_id)
                          FROM game_attempts att WHERE att.assignment_id = ga.id) AS played_students,
                       (SELECT COUNT(*) FROM game_attempts att WHERE att.assignment_id = ga.id) AS total_attempts,
                       (SELECT COUNT(*) FROM game_attempts att WHERE att.assignment_id = ga.id AND att.status = 'IN_PROGRESS') AS in_progress_count,
                       (SELECT COUNT(*) FROM game_feedback gf WHERE gf.assignment_id = ga.id) AS feedback_count
                FROM game_assignments ga
                JOIN games g ON g.id = ga.game_id
                LEFT JOIN batches b ON b.id = ga.batch_id
                LEFT JOIN game_question_sets qs ON qs.id = ga.question_set_id
                LEFT JOIN users u ON u.id = ga.trainer_user_id
                WHERE {where_sql}
            ),
            scored AS (
                SELECT *,
                       CASE WHEN total_students > 0
                            THEN ROUND((played_students::numeric / total_students) * 100.0, 1)
                            ELSE 0.0 END AS participation_rate
                FROM enriched
            )
        """

        async with get_pg_connection() as conn:
            total = await conn.fetchval(
                f"{cte_sql} SELECT COUNT(*) FROM scored {having_sql}",
                *params,
            ) or 0

            params.extend([page_size, offset])
            rows = await conn.fetch(
                f"""
                {cte_sql}
                SELECT * FROM scored
                {having_sql}
                ORDER BY {sort_col} {sort_ord} NULLS LAST, created_at DESC
                LIMIT ${len(params) - 1} OFFSET ${len(params)}
                """,
                *params,
            )

            items = []
            for r in rows:
                d = dict(r)
                item = GameRepository._serialize_assignment_header(d)
                tot_s = int(d.get("total_students") or 0)
                ply_s = int(d.get("played_students") or 0)
                item.update({
                    "totalStudents": tot_s,
                    "playedStudents": ply_s,
                    "notPlayedStudents": max(0, tot_s - ply_s),
                    "participationRate": float(d.get("participation_rate") or 0.0),
                    "totalAttempts": int(d.get("total_attempts") or 0),
                    "inProgressCount": int(d.get("in_progress_count") or 0),
                    "feedbackCount": int(d.get("feedback_count") or 0),
                })
                items.append(item)

            return {"items": items, "total": int(total), "page": page, "pageSize": page_size}

    @staticmethod
    async def get_assignment_participants(
        *,
        assignment_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
        include_unassigned: bool = False,
        search: str | None = None,
        filter_status: str | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Deduplicated batch roster LEFT JOIN assignment attempts. Unplayed students keep NULL scores/dates."""
        from app.core.errors import NotFound, ScopeForbidden
        async with get_pg_connection() as conn:
            asgn = await GameRepository._fetch_assignment_row(conn, assignment_id)
            if not asgn:
                raise NotFound("Game assignment not found.")
            if not await GameRepository.check_trainer_batch_access(conn, trainer_user_id, asgn["batch_id"], is_super_admin):
                raise ScopeForbidden("You are not authorized to access this game assignment.")

            eff_pass = _effective_pass_score(asgn)
            a_uuid = asgn["id"]
            g_uuid = asgn["game_id"]
            b_uuid = asgn["batch_id"]

            # Strict assignment_id match by default (never silently include unassigned legacy attempts)
            att_match = (
                "ga.assignment_id = $2"
                if not include_unassigned
                else "(ga.assignment_id = $2 OR (ga.assignment_id IS NULL AND ga.game_id = $3))"
            )
            q_params: list[Any] = [b_uuid, a_uuid] if not include_unassigned else [b_uuid, a_uuid, g_uuid]

            rows = await conn.fetch(
                f"""
                WITH {_DEDUP_BATCH_ROSTER_CTE},
                scoped_attempts AS (
                    SELECT ga.*
                    FROM game_attempts ga
                    WHERE {att_match}
                ),
                per_student AS (
                    SELECT
                        br.user_id, br.name, br.email, br.roll_number,
                        COUNT(sa.id) AS total_attempts,
                        COUNT(sa.id) FILTER (WHERE sa.status IN ('COMPLETED', 'TIMED_OUT')) AS finalized_attempts,
                        COUNT(sa.id) FILTER (WHERE sa.status = 'IN_PROGRESS') AS in_progress_attempts,
                        MIN(sa.started_at) AS first_played_at,
                        MAX(sa.started_at) AS last_played_at,
                        MAX(sa.raw_score) FILTER (WHERE sa.status IN ('COMPLETED', 'TIMED_OUT')) AS best_raw_score,
                        MAX(CASE WHEN sa.status IN ('COMPLETED','TIMED_OUT') AND sa.total_questions > 0
                                 THEN (sa.correct_answers::numeric / sa.total_questions) * 100.0 END) AS best_accuracy,
                        (ARRAY_AGG(sa.raw_score ORDER BY sa.started_at DESC)
                            FILTER (WHERE sa.status IN ('COMPLETED','TIMED_OUT')))[1] AS latest_raw_score,
                        (ARRAY_AGG(CASE WHEN sa.total_questions > 0
                                        THEN (sa.correct_answers::numeric / sa.total_questions) * 100.0 END
                                   ORDER BY sa.started_at DESC)
                            FILTER (WHERE sa.status IN ('COMPLETED','TIMED_OUT')))[1] AS latest_accuracy,
                        MAX(sa.final_eedi) FILTER (WHERE sa.status IN ('COMPLETED','TIMED_OUT')) AS best_eedi,
                        (ARRAY_AGG(sa.final_eedi ORDER BY sa.started_at DESC)
                            FILTER (WHERE sa.status IN ('COMPLETED','TIMED_OUT')))[1] AS latest_eedi
                    FROM batch_roster br
                    LEFT JOIN scoped_attempts sa ON sa.participant_user_id = br.user_id
                    GROUP BY br.user_id, br.name, br.email, br.roll_number
                )
                SELECT * FROM per_student
                ORDER BY name ASC
                """,
                *q_params,
            )

            all_items: list[dict[str, Any]] = []
            for r in rows:
                tot_att = int(r["total_attempts"] or 0)
                fin_att = int(r["finalized_attempts"] or 0)
                inp_att = int(r["in_progress_attempts"] or 0)
                best_acc = round(float(r["best_accuracy"]), 2) if r["best_accuracy"] is not None else None
                latest_acc = round(float(r["latest_accuracy"]), 2) if r["latest_accuracy"] is not None else None
                best_eedi = round(float(r["best_eedi"]), 2) if r["best_eedi"] is not None else None
                latest_eedi = round(float(r["latest_eedi"]), 2) if r["latest_eedi"] is not None else None

                if tot_att == 0:
                    play_status = "NOT_PLAYED"
                elif fin_att == 0 and inp_att > 0:
                    play_status = "IN_PROGRESS"
                elif fin_att == 0:
                    play_status = "ABANDONED"
                else:
                    play_status = "PLAYED"

                # Never retroactively classify historical assignments without explicit pass_score
                if fin_att == 0 or eff_pass is None or best_acc is None:
                    pass_fail = None
                else:
                    pass_fail = "PASSED" if best_acc >= eff_pass else "FAILED"

                eedi_status = "EVALUATED" if best_eedi is not None else ("PENDING" if fin_att > 0 else None)

                all_items.append({
                    "studentId": str(r["user_id"]),
                    "studentName": r["name"],
                    "email": r["email"],
                    "rollNumber": r["roll_number"] or "",
                    "batchName": asgn.get("batch_name") or "",
                    "gameTitle": asgn.get("game_title") or "",
                    "playStatus": play_status,
                    "totalAttempts": tot_att,
                    "finalizedAttempts": fin_att,
                    "inProgressAttempts": inp_att,
                    "firstPlayedAt": r["first_played_at"].isoformat() if r["first_played_at"] else None,
                    "lastPlayedAt": r["last_played_at"].isoformat() if r["last_played_at"] else None,
                    "bestScore": int(r["best_raw_score"]) if r["best_raw_score"] is not None else None,
                    "latestScore": int(r["latest_raw_score"]) if r["latest_raw_score"] is not None else None,
                    "bestAccuracy": best_acc,
                    "latestAccuracy": latest_acc,
                    "passFail": pass_fail,
                    "eediStatus": eedi_status,
                    "eediScore": best_eedi,
                    "latestEediScore": latest_eedi,
                })

            # Apply search & filters
            filtered = all_items
            if search and search.strip():
                needle = search.strip().lower()
                filtered = [
                    it for it in filtered
                    if needle in (it["studentName"] or "").lower()
                    or needle in (it["rollNumber"] or "").lower()
                    or needle in (it["email"] or "").lower()
                ]
            fs = (filter_status or "all").strip().lower()
            if fs == "played":
                filtered = [it for it in filtered if it["playStatus"] == "PLAYED"]
            elif fs == "not_played":
                filtered = [it for it in filtered if it["playStatus"] == "NOT_PLAYED"]
            elif fs == "in_progress":
                filtered = [it for it in filtered if it["playStatus"] == "IN_PROGRESS"]
            elif fs == "passed":
                filtered = [it for it in filtered if it["passFail"] == "PASSED"]
            elif fs == "failed":
                filtered = [it for it in filtered if it["passFail"] == "FAILED"]
            elif fs == "multiple_attempts":
                filtered = [it for it in filtered if it["totalAttempts"] > 1]

            # Safe sorting (NULLs always last)
            key_map = {
                "name": lambda x: (x["studentName"] or "").lower(),
                "attempts": lambda x: x["totalAttempts"],
                "best_score": lambda x: x["bestScore"],
                "best_accuracy": lambda x: x["bestAccuracy"],
                "latest_score": lambda x: x["latestScore"],
                "eedi": lambda x: x["eediScore"],
                "last_played": lambda x: x["lastPlayedAt"],
            }
            sort_fn = key_map.get(sort_by, key_map["name"])
            reverse = sort_dir.lower() == "desc"
            non_null = [x for x in filtered if sort_fn(x) is not None]
            nulls = [x for x in filtered if sort_fn(x) is None]
            non_null.sort(key=sort_fn, reverse=reverse)
            sorted_items = non_null + nulls

            total_filtered = len(sorted_items)
            if page_size > 0:
                start = max(0, (page - 1) * page_size)
                page_items = sorted_items[start : start + page_size]
            else:
                page_items = sorted_items

            return {
                "assignment": GameRepository._serialize_assignment_header(asgn),
                "includeUnassigned": include_unassigned,
                "items": page_items,
                "total": total_filtered,
                "totalBatchStudents": len(all_items),
                "page": page,
                "pageSize": page_size,
                "_allItems": all_items,
            }

    @staticmethod
    async def get_assignment_detail(
        assignment_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
        include_unassigned: bool = False,
    ) -> dict[str, Any]:
        """Comprehensive read-only overview KPIs for a single game assignment."""
        roster_data = await GameRepository.get_assignment_participants(
            assignment_id=assignment_id,
            trainer_user_id=trainer_user_id,
            is_super_admin=is_super_admin,
            include_unassigned=include_unassigned,
            page=1,
            page_size=0,
        )
        all_items = roster_data.pop("_allItems")
        asgn = roster_data["assignment"]
        total_students = len(all_items)
        played = sum(1 for x in all_items if x["playStatus"] == "PLAYED")
        not_played = sum(1 for x in all_items if x["playStatus"] == "NOT_PLAYED")
        in_progress_students = sum(1 for x in all_items if x["playStatus"] == "IN_PROGRESS")
        total_attempts = sum(x["totalAttempts"] for x in all_items)
        passed = sum(1 for x in all_items if x["passFail"] == "PASSED")
        failed = sum(1 for x in all_items if x["passFail"] == "FAILED")
        best_accs = [x["bestAccuracy"] for x in all_items if x["bestAccuracy"] is not None]
        best_scores = [x["bestScore"] for x in all_items if x["bestScore"] is not None]
        eedi_vals = [x["eediScore"] for x in all_items if x["eediScore"] is not None]
        classified_total = passed + failed

        async with get_pg_connection() as conn:
            a_uuid = _safe_uuid(assignment_id)
            in_prog_sessions = await conn.fetchval(
                "SELECT COUNT(*) FROM game_attempts WHERE assignment_id = $1 AND status = 'IN_PROGRESS'",
                a_uuid,
            ) or 0
            fb_stats = await conn.fetchrow(
                """
                SELECT COUNT(*) AS cnt,
                       ROUND(AVG(overall_rating)::numeric, 2) AS avg_overall,
                       ROUND(AVG(question_quality_rating)::numeric, 2) AS avg_quality
                FROM game_feedback WHERE assignment_id = $1
                """,
                a_uuid,
            )
            diff_rows = await conn.fetch(
                """
                SELECT highest_difficulty::text AS diff, COUNT(*) AS cnt
                FROM game_attempts WHERE assignment_id = $1
                GROUP BY highest_difficulty
                """,
                a_uuid,
            )
            weak_rows = await conn.fetch(
                """
                SELECT gaa.eedi_parameter AS skill_code,
                       COALESCE(ep.label, gaa.eedi_parameter) AS skill_label,
                       ROUND(AVG(CASE WHEN gaa.is_correct THEN 100.0 ELSE 0.0 END)::numeric, 1) AS accuracy_pct,
                       COUNT(*) AS answer_count
                FROM game_attempt_answers gaa
                JOIN game_attempts ga ON ga.id = gaa.attempt_id
                LEFT JOIN evaluation_parameters ep ON ep.code = gaa.eedi_parameter
                WHERE ga.assignment_id = $1
                GROUP BY gaa.eedi_parameter, ep.label
                ORDER BY accuracy_pct ASC
                LIMIT 5
                """,
                a_uuid,
            )

        return {
            "assignment": asgn,
            "includeUnassigned": include_unassigned,
            "stats": {
                "totalStudents": total_students,
                "playedStudents": played,
                "notPlayedStudents": not_played,
                "inProgressStudents": in_progress_students,
                "inProgressSessions": int(in_prog_sessions),
                "participationRate": round((played / total_students) * 100.0, 1) if total_students > 0 else 0.0,
                "totalAttempts": total_attempts,
                "passScoreConfigured": asgn["passScore"] is not None,
                "passScore": asgn["passScore"],
                "passCount": passed if asgn["passScore"] is not None else None,
                "failCount": failed if asgn["passScore"] is not None else None,
                "passRatio": round((passed / classified_total) * 100.0, 1) if (asgn["passScore"] is not None and classified_total > 0) else None,
                "failRatio": round((failed / classified_total) * 100.0, 1) if (asgn["passScore"] is not None and classified_total > 0) else None,
                "avgBestScore": round(sum(best_scores) / len(best_scores), 1) if best_scores else None,
                "avgBestAccuracy": round(sum(best_accs) / len(best_accs), 1) if best_accs else None,
                "avgEedi": round(sum(eedi_vals) / len(eedi_vals), 2) if eedi_vals else None,
                "eediEvaluatedCount": len(eedi_vals),
                "feedbackCount": int(fb_stats["cnt"] or 0) if fb_stats else 0,
                "avgOverallRating": float(fb_stats["avg_overall"]) if (fb_stats and fb_stats["avg_overall"] is not None) else None,
                "avgQualityRating": float(fb_stats["avg_quality"]) if (fb_stats and fb_stats["avg_quality"] is not None) else None,
            },
            "difficultyBreakdown": {r["diff"]: int(r["cnt"]) for r in diff_rows},
            "weakSkills": [
                {
                    "skillCode": r["skill_code"],
                    "skill": r["skill_label"],
                    "accuracyPct": float(r["accuracy_pct"] or 0),
                    "answerCount": int(r["answer_count"] or 0),
                }
                for r in weak_rows
            ],
        }

    @staticmethod
    async def update_assignment(
        assignment_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
        *,
        start_date: Any = ...,
        deadline: Any = ...,
        max_attempts: int | None = None,
        pass_score: Any = ...,
        notes: Any = ...,
        question_set_id: UUID | str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """Update assignment metadata, status transition, or question_set_id (future attempts only)."""
        from app.core.errors import NotFound, ScopeForbidden, ValidationError
        async with get_pg_connection() as conn:
            asgn = await GameRepository._fetch_assignment_row(conn, assignment_id)
            if not asgn:
                raise NotFound("Game assignment not found.")
            if not await GameRepository.check_trainer_batch_access(conn, trainer_user_id, asgn["batch_id"], is_super_admin):
                raise ScopeForbidden("You are not authorized to modify this game assignment.")

            current_status = str(asgn["status"]).upper()
            new_status = current_status
            if status is not None:
                cand = status.strip().upper()
                if cand not in VALID_ASSIGNMENT_STATUSES:
                    raise ValidationError(f"Invalid status '{status}'. Allowed: {', '.join(sorted(VALID_ASSIGNMENT_STATUSES))}.")
                if cand != current_status and cand not in VALID_STATUS_TRANSITIONS.get(current_status, set()):
                    raise ValidationError(f"Invalid status transition from '{current_status}' to '{cand}'.")
                new_status = cand

            new_start = asgn["start_date"] if start_date is ... else start_date
            new_deadline = asgn["deadline"] if deadline is ... else deadline
            if new_start and new_deadline and new_deadline < new_start:
                raise ValidationError("End date/deadline cannot be earlier than start date.")

            new_max = asgn["max_attempts"] if max_attempts is None else int(max_attempts)
            if new_max < 1 or new_max > 20:
                raise ValidationError("max_attempts must be between 1 and 20.")

            new_pass = asgn["pass_score"] if pass_score is ... else (Decimal(str(pass_score)) if pass_score is not None else None)
            if new_pass is not None and (new_pass < 0 or new_pass > 100):
                raise ValidationError("pass_score must be between 0 and 100.")

            new_notes = asgn.get("notes") if notes is ... else notes

            new_qs_id = asgn["question_set_id"]
            if question_set_id is not None:
                qs_uuid = _safe_uuid(question_set_id)
                qs_row = await conn.fetchrow("SELECT id, game_id FROM game_question_sets WHERE id = $1", qs_uuid) if qs_uuid else None
                if not qs_row:
                    raise NotFound("Question set not found.")
                if str(qs_row["game_id"]) != str(asgn["game_id"]):
                    raise ValidationError("Selected question set does not belong to this game.")
                new_qs_id = qs_row["id"]

            async with conn.transaction():
                if new_status in ("SCHEDULED", "ACTIVE"):
                    await conn.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended($1::text || ':' || $2::text, 0))",
                        str(asgn["game_id"]),
                        str(asgn["batch_id"]),
                    )
                    overlap = await conn.fetchrow(
                        """
                        SELECT ga.id, ga.status, ga.start_date, ga.deadline, b.name AS batch_name
                        FROM game_assignments ga
                        LEFT JOIN batches b ON b.id = ga.batch_id
                        WHERE ga.id <> $1
                          AND ga.game_id = $2
                          AND ga.batch_id = $3
                          AND ga.status IN ('SCHEDULED', 'ACTIVE')
                          AND COALESCE(ga.start_date, '-infinity'::timestamptz) < COALESCE($5::timestamptz, 'infinity'::timestamptz)
                          AND COALESCE($4::timestamptz, '-infinity'::timestamptz) < COALESCE(ga.deadline, 'infinity'::timestamptz)
                        LIMIT 1
                        """,
                        asgn["id"], asgn["game_id"], asgn["batch_id"], new_start, new_deadline,
                    )
                    if overlap:
                        from app.core.errors import Conflict
                        c_start = overlap["start_date"].strftime("%Y-%m-%d") if overlap["start_date"] else "open start"
                        c_end = overlap["deadline"].strftime("%Y-%m-%d") if overlap["deadline"] else "open end"
                        raise Conflict(
                            f"Updated timeline overlaps with {overlap['status']} assignment "
                            f"({c_start} to {c_end}, id: {str(overlap['id'])[:8]})."
                        )

                await conn.execute(
                    """
                    UPDATE game_assignments
                    SET start_date = $2,
                        deadline = $3,
                        max_attempts = $4,
                        pass_score = $5,
                        notes = $6,
                        question_set_id = $7,
                        status = $8::varchar,
                        ended_at = CASE WHEN $8::varchar = 'ENDED' AND ended_at IS NULL THEN NOW() ELSE ended_at END,
                        ended_by = CASE WHEN $8::varchar = 'ENDED' AND ended_by IS NULL THEN $9 ELSE ended_by END,
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    asgn["id"], new_start, new_deadline, new_max, new_pass,
                    new_notes, new_qs_id, new_status, _safe_uuid(trainer_user_id),
                )
            updated = await GameRepository._fetch_assignment_row(conn, asgn["id"])
            return GameRepository._serialize_assignment_header(updated)

    @staticmethod
    async def end_assignment(
        assignment_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
    ) -> dict[str, Any]:
        """End an active/scheduled assignment safely without touching historical attempts or EEDI."""
        from app.core.errors import NotFound, ScopeForbidden, ValidationError
        async with get_pg_connection() as conn:
            asgn = await GameRepository._fetch_assignment_row(conn, assignment_id)
            if not asgn:
                raise NotFound("Game assignment not found.")
            if not await GameRepository.check_trainer_batch_access(conn, trainer_user_id, asgn["batch_id"], is_super_admin):
                raise ScopeForbidden("You are not authorized to end this game assignment.")
            cur = str(asgn["status"]).upper()
            if cur == "ENDED":
                in_prog = await conn.fetchval("SELECT COUNT(*) FROM game_attempts WHERE assignment_id = $1 AND status = 'IN_PROGRESS'", asgn["id"]) or 0
                return {"assignment": GameRepository._serialize_assignment_header(asgn), "inProgressSessions": int(in_prog)}
            if "ENDED" not in VALID_STATUS_TRANSITIONS.get(cur, set()):
                raise ValidationError(f"Cannot end assignment from status '{cur}'.")

            in_prog = await conn.fetchval("SELECT COUNT(*) FROM game_attempts WHERE assignment_id = $1 AND status = 'IN_PROGRESS'", asgn["id"]) or 0
            await conn.execute(
                """
                UPDATE game_assignments
                SET status = 'ENDED', ended_at = NOW(), ended_by = $2, updated_at = NOW()
                WHERE id = $1
                """,
                asgn["id"], _safe_uuid(trainer_user_id),
            )
            updated = await GameRepository._fetch_assignment_row(conn, asgn["id"])
            return {
                "assignment": GameRepository._serialize_assignment_header(updated),
                "inProgressSessions": int(in_prog),
            }

    @staticmethod
    async def get_student_assignment_attempts(
        assignment_id: UUID | str,
        student_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
    ) -> list[dict[str, Any]]:
        """Attempt history drill-down for one student on one assignment."""
        from app.core.errors import NotFound, ScopeForbidden
        async with get_pg_connection() as conn:
            asgn = await GameRepository._fetch_assignment_row(conn, assignment_id)
            if not asgn:
                raise NotFound("Game assignment not found.")
            if not await GameRepository.check_trainer_batch_access(conn, trainer_user_id, asgn["batch_id"], is_super_admin):
                raise ScopeForbidden("You are not authorized to view attempts for this assignment.")

            s_uuid = _safe_uuid(student_id)
            rows = await conn.fetch(
                """
                SELECT ga.*, qs.version AS question_set_version, qs.title AS question_set_title
                FROM game_attempts ga
                LEFT JOIN game_question_sets qs ON qs.id = ga.question_set_id
                WHERE ga.assignment_id = $1 AND ga.participant_user_id = $2
                ORDER BY ga.started_at DESC
                """,
                asgn["id"], s_uuid,
            )
            out = []
            for r in rows:
                d = dict(r)
                out.append({
                    "id": str(d["id"]),
                    "status": str(d["status"]),
                    "questionSetId": str(d["question_set_id"]),
                    "questionSetVersion": d.get("question_set_version"),
                    "questionSetTitle": d.get("question_set_title"),
                    "rawScore": int(d["raw_score"] or 0),
                    "totalQuestions": int(d["total_questions"] or 0),
                    "correctAnswers": int(d["correct_answers"] or 0),
                    "accuracyPct": _attempt_accuracy_pct(d["correct_answers"], d["total_questions"]),
                    "highestDifficulty": str(d["highest_difficulty"]),
                    "durationSeconds": int(d["duration_seconds"] or 0),
                    "xpEarned": int(d["xp_earned"] or 0),
                    "finalEedi": float(d["final_eedi"]) if d["final_eedi"] is not None else None,
                    "startedAt": d["started_at"].isoformat() if d.get("started_at") else None,
                    "completedAt": d["completed_at"].isoformat() if d.get("completed_at") else None,
                })
            return out

    @staticmethod
    async def upsert_game_feedback(
        *,
        game_id: UUID | str,
        attempt_id: UUID | str,
        participant_user_id: UUID | str,
        overall_rating: int,
        difficulty: str,
        question_quality_rating: int,
        time_management: str,
        written_feedback: str | None = None,
    ) -> dict[str, Any]:
        """Store optional feedback for an explicitly owned attempt_id (UNIQUE per attempt)."""
        from app.core.errors import NotFound, RoleForbidden, ValidationError
        g_uuid = _safe_uuid(game_id)
        att_uuid = _safe_uuid(attempt_id)
        u_uuid = _safe_uuid(participant_user_id)
        if not g_uuid or not att_uuid or not u_uuid:
            raise ValidationError("Valid game_id and attempt_id are required.")

        async with get_pg_connection() as conn:
            att = await conn.fetchrow("SELECT id, game_id, assignment_id, participant_user_id, institution_id FROM game_attempts WHERE id = $1", att_uuid)
            if not att:
                raise NotFound("Game attempt not found.")
            if str(att["participant_user_id"]) != str(u_uuid):
                raise RoleForbidden("You can only submit feedback for your own attempt.")
            if str(att["game_id"]) != str(g_uuid):
                raise ValidationError("Attempt does not belong to this game.")

            row = await conn.fetchrow(
                """
                INSERT INTO game_feedback (
                    institution_id, game_id, assignment_id, attempt_id, participant_user_id,
                    overall_rating, difficulty, question_quality_rating, time_management, written_feedback
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (attempt_id) DO UPDATE SET
                    overall_rating = EXCLUDED.overall_rating,
                    difficulty = EXCLUDED.difficulty,
                    question_quality_rating = EXCLUDED.question_quality_rating,
                    time_management = EXCLUDED.time_management,
                    written_feedback = EXCLUDED.written_feedback,
                    updated_at = NOW()
                RETURNING *
                """,
                att["institution_id"], g_uuid, att["assignment_id"], att_uuid, u_uuid,
                overall_rating, difficulty, question_quality_rating, time_management,
                (written_feedback or "").strip() or None,
            )
            d = dict(row)
            return {
                "id": str(d["id"]),
                "gameId": str(d["game_id"]),
                "assignmentId": str(d["assignment_id"]) if d.get("assignment_id") else None,
                "attemptId": str(d["attempt_id"]),
                "overallRating": int(d["overall_rating"]),
                "difficulty": d["difficulty"],
                "questionQualityRating": int(d["question_quality_rating"]),
                "timeManagement": d["time_management"],
                "writtenFeedback": d.get("written_feedback"),
                "createdAt": d["created_at"].isoformat(),
                "updatedAt": d["updated_at"].isoformat(),
            }

    @staticmethod
    async def get_student_game_feedback(game_id: UUID | str, attempt_id: UUID | str, participant_user_id: UUID | str) -> dict[str, Any] | None:
        from app.core.errors import RoleForbidden
        g_uuid = _safe_uuid(game_id)
        att_uuid = _safe_uuid(attempt_id)
        u_uuid = _safe_uuid(participant_user_id)
        if not g_uuid or not att_uuid or not u_uuid:
            return None
        async with get_pg_connection() as conn:
            att = await conn.fetchrow("SELECT participant_user_id, game_id FROM game_attempts WHERE id = $1", att_uuid)
            if not att:
                return None
            if str(att["participant_user_id"]) != str(u_uuid):
                raise RoleForbidden("Access denied.")
            row = await conn.fetchrow(
                "SELECT * FROM game_feedback WHERE attempt_id = $1 AND game_id = $2",
                att_uuid, g_uuid,
            )
            if not row:
                return None
            d = dict(row)
            return {
                "id": str(d["id"]),
                "gameId": str(d["game_id"]),
                "assignmentId": str(d["assignment_id"]) if d.get("assignment_id") else None,
                "attemptId": str(d["attempt_id"]),
                "overallRating": int(d["overall_rating"]),
                "difficulty": d["difficulty"],
                "questionQualityRating": int(d["question_quality_rating"]),
                "timeManagement": d["time_management"],
                "writtenFeedback": d.get("written_feedback"),
                "createdAt": d["created_at"].isoformat(),
                "updatedAt": d["updated_at"].isoformat(),
            }

    @staticmethod
    async def get_assignment_feedback(
        assignment_id: UUID | str,
        trainer_user_id: UUID | str,
        is_super_admin: bool = False,
        latest_per_student: bool = True,
        rating_filter: int | None = None,
    ) -> dict[str, Any]:
        from app.core.errors import NotFound, ScopeForbidden
        async with get_pg_connection() as conn:
            asgn = await GameRepository._fetch_assignment_row(conn, assignment_id)
            if not asgn:
                raise NotFound("Game assignment not found.")
            if not await GameRepository.check_trainer_batch_access(conn, trainer_user_id, asgn["batch_id"], is_super_admin):
                raise ScopeForbidden("You are not authorized to view feedback for this assignment.")

            if latest_per_student:
                rows = await conn.fetch(
                    """
                    SELECT DISTINCT ON (gf.participant_user_id)
                           gf.*, u.name AS student_name, COALESCE(sp.roll_number, '') AS roll_number
                    FROM game_feedback gf
                    JOIN users u ON u.id = gf.participant_user_id
                    LEFT JOIN student_profiles sp ON sp.user_id = u.id
                    WHERE gf.assignment_id = $1
                    ORDER BY gf.participant_user_id, gf.created_at DESC
                    """,
                    asgn["id"],
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT gf.*, u.name AS student_name, COALESCE(sp.roll_number, '') AS roll_number
                    FROM game_feedback gf
                    JOIN users u ON u.id = gf.participant_user_id
                    LEFT JOIN student_profiles sp ON sp.user_id = u.id
                    WHERE gf.assignment_id = $1
                    ORDER BY gf.created_at DESC
                    """,
                    asgn["id"],
                )

            items = []
            for r in rows:
                d = dict(r)
                if rating_filter and int(d["overall_rating"]) != rating_filter:
                    continue
                items.append({
                    "id": str(d["id"]),
                    "attemptId": str(d["attempt_id"]),
                    "studentId": str(d["participant_user_id"]),
                    "studentName": d["student_name"],
                    "rollNumber": d["roll_number"],
                    "overallRating": int(d["overall_rating"]),
                    "difficulty": d["difficulty"],
                    "questionQualityRating": int(d["question_quality_rating"]),
                    "timeManagement": d["time_management"],
                    "writtenFeedback": d.get("written_feedback"),
                    "createdAt": d["created_at"].isoformat(),
                })

            count = len(rows)
            avg_overall = round(sum(int(r["overall_rating"]) for r in rows) / count, 2) if count else None
            avg_quality = round(sum(int(r["question_quality_rating"]) for r in rows) / count, 2) if count else None
            diff_counts: dict[str, int] = {}
            time_counts: dict[str, int] = {}
            rating_dist: dict[str, int] = {str(i): 0 for i in range(1, 6)}
            for r in rows:
                diff_counts[r["difficulty"]] = diff_counts.get(r["difficulty"], 0) + 1
                time_counts[r["time_management"]] = time_counts.get(r["time_management"], 0) + 1
                rating_dist[str(int(r["overall_rating"]))] = rating_dist.get(str(int(r["overall_rating"])), 0) + 1

            return {
                "summary": {
                    "count": count,
                    "avgOverallRating": avg_overall,
                    "avgQualityRating": avg_quality,
                    "difficultyDistribution": diff_counts,
                    "timeDistribution": time_counts,
                    "ratingDistribution": rating_dist,
                },
                "items": items,
            }

    # ------------------------------------------------------------------
    # Student assignment-scoped visibility & privacy-safe rankings
    # ------------------------------------------------------------------

    @staticmethod
    def resolve_effective_assignment_status(
        status: str | None,
        start_date: Any,
        deadline: Any,
        now: datetime | None = None,
    ) -> str:
        """Compute effective lifecycle status from stored status + timeline dates."""
        ref = now or datetime.now(timezone.utc)
        raw = str(status or "ACTIVE").upper().strip()
        if raw == "ARCHIVED":
            return "ARCHIVED"
        if raw == "ENDED":
            return "ENDED"
        if deadline is not None:
            dl = deadline if deadline.tzinfo else deadline.replace(tzinfo=timezone.utc)
            if dl <= ref:
                return "ENDED"
        if raw == "SCHEDULED":
            return "SCHEDULED"
        if start_date is not None:
            sd = start_date if start_date.tzinfo else start_date.replace(tzinfo=timezone.utc)
            if sd > ref:
                return "SCHEDULED"
        return "ACTIVE"

    @staticmethod
    async def list_participant_assigned_games(
        participant_id: UUID | str,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return only game assignments belonging to the student's actual batch enrollment(s).

        Each assignment is returned independently with attempt statistics strictly scoped
        to ga.id so unassigned attempts and other batches never leak into this view.
        """
        p_uuid = _safe_uuid(participant_id)
        if not p_uuid:
            return []
        async with get_pg_connection() as conn:
            params: list[Any] = [p_uuid]
            cat_clause = ""
            if category and category.lower() != "all":
                params.append(category)
                cat_clause = f" AND g.category = ${len(params)}"
            rows = await conn.fetch(
                f"""
                WITH student_batches AS (
                    SELECT DISTINCT batch_id FROM (
                        SELECT e.batch_id FROM enrollments e
                        WHERE e.participant_user_id = $1
                          AND e.batch_id IS NOT NULL
                          AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                        UNION
                        SELECT sp.batch_id FROM student_profiles sp
                        WHERE sp.user_id = $1
                          AND sp.batch_id IS NOT NULL
                    ) b
                ),
                attempt_stats AS (
                    SELECT
                        assignment_id,
                        COUNT(*) FILTER (WHERE UPPER(status::text) IN ('COMPLETED', 'IN_PROGRESS', 'FAILED', 'TIMED_OUT')) AS total_attempts,
                        COUNT(*) FILTER (WHERE UPPER(status::text) IN ('COMPLETED', 'FAILED', 'TIMED_OUT')) AS finished_attempts,
                        COUNT(*) FILTER (WHERE UPPER(status::text) = 'IN_PROGRESS') AS in_progress_cnt,
                        COUNT(*) FILTER (WHERE UPPER(status::text) = 'COMPLETED') AS completed_cnt,
                        COUNT(*) FILTER (WHERE UPPER(status::text) = 'COMPLETED' AND raw_score > 0) AS completed_pos_cnt,
                        MAX(raw_score) FILTER (WHERE UPPER(status::text) = 'COMPLETED') AS best_score
                    FROM game_attempts
                    WHERE participant_user_id = $1
                      AND assignment_id IS NOT NULL
                    GROUP BY assignment_id
                )
                SELECT
                    ga.id AS assignment_id,
                    ga.game_id,
                    ga.batch_id,
                    b.name AS batch_name,
                    ga.question_set_id,
                    ga.start_date,
                    ga.deadline,
                    ga.max_attempts,
                    ga.pass_score,
                    ga.notes,
                    ga.status AS assignment_status,
                    ga.eedi_config,
                    ga.created_at AS assigned_at,
                    g.code,
                    g.title,
                    g.description,
                    g.category,
                    g.version,
                    g.status AS game_status,
                    g.duration_minutes,
                    g.xp_reward,
                    g.supported_parameters,
                    g.config,
                    COALESCE(ast.total_attempts, 0) AS active_attempts,
                    COALESCE(ast.finished_attempts, 0) AS finished_attempts,
                    COALESCE(ast.in_progress_cnt, 0) AS in_progress_cnt,
                    COALESCE(ast.completed_cnt, 0) AS completed_cnt,
                    COALESCE(ast.completed_pos_cnt, 0) AS completed_pos_cnt,
                    ast.best_score
                FROM game_assignments ga
                JOIN student_batches sb ON sb.batch_id = ga.batch_id
                JOIN games g ON g.id = ga.game_id AND g.status = 'PUBLISHED'
                LEFT JOIN batches b ON b.id = ga.batch_id
                LEFT JOIN attempt_stats ast ON ast.assignment_id = ga.id
                WHERE 1=1 {cat_clause}
                ORDER BY
                    CASE ga.status
                        WHEN 'ACTIVE' THEN 1
                        WHEN 'SCHEDULED' THEN 2
                        WHEN 'ENDED' THEN 3
                        ELSE 4
                    END,
                    ga.deadline ASC NULLS LAST,
                    ga.created_at DESC
                """,
                *params,
            )
            return [dict(r) for r in rows]

    @staticmethod
    async def get_participant_assignment_by_id(
        participant_id: UUID | str,
        assignment_id: UUID | str,
        game_id: UUID | str | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a specific assignment only if it belongs to the student's batch enrollment(s)."""
        p_uuid = _safe_uuid(participant_id)
        a_uuid = _safe_uuid(assignment_id)
        if not p_uuid or not a_uuid:
            return None
        g_uuid = _safe_uuid(game_id) if game_id is not None else None
        async with get_pg_connection() as conn:
            if g_uuid:
                row = await conn.fetchrow(
                    """
                    SELECT ga.*
                    FROM game_assignments ga
                    WHERE ga.id = $2
                      AND ga.game_id = $3
                      AND ga.batch_id IN (
                          SELECT e.batch_id FROM enrollments e
                          WHERE e.participant_user_id = $1 AND e.batch_id IS NOT NULL
                            AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                          UNION
                          SELECT sp.batch_id FROM student_profiles sp
                          WHERE sp.user_id = $1 AND sp.batch_id IS NOT NULL
                      )
                    LIMIT 1
                    """,
                    p_uuid, a_uuid, g_uuid,
                )
            else:
                row = await conn.fetchrow(
                    """
                    SELECT ga.*
                    FROM game_assignments ga
                    WHERE ga.id = $2
                      AND ga.batch_id IN (
                          SELECT e.batch_id FROM enrollments e
                          WHERE e.participant_user_id = $1 AND e.batch_id IS NOT NULL
                            AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                          UNION
                          SELECT sp.batch_id FROM student_profiles sp
                          WHERE sp.user_id = $1 AND sp.batch_id IS NOT NULL
                      )
                    LIMIT 1
                    """,
                    p_uuid, a_uuid,
                )
            return dict(row) if row else None

    @staticmethod
    async def get_participant_any_assignment(
        participant_id: UUID | str,
        game_id: UUID | str,
    ) -> dict[str, Any] | None:
        """Find the most relevant assignment for a participant's batch (ACTIVE first, then SCHEDULED/ENDED/ARCHIVED)."""
        p_uuid = _safe_uuid(participant_id)
        g_uuid = _safe_uuid(game_id)
        if not p_uuid or not g_uuid:
            return None
        async with get_pg_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT ga.*
                FROM game_assignments ga
                WHERE ga.game_id = $2
                  AND ga.batch_id IN (
                      SELECT e.batch_id FROM enrollments e
                      WHERE e.participant_user_id = $1 AND e.batch_id IS NOT NULL
                        AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                      UNION
                      SELECT sp.batch_id FROM student_profiles sp
                      WHERE sp.user_id = $1 AND sp.batch_id IS NOT NULL
                  )
                ORDER BY
                    CASE ga.status
                        WHEN 'ACTIVE' THEN 1
                        WHEN 'SCHEDULED' THEN 2
                        WHEN 'ENDED' THEN 3
                        ELSE 4
                    END,
                    ga.created_at DESC
                LIMIT 1
                """,
                p_uuid, g_uuid,
            )
            return dict(row) if row else None

    @staticmethod
    async def get_student_game_rankings(
        participant_user_id: UUID | str,
    ) -> dict[str, Any]:
        """Compute privacy-safe Batch, College, and Global ranks for the authenticated student ONLY.

        Authoritative metric (reused from existing gamification leaderboard):
            - Eligible attempts: completed assignment-scoped attempts (assignment_id IS NOT NULL, status = 'COMPLETED')
              for non-deleted users. Historical unassigned attempts and invalid/incomplete attempts are excluded.
            - Primary sort: SUM(xp_earned) DESC
            - Tie-breaker: MAX(raw_score) DESC NULLS LAST
            - Ranking function: DENSE_RANK()

        Never returns other students' names, IDs, scores, avatars, or rank positions.
        """
        empty_slot = {"rank": None, "xp": None, "bestScore": None, "available": False}
        result: dict[str, Any] = {
            "metric": "assigned_game_xp",
            "metricLabel": "Assigned Game XP",
            "batch": dict(empty_slot),
            "college": dict(empty_slot),
            "global": dict(empty_slot),
        }
        p_uuid = _safe_uuid(participant_user_id)
        if not p_uuid:
            return result

        async with get_pg_connection() as conn:
            # Resolve student's verified primary batch and college from DB
            scope_row = await conn.fetchrow(
                """
                SELECT
                    COALESCE(
                        sp.batch_id,
                        (SELECT e.batch_id FROM enrollments e
                         WHERE e.participant_user_id = $1
                           AND e.batch_id IS NOT NULL
                           AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                         ORDER BY e.created_at DESC NULLS LAST LIMIT 1)
                    ) AS batch_id,
                    COALESCE(
                        sp.institution_id,
                        b.institution_id,
                        u.institution_id
                    ) AS college_id
                FROM users u
                LEFT JOIN student_profiles sp ON sp.user_id = u.id
                LEFT JOIN batches b ON b.id = COALESCE(
                    sp.batch_id,
                    (SELECT e.batch_id FROM enrollments e
                     WHERE e.participant_user_id = $1
                       AND e.batch_id IS NOT NULL
                       AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                     ORDER BY e.created_at DESC NULLS LAST LIMIT 1)
                )
                WHERE u.id = $1 AND u.deleted_at IS NULL
                """,
                p_uuid,
            )
            batch_id = scope_row["batch_id"] if scope_row else None
            college_id = scope_row["college_id"] if scope_row else None

            # 1. Global Rank (all eligible students across platform)
            global_row = await conn.fetchrow(
                """
                WITH scores AS (
                    SELECT
                        ga.participant_user_id,
                        COALESCE(SUM(ga.xp_earned), 0)::bigint AS total_xp,
                        MAX(ga.raw_score) AS best_score
                    FROM game_attempts ga
                    JOIN users u ON u.id = ga.participant_user_id AND u.deleted_at IS NULL
                    WHERE ga.assignment_id IS NOT NULL
                      AND UPPER(ga.status::text) = 'COMPLETED'
                    GROUP BY ga.participant_user_id
                ),
                ranked AS (
                    SELECT
                        participant_user_id,
                        total_xp,
                        best_score,
                        DENSE_RANK() OVER (ORDER BY total_xp DESC, best_score DESC NULLS LAST) AS rnk
                    FROM scores
                )
                SELECT rnk, total_xp, best_score
                FROM ranked
                WHERE participant_user_id = $1
                """,
                p_uuid,
            )
            if global_row:
                result["global"] = {
                    "rank": int(global_row["rnk"]),
                    "xp": int(global_row["total_xp"] or 0),
                    "bestScore": float(global_row["best_score"]) if global_row["best_score"] is not None else None,
                    "available": True,
                }

            # 2. College Rank (eligible students in the same college/institution)
            if college_id:
                college_row = await conn.fetchrow(
                    """
                    WITH college_members AS (
                        SELECT DISTINCT user_id FROM (
                            SELECT sp.user_id FROM student_profiles sp
                            WHERE sp.institution_id = $1
                            UNION
                            SELECT u.id AS user_id FROM users u
                            WHERE u.institution_id = $1 AND u.deleted_at IS NULL
                            UNION
                            SELECT e.participant_user_id AS user_id
                            FROM enrollments e
                            JOIN batches b ON b.id = e.batch_id
                            WHERE b.institution_id = $1
                              AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                        ) m
                    ),
                    scores AS (
                        SELECT
                            ga.participant_user_id,
                            COALESCE(SUM(ga.xp_earned), 0)::bigint AS total_xp,
                            MAX(ga.raw_score) AS best_score
                        FROM game_attempts ga
                        JOIN college_members cm ON cm.user_id = ga.participant_user_id
                        JOIN users u ON u.id = ga.participant_user_id AND u.deleted_at IS NULL
                        WHERE ga.assignment_id IS NOT NULL
                          AND UPPER(ga.status::text) = 'COMPLETED'
                        GROUP BY ga.participant_user_id
                    ),
                    ranked AS (
                        SELECT
                            participant_user_id,
                            total_xp,
                            best_score,
                            DENSE_RANK() OVER (ORDER BY total_xp DESC, best_score DESC NULLS LAST) AS rnk
                        FROM scores
                    )
                    SELECT rnk, total_xp, best_score
                    FROM ranked
                    WHERE participant_user_id = $2
                    """,
                    college_id,
                    p_uuid,
                )
                if college_row:
                    result["college"] = {
                        "rank": int(college_row["rnk"]),
                        "xp": int(college_row["total_xp"] or 0),
                        "bestScore": float(college_row["best_score"]) if college_row["best_score"] is not None else None,
                        "available": True,
                    }

            # 3. Batch Rank (eligible students in the same batch)
            if batch_id:
                batch_row = await conn.fetchrow(
                    """
                    WITH batch_members AS (
                        SELECT DISTINCT user_id FROM (
                            SELECT e.participant_user_id AS user_id
                            FROM enrollments e
                            WHERE e.batch_id = $1
                              AND e.enrollment_status IN ('ACTIVE', 'PENDING')
                            UNION
                            SELECT sp.user_id FROM student_profiles sp
                            WHERE sp.batch_id = $1
                        ) m
                    ),
                    scores AS (
                        SELECT
                            ga.participant_user_id,
                            COALESCE(SUM(ga.xp_earned), 0)::bigint AS total_xp,
                            MAX(ga.raw_score) AS best_score
                        FROM game_attempts ga
                        JOIN batch_members bm ON bm.user_id = ga.participant_user_id
                        JOIN users u ON u.id = ga.participant_user_id AND u.deleted_at IS NULL
                        WHERE ga.assignment_id IS NOT NULL
                          AND UPPER(ga.status::text) = 'COMPLETED'
                        GROUP BY ga.participant_user_id
                    ),
                    ranked AS (
                        SELECT
                            participant_user_id,
                            total_xp,
                            best_score,
                            DENSE_RANK() OVER (ORDER BY total_xp DESC, best_score DESC NULLS LAST) AS rnk
                        FROM scores
                    )
                    SELECT rnk, total_xp, best_score
                    FROM ranked
                    WHERE participant_user_id = $2
                    """,
                    batch_id,
                    p_uuid,
                )
                if batch_row:
                    result["batch"] = {
                        "rank": int(batch_row["rnk"]),
                        "xp": int(batch_row["total_xp"] or 0),
                        "bestScore": float(batch_row["best_score"]) if batch_row["best_score"] is not None else None,
                        "available": True,
                    }

        return result
