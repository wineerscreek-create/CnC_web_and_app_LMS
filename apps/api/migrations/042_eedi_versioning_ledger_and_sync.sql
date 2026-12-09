-- Migration 042: Immutable EEDI Evaluation Versioning, Score Provenance Ledger,
-- Idempotent Event Synchronization, and Manual Score Audit Logs

-- 1. Extend eedi_evaluations for immutable versioning
ALTER TABLE eedi_evaluations
    ADD COLUMN IF NOT EXISTS version_number INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS parent_evaluation_id UUID REFERENCES eedi_evaluations(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reused_from_evaluation_id UUID REFERENCES eedi_evaluations(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS evaluation_state VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS calculation_version VARCHAR(32) NOT NULL DEFAULT 'eedi-v1',
    ADD COLUMN IF NOT EXISTS locked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS revision_requested_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS revision_reason TEXT;

-- Backfill existing 91 evaluations safely without mutating scores or timestamps
UPDATE eedi_evaluations
SET evaluation_state = CASE WHEN status = 'COMPLETED' THEN 'LOCKED' ELSE 'DRAFT' END,
    is_locked = (status = 'COMPLETED'),
    locked_at = CASE WHEN status = 'COMPLETED' THEN COALESCE(submitted_at, updated_at) ELSE NULL END,
    calculation_version = COALESCE(calculation_version, 'eedi-v1')
WHERE evaluation_state = 'DRAFT' AND (status = 'COMPLETED' OR is_locked = FALSE);

-- Replace single-row-per-semester constraint with active-draft-only unique index
ALTER TABLE eedi_evaluations DROP CONSTRAINT IF EXISTS uq_eval_participant_course_semester;
DROP INDEX IF EXISTS uq_eval_participant_course_semester;

CREATE UNIQUE INDEX IF NOT EXISTS uq_eedi_eval_active_draft
    ON eedi_evaluations (
        participant_user_id,
        COALESCE(course_id, '00000000-0000-0000-0000-000000000000'::uuid),
        semester
    )
    WHERE evaluation_state = 'DRAFT' AND is_locked = FALSE;

CREATE INDEX IF NOT EXISTS idx_eedi_eval_version_lookup
    ON eedi_evaluations (participant_user_id, course_id, semester, version_number DESC);

-- 2. Extend evaluation_parameter_scores with provenance
ALTER TABLE evaluation_parameter_scores
    ADD COLUMN IF NOT EXISTS score_source VARCHAR(32) NOT NULL DEFAULT 'MANUAL',
    ADD COLUMN IF NOT EXISTS entered_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS source_module VARCHAR(64),
    ADD COLUMN IF NOT EXISTS source_record_id VARCHAR(128),
    ADD COLUMN IF NOT EXISTS calculation_version VARCHAR(32) NOT NULL DEFAULT 'eedi-v1',
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- 3. Immutable Score Provenance Ledger (one idempotent row per source event + parameter)
CREATE TABLE IF NOT EXISTS eedi_score_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    participant_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    semester INTEGER NOT NULL DEFAULT 3,
    parameter_code VARCHAR(32) NOT NULL REFERENCES evaluation_parameters(code) ON DELETE RESTRICT,
    pillar VARCHAR(64) NOT NULL,
    raw_score NUMERIC(8,2) NOT NULL,
    max_score NUMERIC(8,2) NOT NULL DEFAULT 5.0,
    normalized_pct NUMERIC(6,2) NOT NULL,
    score_source VARCHAR(32) NOT NULL,
    source_module VARCHAR(64) NOT NULL,
    source_record_id VARCHAR(128) NOT NULL,
    idempotency_key VARCHAR(255) NOT NULL UNIQUE,
    calculation_version VARCHAR(32) NOT NULL DEFAULT 'eedi-v1',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    scored_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_eedi_ledger_student_param
    ON eedi_score_ledger (participant_user_id, semester, parameter_code, scored_at DESC);

-- 4. Event Synchronization Tracking (transactional idempotency + retry/failure monitoring)
CREATE TABLE IF NOT EXISTS eedi_sync_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    idempotency_key VARCHAR(255) NOT NULL UNIQUE,
    source_module VARCHAR(64) NOT NULL,
    source_record_id VARCHAR(128) NOT NULL,
    participant_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    semester INTEGER NOT NULL DEFAULT 3,
    status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_eedi_sync_events_status
    ON eedi_sync_events (status, updated_at DESC);

-- 5. Manual Score Change Audit Log
CREATE TABLE IF NOT EXISTS evaluation_score_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evaluation_id UUID NOT NULL REFERENCES eedi_evaluations(id) ON DELETE CASCADE,
    participant_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    parameter_code VARCHAR(32) NOT NULL REFERENCES evaluation_parameters(code) ON DELETE RESTRICT,
    old_score NUMERIC(8,2),
    new_score NUMERIC(8,2) NOT NULL,
    score_source VARCHAR(32) NOT NULL DEFAULT 'MANUAL',
    reason TEXT,
    performed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_eval_score_audit_eval
    ON evaluation_score_audit_logs (evaluation_id, created_at DESC);
