-- Migration 050: Game Management System & Optional Student Game Feedback
-- Target: PostgreSQL 18 (apply locally only; requires explicit approval before production Neon)
-- Strictly additive, idempotent, and backward-compatible. Never alters historical attempts or EEDI records.

-- 1. Extend game_assignments with nullable lifecycle/threshold columns.
--    IMPORTANT: pass_score is intentionally NULLABLE with NO default so historical
--    assignments created before this migration are never retroactively classified.
ALTER TABLE game_assignments
    ADD COLUMN IF NOT EXISTS start_date TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pass_score NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS ended_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS ended_by UUID REFERENCES users(id) ON DELETE SET NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_game_assignments_status') THEN
        ALTER TABLE game_assignments
            ADD CONSTRAINT chk_game_assignments_status
            CHECK (status IN ('SCHEDULED', 'ACTIVE', 'ENDED', 'ARCHIVED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_game_assignments_pass_score') THEN
        ALTER TABLE game_assignments
            ADD CONSTRAINT chk_game_assignments_pass_score
            CHECK (pass_score IS NULL OR (pass_score >= 0 AND pass_score <= 100));
    END IF;
END $$;

-- 2. Optional student feedback table (mirrors 031_quiz_feedback_system.sql).
--    Unique per attempt_id so multi-attempt students can leave attempt-specific feedback.
CREATE TABLE IF NOT EXISTS game_feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    institution_id UUID REFERENCES institutions(id) ON DELETE SET NULL,
    game_id UUID NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    assignment_id UUID REFERENCES game_assignments(id) ON DELETE SET NULL,
    attempt_id UUID NOT NULL REFERENCES game_attempts(id) ON DELETE CASCADE,
    participant_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    overall_rating INT NOT NULL CHECK (overall_rating BETWEEN 1 AND 5),
    difficulty VARCHAR(32) NOT NULL CHECK (difficulty IN ('Easy', 'Moderate', 'Difficult')),
    question_quality_rating INT NOT NULL CHECK (question_quality_rating BETWEEN 1 AND 5),
    time_management VARCHAR(32) NOT NULL CHECK (time_management IN ('Sufficient', 'Insufficient')),
    written_feedback VARCHAR(2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_game_feedback_attempt UNIQUE (attempt_id)
);

-- 3. Performance indexes for assignment dashboards, rosters, and feedback queries
CREATE INDEX IF NOT EXISTS ix_game_attempts_assignment_participant
    ON game_attempts (assignment_id, participant_user_id, status);
CREATE INDEX IF NOT EXISTS ix_game_assignments_trainer_status
    ON game_assignments (trainer_user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_game_feedback_assignment
    ON game_feedback (assignment_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_game_feedback_assignment_user
    ON game_feedback (assignment_id, participant_user_id);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cnc_lms_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON game_feedback TO cnc_lms_app;
    END IF;
END $$;

-- Rollback (manual, only if reverting 050 before production feedback is stored):
-- DROP INDEX IF EXISTS ix_game_feedback_assignment_user;
-- DROP INDEX IF EXISTS ix_game_feedback_assignment;
-- DROP INDEX IF EXISTS ix_game_assignments_trainer_status;
-- DROP INDEX IF EXISTS ix_game_attempts_assignment_participant;
-- DROP TABLE IF EXISTS game_feedback;
-- ALTER TABLE game_assignments DROP CONSTRAINT IF EXISTS chk_game_assignments_pass_score;
-- ALTER TABLE game_assignments DROP CONSTRAINT IF EXISTS chk_game_assignments_status;
-- ALTER TABLE game_assignments DROP COLUMN IF EXISTS ended_by, DROP COLUMN IF EXISTS ended_at, DROP COLUMN IF EXISTS pass_score, DROP COLUMN IF EXISTS start_date;
