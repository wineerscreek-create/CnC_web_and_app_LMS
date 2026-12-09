import uuid
import pytest

from app.core.errors import BusinessRuleViolation, Conflict, ValidationError
from app.db.postgres import get_pg_connection
from app.repositories.evaluation_repo import EvaluationRepository
from app.services.eedi_performance_service import EediPerformanceService


@pytest.mark.asyncio
@pytest.mark.production_data  # needs the real evaluation records; skipped in CI
async def test_phase3_existing_evaluations_preserved_and_accessible():
    """Verifies existing 91 evaluations and their pillar/parameter scores remain intact after Migration 042."""
    async with get_pg_connection() as conn:
        eval_cnt = await conn.fetchval("SELECT COUNT(*) FROM eedi_evaluations")
        locked_cnt = await conn.fetchval("SELECT COUNT(*) FROM eedi_evaluations WHERE is_locked = TRUE")
        pillar_cnt = await conn.fetchval("SELECT COUNT(*) FROM evaluation_pillar_scores")
        param_cnt = await conn.fetchval("SELECT COUNT(*) FROM evaluation_parameter_scores")
        sample_id = await conn.fetchval("SELECT id FROM eedi_evaluations WHERE status = 'COMPLETED' LIMIT 1")
        reg = await EediPerformanceService.get_registered_parameters(conn)

    assert eval_cnt >= 91
    assert locked_cnt >= 91
    assert pillar_cnt >= 92
    assert param_cnt >= 12
    assert len(reg) == 102

    if sample_id:
        report = await EvaluationRepository.get_report_by_id(sample_id)
        assert report is not None
        assert len(report["pillars"]) >= 1


@pytest.mark.asyncio
async def test_phase3_scoring_sync_idempotency_and_immutable_versioning():
    """Tests parameter validation, automatic/manual isolation, duplicate sync, retry, and versioning lifecycle."""
    inst_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    course_id = uuid.uuid4()
    trainer_id = uuid.uuid4()
    student_id = uuid.uuid4()

    async with get_pg_connection() as conn:
        await conn.execute(
            "INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'EEDI Inst', $2, NOW(), NOW())",
            inst_id, f"EI-{str(inst_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())",
            dept_id, inst_id, f"ED-{str(dept_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'EEDI Course', $2, $3, 'PUBLISHED', NOW(), NOW())",
            course_id, f"eedi-c-{str(course_id)[:6]}", f"EC-{str(course_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, created_at, updated_at) VALUES ($1, $2, 'h', 'T1', 'TRAINER', $3, $4, 'ACTIVE', NOW(), NOW())",
            trainer_id, f"t_{str(trainer_id)[:8]}@test.com", inst_id, dept_id,
        )
        await conn.execute(
            "INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, created_at, updated_at) VALUES ($1, $2, 'h', 'S1', 'STUDENT', $3, $4, 'ACTIVE', NOW(), NOW())",
            student_id, f"s_{str(student_id)[:8]}@test.com", inst_id, dept_id,
        )
        reg = await EediPerformanceService.get_registered_parameters(conn)

    # 1. Validation rejects unknown parameter & out-of-range score
    with pytest.raises(ValidationError):
        EediPerformanceService.validate_parameter_scores({"INVALID99": 4.0}, reg)
    with pytest.raises(ValidationError):
        EediPerformanceService.validate_parameter_scores({"TEC01": 6.0}, reg)

    # 2. Create DRAFT with manual score on BEH01 (must not be overwritten by auto sync)
    draft1 = await EediPerformanceService.create_or_update_draft(
        participant_id=student_id,
        trainer_id=trainer_id,
        course_id=course_id,
        semester=3,
        manual_parameter_scores={"BEH01": 4.5, "CAR01": 4.0},
        trainer_notes="Initial draft observation",
        institution_id=inst_id,
        department_id=dept_id,
        reason="initial_trainer_entry",
    )
    assert draft1["evaluation_state"] == "DRAFT"
    assert draft1["version_number"] == 1
    assert draft1["is_locked"] is False

    # 3. Automatic sync event for all 8 pillars + duplicate event protection
    ev_key = f"quiz_attempt:{uuid.uuid4()}"
    eight_pillar_evidence = {
        "BEH01": 1.0,  # Should NOT overwrite manual 4.5!
        "BEH02": 4.0,
        "CAR02": 3.5,
        "COM01": 4.0,
        "CNF01": 4.0,
        "INT01": 3.5,
        "LDR01": 4.5,
        "PRB01": 4.0,
        "TEC01": 4.5,
    }
    sync1 = await EediPerformanceService.process_sync_event(
        idempotency_key=ev_key,
        source_module="quiz",
        source_record_id=ev_key,
        participant_user_id=student_id,
        semester=3,
        parameter_evidence=eight_pillar_evidence,
        score_source="AUTOMATIC",
    )
    assert sync1["status"] == "SUCCEEDED"
    assert sync1["duplicate"] is False
    assert sync1["ledgerWritten"] == 9

    # Repeat same idempotency key -> no double-counting
    sync_dup = await EediPerformanceService.process_sync_event(
        idempotency_key=ev_key,
        source_module="quiz",
        source_record_id=ev_key,
        participant_user_id=student_id,
        semester=3,
        parameter_evidence=eight_pillar_evidence,
        score_source="AUTOMATIC",
    )
    assert sync_dup["duplicate"] is True

    # Verify BEH01 manual score 4.5 was NOT overwritten by automatic 1.0, and all 8 pillars populated
    async with get_pg_connection() as conn:
        beh01 = await conn.fetchrow(
            "SELECT score, score_source FROM evaluation_parameter_scores WHERE evaluation_id = $1 AND parameter_code = 'BEH01'",
            draft1["id"],
        )
        pillar_count = await conn.fetchval(
            "SELECT COUNT(*) FROM evaluation_pillar_scores WHERE evaluation_id = $1",
            draft1["id"],
        )
    assert float(beh01["score"]) == 4.5
    assert beh01["score_source"] == "MANUAL"
    assert pillar_count == 8

    # 4. Retry & failure recovery
    fail_key = f"game_attempt:{uuid.uuid4()}"
    with pytest.raises(ValidationError):
        await EediPerformanceService.process_sync_event(
            idempotency_key=fail_key,
            source_module="game",
            source_record_id=fail_key,
            participant_user_id=student_id,
            semester=3,
            parameter_evidence={"BAD_CODE": 3.0},
        )
    # Retry with valid data
    retry_res = await EediPerformanceService.process_sync_event(
        idempotency_key=fail_key,
        source_module="game",
        source_record_id=fail_key,
        participant_user_id=student_id,
        semester=3,
        parameter_evidence={"COM02": 4.2},
        retry_failed=True,
    )
    assert retry_res["status"] == "SUCCEEDED"

    # 5. Submit & Lock v1 -> immutable
    locked_v1 = await EediPerformanceService.submit_and_lock_evaluation(
        evaluation_id=draft1["id"],
        trainer_id=trainer_id,
    )
    assert locked_v1["evaluation_state"] == "LOCKED"
    assert locked_v1["is_locked"] is True
    with pytest.raises(Conflict):
        await EediPerformanceService.submit_and_lock_evaluation(evaluation_id=draft1["id"], trainer_id=trainer_id)

    # 6. Revision workflow: LOCKED -> REVISION_REQUESTED -> new DRAFT v2 -> REVISED -> LOCKED
    draft_v2 = await EediPerformanceService.request_revision(
        evaluation_id=draft1["id"],
        trainer_id=trainer_id,
        reason="Update presentation score",
    )
    assert draft_v2["version_number"] == 2
    assert draft_v2["parent_evaluation_id"] == draft1["id"]
    assert draft_v2["is_locked"] is False

    # Update manual score on v2 & lock v2
    await EediPerformanceService.create_or_update_draft(
        participant_id=student_id,
        trainer_id=trainer_id,
        course_id=course_id,
        semester=3,
        manual_parameter_scores={"BEH01": 5.0},
        reason="revised_score",
    )
    locked_v2 = await EediPerformanceService.submit_and_lock_evaluation(
        evaluation_id=draft_v2["id"],
        trainer_id=trainer_id,
    )
    assert locked_v2["transition"] == "DRAFT -> REVISED -> LOCKED"

    # 7. Reuse v2 into new independent DRAFT v3 without modifying v1 or v2
    draft_v3 = await EediPerformanceService.reuse_evaluation_as_draft(
        source_evaluation_id=locked_v2["id"],
        trainer_id=trainer_id,
    )
    assert draft_v3["version_number"] == 3
    assert draft_v3["reused_from_evaluation_id"] == locked_v2["id"]

    async with get_pg_connection() as conn:
        v1_state = await conn.fetchrow("SELECT evaluation_state, is_locked FROM eedi_evaluations WHERE id = $1", draft1["id"])
        audit_cnt = await conn.fetchval("SELECT COUNT(*) FROM evaluation_score_audit_logs WHERE participant_user_id = $1", student_id)
        assert v1_state["evaluation_state"] == "REVISION_REQUESTED"
        assert v1_state["is_locked"] is True
        assert audit_cnt >= 3

        # Cleanup synthetic test rows
        await conn.execute("DELETE FROM eedi_sync_events WHERE participant_user_id = $1", student_id)
        await conn.execute("DELETE FROM eedi_score_ledger WHERE participant_user_id = $1", student_id)
        await conn.execute("DELETE FROM eedi_evaluations WHERE participant_user_id = $1", student_id)
        await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [trainer_id, student_id])
        await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
        await conn.execute("DELETE FROM departments WHERE id = $1", dept_id)
        await conn.execute("DELETE FROM institutions WHERE id = $1", inst_id)
