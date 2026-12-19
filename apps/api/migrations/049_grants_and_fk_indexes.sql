-- Migration 049: Formalize ai_chat_conversations, FK/Semester Indexes & Least-Privilege Grants
-- Target: PostgreSQL 18 (apply locally first; requires explicit approval before production Neon)

CREATE TABLE IF NOT EXISTS ai_chat_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL,
    role VARCHAR(50) NOT NULL,
    query TEXT NOT NULL,
    response TEXT NOT NULL,
    execution_mode VARCHAR(50),
    provider VARCHAR(50),
    provider_status VARCHAR(50),
    blocker TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_chat_conversations_user_created
    ON ai_chat_conversations (user_id, created_at DESC);

-- Enrollment semester synchronization index (safe & idempotent)
CREATE INDEX IF NOT EXISTS idx_enrollment_periods_participant_sem
    ON enrollment_periods (participant_user_id, semester);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'enrollments' AND column_name = 'current_semester'
    ) THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS idx_enrollments_participant_current_sem ON enrollments (participant_user_id, current_semester)';
    END IF;

    -- Transfer ownership of ai_chat_conversations to cnc_lms_migrator if present
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cnc_lms_migrator') THEN
        ALTER TABLE ai_chat_conversations OWNER TO cnc_lms_migrator;
    END IF;

    -- Ensure runtime role cnc_lms_app has required DML grants
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cnc_lms_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON ai_chat_conversations TO cnc_lms_app;
        IF to_regclass('public.ebooks') IS NOT NULL THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON ebooks TO cnc_lms_app;
        END IF;
        IF to_regclass('public.ebook_publish_requests') IS NOT NULL THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON ebook_publish_requests TO cnc_lms_app;
        END IF;
    END IF;
END $$;

-- Rollback (manual, only if reverting 049):
-- DROP INDEX IF EXISTS idx_enrollments_participant_current_sem;
-- DROP INDEX IF EXISTS idx_enrollment_periods_participant_sem;
-- DROP INDEX IF EXISTS idx_ai_chat_conversations_user_created;
-- DROP TABLE IF EXISTS ai_chat_conversations;
