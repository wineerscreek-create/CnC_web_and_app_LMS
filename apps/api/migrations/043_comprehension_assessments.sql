-- Phase 2 (Closing): Reading & Audiobook/Listening Comprehension Assessments -> EEDI Evidence
-- Additive, reversible migration.

CREATE TABLE IF NOT EXISTS comprehension_assessments (
    id UUID PRIMARY KEY,
    ebook_id UUID REFERENCES ebooks(id) ON DELETE SET NULL,
    institution_id UUID REFERENCES institutions(id) ON DELETE SET NULL,
    batch_id UUID REFERENCES batches(id) ON DELETE SET NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    assessment_type TEXT NOT NULL CHECK (assessment_type IN ('READING', 'LISTENING')),
    audio_url TEXT,
    reading_passage TEXT,
    questions JSONB NOT NULL DEFAULT '[]'::jsonb,
    target_parameter_code TEXT NOT NULL REFERENCES evaluation_parameters(code),
    pass_percentage NUMERIC(5,2) NOT NULL DEFAULT 60.00,
    is_published BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_comp_assess_batch ON comprehension_assessments(batch_id, assessment_type, is_published);
CREATE INDEX IF NOT EXISTS ix_comp_assess_inst ON comprehension_assessments(institution_id, assessment_type);

CREATE TABLE IF NOT EXISTS comprehension_attempts (
    id UUID PRIMARY KEY,
    assessment_id UUID NOT NULL REFERENCES comprehension_assessments(id) ON DELETE CASCADE,
    participant_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    semester INTEGER NOT NULL DEFAULT 3,
    consumed_content BOOLEAN NOT NULL DEFAULT FALSE,
    consumed_at TIMESTAMPTZ,
    answers JSONB NOT NULL DEFAULT '{}'::jsonb,
    earned_marks NUMERIC(8,2),
    possible_marks NUMERIC(8,2),
    percentage NUMERIC(5,2),
    passed BOOLEAN,
    evidence_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    eedi_synced BOOLEAN NOT NULL DEFAULT FALSE,
    submitted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (assessment_id, participant_user_id)
);

CREATE INDEX IF NOT EXISTS ix_comp_attempts_user ON comprehension_attempts(participant_user_id, submitted_at DESC);
