-- Migration 041: Student Master Import Snapshots, Excel Assessment Preservation,
-- Payment Cleanup Audit, and Centralized Account Access / Freeze Control

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS account_access_status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    ADD COLUMN IF NOT EXISTS activation_source VARCHAR(64) DEFAULT 'SYSTEM',
    ADD COLUMN IF NOT EXISTS deactivation_reason TEXT,
    ADD COLUMN IF NOT EXISTS manual_override_locked BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS access_updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS access_updated_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_users_account_access_status
    ON users (account_access_status)
    WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS account_access_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    previous_access_status VARCHAR(32),
    new_access_status VARCHAR(32) NOT NULL,
    previous_payment_status VARCHAR(32),
    new_payment_status VARCHAR(32),
    activation_source VARCHAR(64) NOT NULL DEFAULT 'SYSTEM',
    reason TEXT,
    performed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_account_access_audit_user_created
    ON account_access_audit_logs (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS excel_import_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_filename VARCHAR(255) NOT NULL,
    source_sha256 VARCHAR(64) NOT NULL,
    institution_id UUID REFERENCES institutions(id) ON DELETE SET NULL,
    total_rows INTEGER NOT NULL DEFAULT 0,
    imported_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    unresolved_rows JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_rows JSONB NOT NULL DEFAULT '[]'::jsonb,
    imported_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS student_excel_assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    student_profile_id UUID REFERENCES student_profiles(id) ON DELETE SET NULL,
    batch_id UUID REFERENCES batches(id) ON DELETE SET NULL,
    snapshot_id UUID REFERENCES excel_import_snapshots(id) ON DELETE SET NULL,
    semester INTEGER NOT NULL DEFAULT 3,
    source_sheet VARCHAR(64) NOT NULL,
    source_row INTEGER NOT NULL,
    roll_number VARCHAR(64) NOT NULL,
    student_name VARCHAR(255) NOT NULL,
    is_hosteler BOOLEAN NOT NULL DEFAULT FALSE,
    excel_fee_status VARCHAR(32) NOT NULL,
    attendance_raw NUMERIC(8,2),
    attendance_out_of_10 NUMERIC(8,2),
    mid_sem_out_of_15 NUMERIC(8,2),
    mid_sem_out_of_10 NUMERIC(8,2),
    written_assessment_100 NUMERIC(8,2),
    soft_skill_notebook VARCHAR(64),
    cv_status VARCHAR(64),
    self_awareness VARCHAR(64),
    confidence_level VARCHAR(64),
    interpersonal_level VARCHAR(64),
    team_work NUMERIC(6,2),
    innovation NUMERIC(6,2),
    problem_solving NUMERIC(6,2),
    grooming NUMERIC(6,2),
    presentation_total NUMERIC(6,2),
    trainer_feedback TEXT,
    raw_row_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, semester, source_sheet)
);

CREATE INDEX IF NOT EXISTS idx_student_excel_assessments_roll
    ON student_excel_assessments (roll_number);

CREATE INDEX IF NOT EXISTS idx_student_excel_assessments_batch
    ON student_excel_assessments (batch_id, semester);

CREATE TABLE IF NOT EXISTS payment_cleanup_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_tag VARCHAR(128) NOT NULL,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    roll_number VARCHAR(64) NOT NULL,
    student_name VARCHAR(255) NOT NULL,
    deleted_payment_id UUID NOT NULL,
    previous_status VARCHAR(32),
    amount NUMERIC(12,2),
    payment_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    reason TEXT NOT NULL,
    performed_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
