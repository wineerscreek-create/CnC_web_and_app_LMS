"""Centralized EEDI Performance Engine, Event Synchronization, and Immutable Versioning."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.core.errors import BusinessRuleViolation, Conflict, NotFound, ValidationError
from app.core.logging import get_logger
from app.db.postgres import get_pg_connection
from app.services.scoring import band_for

log = get_logger("app.eedi_performance")

CALCULATION_VERSION = "eedi-v1"
NIL_COURSE_UUID = uuid.UUID("00000000-0000-0000-0000-000000000000")


def _to_uuid(val: uuid.UUID | str | None) -> uuid.UUID | None:
    if val is None:
        return None
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


class EediPerformanceService:
    """Single authoritative engine for EEDI parameter validation, scoring, sync, and versioning."""

    @staticmethod
    async def get_registered_parameters(conn: Any) -> dict[str, dict[str, Any]]:
        rows = await conn.fetch(
            """
            SELECT code, pillar, label, description, max_score, weight, semester_from, semester_to
            FROM evaluation_parameters
            ORDER BY pillar, code
            """
        )
        return {r["code"]: dict(r) for r in rows}

    @staticmethod
    def validate_parameter_scores(
        parameter_scores: dict[str, float],
        registry: dict[str, dict[str, Any]],
    ) -> dict[str, float]:
        validated: dict[str, float] = {}
        for code, raw_val in (parameter_scores or {}).items():
            if code not in registry:
                raise ValidationError(f"Unknown EEDI parameter code: {code}")
            max_sc = float(registry[code]["max_score"] or 5)
            val = float(raw_val)
            if val < 0 or val > max_sc:
                raise ValidationError(
                    f"Parameter {code} score {val} out of valid range [0, {max_sc}]"
                )
            validated[code] = round(val, 2)
        return validated

    @staticmethod
    def compute_pillar_and_overall(
        parameter_scores: dict[str, float],
        registry: dict[str, dict[str, Any]],
    ) -> tuple[dict[str, float], float | None, str]:
        """Compute weighted pillar scores (0-100) and overall EEDI score (0-100)."""
        buckets: dict[str, list[tuple[float, float]]] = {}
        for code, score in (parameter_scores or {}).items():
            defn = registry.get(code)
            if not defn or score is None:
                continue
            max_sc = float(defn.get("max_score") or 5) or 5.0
            weight = float(defn.get("weight") or 1.0) or 1.0
            pct = min(100.0, max(0.0, (float(score) / max_sc) * 100.0))
            buckets.setdefault(defn["pillar"], []).append((pct, weight))

        pillar_scores: dict[str, float] = {}
        for pillar, entries in buckets.items():
            total_w = sum(w for _, w in entries) or 1.0
            pillar_scores[pillar] = round(sum(v * w for v, w in entries) / total_w, 2)

        overall = (
            round(sum(pillar_scores.values()) / len(pillar_scores), 2)
            if pillar_scores
            else None
        )
        return pillar_scores, overall, band_for(overall)

    @classmethod
    async def process_sync_event(
        cls,
        *,
        idempotency_key: str,
        source_module: str,
        source_record_id: str,
        participant_user_id: uuid.UUID | str,
        semester: int = 3,
        parameter_evidence: dict[str, float] | None = None,
        score_source: str = "AUTOMATIC",
        payload: dict[str, Any] | None = None,
        retry_failed: bool = False,
        conn: Any | None = None,
    ) -> dict[str, Any]:
        """Idempotently records EEDI evidence and updates active non-locked DRAFTs without overwriting MANUAL scores."""
        if score_source not in ("AUTOMATIC", "EXCEL_IMPORT"):
            raise ValidationError(f"Sync source must be AUTOMATIC or EXCEL_IMPORT, got {score_source}")

        u_uuid = _to_uuid(participant_user_id)
        if not u_uuid:
            raise ValidationError("participant_user_id is required")

        async def _run(c: Any) -> dict[str, Any]:
            async with c.transaction():
                existing = await c.fetchrow(
                    "SELECT id, status, attempt_count FROM eedi_sync_events WHERE idempotency_key = $1 FOR UPDATE",
                    idempotency_key,
                )
                if existing:
                    if existing["status"] == "SUCCEEDED":
                        return {
                            "status": "SUCCEEDED",
                            "duplicate": True,
                            "eventId": str(existing["id"]),
                        }
                    if existing["status"] == "FAILED" and not retry_failed:
                        return {
                            "status": "FAILED",
                            "duplicate": True,
                            "eventId": str(existing["id"]),
                        }
                    event_id = existing["id"]
                    await c.execute(
                        """
                        UPDATE eedi_sync_events
                        SET status = 'PROCESSING', attempt_count = attempt_count + 1, updated_at = NOW()
                        WHERE id = $1
                        """,
                        event_id,
                    )
                else:
                    event_id = await c.fetchval(
                        """
                        INSERT INTO eedi_sync_events (
                            idempotency_key, source_module, source_record_id,
                            participant_user_id, semester, status, attempt_count, payload
                        ) VALUES ($1, $2, $3, $4, $5, 'PROCESSING', 1, $6::jsonb)
                        RETURNING id
                        """,
                        idempotency_key,
                        source_module,
                        str(source_record_id),
                        u_uuid,
                        int(semester),
                        json.dumps(payload or {}),
                    )

                registry = await cls.get_registered_parameters(c)
                validated = cls.validate_parameter_scores(parameter_evidence or {}, registry)

                ledger_written = 0
                for code, score_val in validated.items():
                    defn = registry[code]
                    max_sc = float(defn["max_score"] or 5)
                    norm_pct = round(min(100.0, max(0.0, (score_val / max_sc) * 100.0)), 2)
                    ledger_key = f"{idempotency_key}:{code}"
                    res = await c.execute(
                        """
                        INSERT INTO eedi_score_ledger (
                            participant_user_id, semester, parameter_code, pillar,
                            raw_score, max_score, normalized_pct, score_source,
                            source_module, source_record_id, idempotency_key,
                            calculation_version, metadata
                        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13::jsonb)
                        ON CONFLICT (idempotency_key) DO NOTHING
                        """,
                        u_uuid,
                        int(semester),
                        code,
                        defn["pillar"],
                        Decimal(str(score_val)),
                        Decimal(str(max_sc)),
                        Decimal(str(norm_pct)),
                        score_source,
                        source_module,
                        str(source_record_id),
                        ledger_key,
                        CALCULATION_VERSION,
                        json.dumps(payload or {}),
                    )
                    if res != "INSERT 0 0":
                        ledger_written += 1

                # Sync into any active non-locked DRAFT (never overwrite MANUAL or LOCKED!)
                draft = await c.fetchrow(
                    """
                    SELECT id FROM eedi_evaluations
                    WHERE participant_user_id = $1 AND semester = $2
                      AND is_locked = FALSE AND evaluation_state IN ('DRAFT', 'REVISION_REQUESTED')
                    ORDER BY version_number DESC LIMIT 1
                    FOR UPDATE
                    """,
                    u_uuid,
                    int(semester),
                )
                if draft and validated:
                    draft_id = draft["id"]
                    for code, score_val in validated.items():
                        defn = registry[code]
                        # Compute latest aggregated automatic/excel score from ledger for this parameter
                        agg_val = await c.fetchval(
                            """
                            SELECT AVG(raw_score) FROM eedi_score_ledger
                            WHERE participant_user_id = $1 AND semester = $2 AND parameter_code = $3
                            """,
                            u_uuid,
                            int(semester),
                            code,
                        )
                        final_param = round(float(agg_val if agg_val is not None else score_val), 2)
                        await c.execute(
                            """
                            INSERT INTO evaluation_parameter_scores (
                                evaluation_id, parameter_code, score, max_score, weight,
                                score_source, source_module, source_record_id, calculation_version, updated_at
                            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, NOW())
                            ON CONFLICT (evaluation_id, parameter_code) DO UPDATE
                            SET score = CASE
                                    WHEN evaluation_parameter_scores.score_source = 'MANUAL' THEN evaluation_parameter_scores.score
                                    ELSE EXCLUDED.score
                                END,
                                score_source = CASE
                                    WHEN evaluation_parameter_scores.score_source = 'MANUAL' THEN evaluation_parameter_scores.score_source
                                    ELSE EXCLUDED.score_source
                                END,
                                source_module = CASE
                                    WHEN evaluation_parameter_scores.score_source = 'MANUAL' THEN evaluation_parameter_scores.source_module
                                    ELSE EXCLUDED.source_module
                                END,
                                source_record_id = CASE
                                    WHEN evaluation_parameter_scores.score_source = 'MANUAL' THEN evaluation_parameter_scores.source_record_id
                                    ELSE EXCLUDED.source_record_id
                                END,
                                updated_at = NOW()
                            """,
                            draft_id,
                            code,
                            Decimal(str(final_param)),
                            Decimal(str(defn["max_score"] or 5)),
                            Decimal(str(defn["weight"] or 1.0)),
                            score_source,
                            source_module,
                            str(source_record_id),
                            CALCULATION_VERSION,
                        )

                    # Recompute draft pillar & overall scores
                    draft_params = await c.fetch(
                        "SELECT parameter_code, score FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                        draft_id,
                    )
                    p_map = {r["parameter_code"]: float(r["score"]) for r in draft_params}
                    p_scores, overall, _ = cls.compute_pillar_and_overall(p_map, registry)
                    for pil, sc in p_scores.items():
                        await c.execute(
                            """
                            INSERT INTO evaluation_pillar_scores (evaluation_id, pillar, score, max_score, weight)
                            VALUES ($1, $2, $3, 100, 1.0)
                            ON CONFLICT (evaluation_id, pillar) DO UPDATE SET score = EXCLUDED.score
                            """,
                            draft_id,
                            pil,
                            Decimal(str(sc)),
                        )
                    if overall is not None:
                        await c.execute(
                            "UPDATE eedi_evaluations SET eedi_score = $2, employment_score = $2, updated_at = NOW() WHERE id = $1",
                            draft_id,
                            Decimal(str(overall)),
                        )

                await c.execute(
                    """
                    UPDATE eedi_sync_events
                    SET status = 'SUCCEEDED', last_error = NULL, processed_at = NOW(), updated_at = NOW()
                    WHERE id = $1
                    """,
                    event_id,
                )
                return {
                    "status": "SUCCEEDED",
                    "duplicate": False,
                    "eventId": str(event_id),
                    "ledgerWritten": ledger_written,
                }

        try:
            if conn is not None:
                return await _run(conn)
            async with get_pg_connection() as own_conn:
                return await _run(own_conn)
        except Exception as exc:
            log.error(
                "eedi_sync_event_failed",
                extra={"idempotency_key": idempotency_key, "error": str(exc)},
            )
            try:
                async with get_pg_connection() as err_conn:
                    await err_conn.execute(
                        """
                        INSERT INTO eedi_sync_events (
                            idempotency_key, source_module, source_record_id,
                            participant_user_id, semester, status, attempt_count, last_error, payload
                        ) VALUES ($1, $2, $3, $4, $5, 'FAILED', 1, $6, $7::jsonb)
                        ON CONFLICT (idempotency_key) DO UPDATE
                        SET status = 'FAILED',
                            attempt_count = eedi_sync_events.attempt_count + 1,
                            last_error = EXCLUDED.last_error,
                            updated_at = NOW()
                        """,
                        idempotency_key,
                        source_module,
                        str(source_record_id),
                        u_uuid,
                        int(semester),
                        str(exc)[:1000],
                        json.dumps(payload or {}),
                    )
            except Exception:
                pass
            raise

    @classmethod
    async def create_or_update_draft(
        cls,
        *,
        participant_id: uuid.UUID | str,
        trainer_id: uuid.UUID | str,
        course_id: uuid.UUID | str | None,
        semester: int,
        manual_parameter_scores: dict[str, float] | None = None,
        trainer_notes: str | None = None,
        institution_id: uuid.UUID | str | None = None,
        department_id: uuid.UUID | str | None = None,
        reason: str | None = None,
        reused_from_evaluation_id: uuid.UUID | str | None = None,
        parent_evaluation_id: uuid.UUID | str | None = None,
    ) -> dict[str, Any]:
        """Creates or updates an editable DRAFT evaluation without touching any LOCKED version."""
        p_uuid = _to_uuid(participant_id)
        t_uuid = _to_uuid(trainer_id)
        c_uuid = _to_uuid(course_id)
        i_uuid = _to_uuid(institution_id)
        d_uuid = _to_uuid(department_id)
        reuse_uuid = _to_uuid(reused_from_evaluation_id)
        parent_uuid = _to_uuid(parent_evaluation_id)

        async with get_pg_connection() as conn:
            async with conn.transaction():
                registry = await cls.get_registered_parameters(conn)
                validated = cls.validate_parameter_scores(manual_parameter_scores or {}, registry)

                existing_draft = await conn.fetchrow(
                    """
                    SELECT id, version_number, evaluation_state, is_locked
                    FROM eedi_evaluations
                    WHERE participant_user_id = $1
                      AND COALESCE(course_id, $2) = COALESCE($3, $2)
                      AND semester = $4
                      AND evaluation_state = 'DRAFT' AND is_locked = FALSE
                    FOR UPDATE
                    """,
                    p_uuid,
                    NIL_COURSE_UUID,
                    c_uuid,
                    int(semester),
                )

                if existing_draft:
                    if existing_draft["is_locked"]:
                        raise Conflict("Evaluation is locked and cannot be modified directly.")
                    eval_id = existing_draft["id"]
                    version_num = existing_draft["version_number"]
                else:
                    max_ver = await conn.fetchval(
                        """
                        SELECT COALESCE(MAX(version_number), 0)
                        FROM eedi_evaluations
                        WHERE participant_user_id = $1
                          AND COALESCE(course_id, $2) = COALESCE($3, $2)
                          AND semester = $4
                        """,
                        p_uuid,
                        NIL_COURSE_UUID,
                        c_uuid,
                        int(semester),
                    )
                    version_num = int(max_ver or 0) + 1
                    eval_id = uuid.uuid4()
                    await conn.execute(
                        """
                        INSERT INTO eedi_evaluations (
                            id, participant_user_id, trainer_user_id, institution_id, department_id,
                            course_id, semester, status, evaluation_state, is_locked,
                            version_number, parent_evaluation_id, reused_from_evaluation_id,
                            calculation_version, trainer_notes
                        ) VALUES (
                            $1, $2, $3, $4, $5,
                            $6, $7, 'PENDING', 'DRAFT', FALSE,
                            $8, $9, $10, $11, $12
                        )
                        """,
                        eval_id, p_uuid, t_uuid, i_uuid, d_uuid,
                        c_uuid, int(semester), version_num, parent_uuid, reuse_uuid,
                        CALCULATION_VERSION, trainer_notes,
                    )

                # Apply manual parameter edits + audit log
                for code, new_sc in validated.items():
                    defn = registry[code]
                    old_sc = await conn.fetchval(
                        "SELECT score FROM evaluation_parameter_scores WHERE evaluation_id = $1 AND parameter_code = $2",
                        eval_id,
                        code,
                    )
                    await conn.execute(
                        """
                        INSERT INTO evaluation_parameter_scores (
                            evaluation_id, parameter_code, score, max_score, weight,
                            score_source, entered_by, calculation_version, updated_at
                        ) VALUES ($1, $2, $3, $4, $5, 'MANUAL', $6, $7, NOW())
                        ON CONFLICT (evaluation_id, parameter_code) DO UPDATE
                        SET score = EXCLUDED.score,
                            score_source = 'MANUAL',
                            entered_by = EXCLUDED.entered_by,
                            updated_at = NOW()
                        """,
                        eval_id,
                        code,
                        Decimal(str(new_sc)),
                        Decimal(str(defn["max_score"] or 5)),
                        Decimal(str(defn["weight"] or 1.0)),
                        t_uuid,
                        CALCULATION_VERSION,
                    )
                    if old_sc is None or float(old_sc) != new_sc:
                        await conn.execute(
                            """
                            INSERT INTO evaluation_score_audit_logs (
                                evaluation_id, participant_user_id, parameter_code,
                                old_score, new_score, score_source, reason, performed_by
                            ) VALUES ($1, $2, $3, $4, $5, 'MANUAL', $6, $7)
                            """,
                            eval_id,
                            p_uuid,
                            code,
                            old_sc,
                            Decimal(str(new_sc)),
                            reason or "trainer_manual_entry",
                            t_uuid,
                        )

                # Recompute pillar & overall
                all_params = await conn.fetch(
                    "SELECT parameter_code, score FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                    eval_id,
                )
                p_map = {r["parameter_code"]: float(r["score"]) for r in all_params}
                p_scores, overall, category = cls.compute_pillar_and_overall(p_map, registry)

                await conn.execute("DELETE FROM evaluation_pillar_scores WHERE evaluation_id = $1", eval_id)
                for pil, sc in p_scores.items():
                    await conn.execute(
                        "INSERT INTO evaluation_pillar_scores (evaluation_id, pillar, score, max_score, weight) VALUES ($1, $2, $3, 100, 1.0)",
                        eval_id, pil, Decimal(str(sc)),
                    )

                await conn.execute(
                    """
                    UPDATE eedi_evaluations
                    SET eedi_score = $2,
                        employment_score = $2,
                        trainer_notes = COALESCE($3, trainer_notes),
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    eval_id,
                    Decimal(str(overall)) if overall is not None else None,
                    trainer_notes,
                )
                row = await conn.fetchrow("SELECT * FROM eedi_evaluations WHERE id = $1", eval_id)
                out = dict(row)
                out["category"] = category
                out["pillar_scores"] = p_scores
                return out

    @classmethod
    async def submit_and_lock_evaluation(
        cls,
        *,
        evaluation_id: uuid.UUID | str,
        trainer_id: uuid.UUID | str,
    ) -> dict[str, Any]:
        e_uuid = _to_uuid(evaluation_id)
        t_uuid = _to_uuid(trainer_id)
        async with get_pg_connection() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT * FROM eedi_evaluations WHERE id = $1 FOR UPDATE",
                    e_uuid,
                )
                if not row:
                    raise NotFound("Evaluation not found.")
                if row["is_locked"] or row["evaluation_state"] == "LOCKED":
                    raise Conflict("Evaluation is already locked and immutable.")

                new_state = "REVISED" if row["parent_evaluation_id"] else "SUBMITTED"
                await conn.execute(
                    """
                    UPDATE eedi_evaluations
                    SET status = 'COMPLETED',
                        evaluation_state = 'LOCKED',
                        is_locked = TRUE,
                        trainer_user_id = COALESCE($2, trainer_user_id),
                        submitted_at = COALESCE(submitted_at, NOW()),
                        locked_at = NOW(),
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    e_uuid,
                    t_uuid,
                )
                updated = await conn.fetchrow("SELECT * FROM eedi_evaluations WHERE id = $1", e_uuid)
                res = dict(updated)
                res["transition"] = f"{row['evaluation_state']} -> {new_state} -> LOCKED"
                return res

    @classmethod
    async def request_revision(
        cls,
        *,
        evaluation_id: uuid.UUID | str,
        trainer_id: uuid.UUID | str,
        reason: str,
    ) -> dict[str, Any]:
        """Marks locked parent REVISION_REQUESTED (remaining immutable) and creates a new DRAFT version."""
        e_uuid = _to_uuid(evaluation_id)
        t_uuid = _to_uuid(trainer_id)
        async with get_pg_connection() as conn:
            async with conn.transaction():
                parent = await conn.fetchrow(
                    "SELECT * FROM eedi_evaluations WHERE id = $1 FOR UPDATE",
                    e_uuid,
                )
                if not parent:
                    raise NotFound("Evaluation not found.")
                if not parent["is_locked"] and parent["evaluation_state"] != "LOCKED":
                    raise BusinessRuleViolation("Only a locked evaluation can have a revision requested.")

                # Mark parent REVISION_REQUESTED while keeping is_locked = TRUE and scores untouched
                await conn.execute(
                    """
                    UPDATE eedi_evaluations
                    SET evaluation_state = 'REVISION_REQUESTED',
                        revision_requested_at = NOW(),
                        revision_reason = $2,
                        updated_at = NOW()
                    WHERE id = $1
                    """,
                    e_uuid,
                    reason,
                )

                max_ver = await conn.fetchval(
                    """
                    SELECT COALESCE(MAX(version_number), 0)
                    FROM eedi_evaluations
                    WHERE participant_user_id = $1
                      AND COALESCE(course_id, $2) = COALESCE($3, $2)
                      AND semester = $4
                    """,
                    parent["participant_user_id"],
                    NIL_COURSE_UUID,
                    parent["course_id"],
                    parent["semester"],
                )
                new_id = uuid.uuid4()
                new_ver = int(max_ver or 0) + 1
                await conn.execute(
                    """
                    INSERT INTO eedi_evaluations (
                        id, participant_user_id, trainer_user_id, institution_id, department_id,
                        course_id, semester, status, evaluation_state, is_locked,
                        version_number, parent_evaluation_id, reused_from_evaluation_id,
                        calculation_version, eedi_score, employment_score,
                        strengths, weaknesses, improvements, trainer_notes
                    ) VALUES (
                        $1, $2, $3, $4, $5,
                        $6, $7, 'PENDING', 'DRAFT', FALSE,
                        $8, $9, $9,
                        $10, $11, $12,
                        $13, $14, $15, $16
                    )
                    """,
                    new_id,
                    parent["participant_user_id"],
                    t_uuid,
                    parent["institution_id"],
                    parent["department_id"],
                    parent["course_id"],
                    parent["semester"],
                    new_ver,
                    e_uuid,
                    CALCULATION_VERSION,
                    parent["eedi_score"],
                    parent["employment_score"],
                    parent["strengths"],
                    parent["weaknesses"],
                    parent["improvements"],
                    parent["trainer_notes"],
                )

                # Copy parameter & pillar scores into new editable draft
                await conn.execute(
                    """
                    INSERT INTO evaluation_parameter_scores (
                        evaluation_id, parameter_code, score, max_score, weight,
                        notes, score_source, entered_by, source_module, source_record_id, calculation_version
                    )
                    SELECT $1, parameter_code, score, max_score, weight,
                           notes, score_source, entered_by, source_module, source_record_id, calculation_version
                    FROM evaluation_parameter_scores
                    WHERE evaluation_id = $2
                    """,
                    new_id,
                    e_uuid,
                )
                await conn.execute(
                    """
                    INSERT INTO evaluation_pillar_scores (evaluation_id, pillar, score, max_score, weight)
                    SELECT $1, pillar, score, max_score, weight
                    FROM evaluation_pillar_scores
                    WHERE evaluation_id = $2
                    """,
                    new_id,
                    e_uuid,
                )

                row = await conn.fetchrow("SELECT * FROM eedi_evaluations WHERE id = $1", new_id)
                return dict(row)

    @classmethod
    async def reuse_evaluation_as_draft(
        cls,
        *,
        source_evaluation_id: uuid.UUID | str,
        trainer_id: uuid.UUID | str,
    ) -> dict[str, Any]:
        """Creates a new independent DRAFT initialized from a previous submitted/locked evaluation."""
        src_uuid = _to_uuid(source_evaluation_id)
        t_uuid = _to_uuid(trainer_id)
        async with get_pg_connection() as conn:
            src = await conn.fetchrow("SELECT * FROM eedi_evaluations WHERE id = $1", src_uuid)
            if not src:
                raise NotFound("Source evaluation not found.")
            params = await conn.fetch(
                "SELECT parameter_code, score FROM evaluation_parameter_scores WHERE evaluation_id = $1",
                src_uuid,
            )
            p_map = {r["parameter_code"]: float(r["score"]) for r in params}

        return await cls.create_or_update_draft(
            participant_id=src["participant_user_id"],
            trainer_id=t_uuid,
            course_id=src["course_id"],
            semester=src["semester"],
            manual_parameter_scores=p_map,
            trainer_notes=src["trainer_notes"],
            institution_id=src["institution_id"],
            department_id=src["department_id"],
            reason=f"reused_from:{src_uuid}",
            reused_from_evaluation_id=src_uuid,
        )
