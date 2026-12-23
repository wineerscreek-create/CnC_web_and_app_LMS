-- Migration 051: Semester Lifecycle Management System
-- Additive, idempotent, backward-compatible extension of the existing course scheme,
-- batch, enrollment, and fee-payment architecture.
-- Preserves all existing 4-year batches, enrollments, students, assessments, and payments.
-- DO NOT split batches by semester.

-- 1. Extend course_semester_configs with lifecycle fields & allow unactivated schedules (NULL dates)
ALTER TABLE course_semester_configs
    ADD COLUMN IF NOT EXISTS upgrade_eligibility_date DATE,
    ADD COLUMN IF NOT EXISTS status VARCHAR(24) NOT NULL DEFAULT 'DRAFT',
    ADD COLUMN IF NOT EXISTS auto_progression_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS fee_required BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS notes TEXT;

ALTER TABLE course_semester_configs
    ALTER COLUMN start_date DROP NOT NULL,
    ALTER COLUMN end_date DROP NOT NULL;

DO $$ BEGIN
    ALTER TABLE course_semester_configs
        ADD CONSTRAINT chk_csc_status
        CHECK (status IN ('DRAFT', 'UPCOMING', 'ACTIVE', 'EXPIRED', 'COMPLETED'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    ALTER TABLE course_semester_configs
        ADD CONSTRAINT chk_csc_dates
        CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- 2. Priority-resolved semester schedules (STUDENT > BATCH > COURSE) without splitting batches
CREATE TABLE IF NOT EXISTS semester_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    semester_number INT NOT NULL CHECK (semester_number BETWEEN 1 AND 8),
    scope_type VARCHAR(16) NOT NULL CHECK (scope_type IN ('STUDENT', 'BATCH', 'COURSE')),
    institution_id UUID REFERENCES institutions(id) ON DELETE SET NULL,
    batch_id UUID REFERENCES batches(id) ON DELETE CASCADE,
    student_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    start_date DATE,
    end_date DATE,
    upgrade_eligibility_date DATE,
    status VARCHAR(24) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT', 'UPCOMING', 'ACTIVE', 'EXPIRED', 'COMPLETED')),
    auto_progression_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    fee_required BOOLEAN NOT NULL DEFAULT TRUE,
    fee_amount NUMERIC(10,2),
    fee_exempt BOOLEAN NOT NULL DEFAULT FALSE,
    fee_exempt_reason TEXT,
    reopened_until TIMESTAMPTZ,
    notes TEXT,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_sem_sched_dates CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date),
    CONSTRAINT chk_sem_sched_scope_target CHECK (
        (scope_type = 'COURSE' AND batch_id IS NULL AND student_user_id IS NULL) OR
        (scope_type = 'BATCH' AND batch_id IS NOT NULL AND student_user_id IS NULL) OR
        (scope_type = 'STUDENT' AND student_user_id IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_sem_sched_course
    ON semester_schedules (course_id, semester_number)
    WHERE scope_type = 'COURSE';

CREATE UNIQUE INDEX IF NOT EXISTS uq_sem_sched_batch
    ON semester_schedules (course_id, semester_number, batch_id)
    WHERE scope_type = 'BATCH';

CREATE UNIQUE INDEX IF NOT EXISTS uq_sem_sched_student
    ON semester_schedules (course_id, semester_number, student_user_id)
    WHERE scope_type = 'STUDENT';

CREATE INDEX IF NOT EXISTS idx_sem_sched_lookup
    ON semester_schedules (course_id, semester_number, scope_type, status);

CREATE INDEX IF NOT EXISTS idx_sem_sched_student
    ON semester_schedules (student_user_id, semester_number)
    WHERE student_user_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_sem_sched_batch
    ON semester_schedules (batch_id, semester_number)
    WHERE batch_id IS NOT NULL;

-- 3. Immutable semester progression & override audit log
CREATE TABLE IF NOT EXISTS semester_progression_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    enrollment_id UUID REFERENCES enrollments(id) ON DELETE CASCADE,
    student_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    institution_id UUID REFERENCES institutions(id) ON DELETE SET NULL,
    batch_id UUID REFERENCES batches(id) ON DELETE SET NULL,
    course_id UUID REFERENCES courses(id) ON DELETE SET NULL,
    from_semester INT,
    to_semester INT,
    action VARCHAR(40) NOT NULL,
    previous_state JSONB DEFAULT '{}'::jsonb,
    new_state JSONB DEFAULT '{}'::jsonb,
    payment_id UUID REFERENCES payments(id) ON DELETE SET NULL,
    actor_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    actor_role VARCHAR(32),
    reason TEXT,
    idempotency_key VARCHAR(160) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sem_prog_events_student
    ON semester_progression_events (student_user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_sem_prog_events_inst
    ON semester_progression_events (institution_id, created_at DESC);

-- 4. Least-privilege application role grants (idempotent; skipped if role absent in CI/local)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cnc_lms_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON semester_schedules TO cnc_lms_app;
        GRANT SELECT, INSERT ON semester_progression_events TO cnc_lms_app;
    END IF;
END $$;

-- Rollback considerations (manual, do not run automatically):
-- DROP TABLE IF EXISTS semester_progression_events;
-- DROP TABLE IF EXISTS semester_schedules;
-- ALTER TABLE course_semester_configs
--     DROP CONSTRAINT IF EXISTS chk_csc_dates,
--     DROP CONSTRAINT IF EXISTS chk_csc_status,
--     DROP COLUMN IF EXISTS notes,
--     DROP COLUMN IF EXISTS fee_required,
--     DROP COLUMN IF EXISTS auto_progression_enabled,
--     DROP COLUMN IF EXISTS status,
--     DROP COLUMN IF EXISTS upgrade_eligibility_date;
