-- Migration 048: Service Requests & Career / Recruitment Workflow
-- Target: PostgreSQL 18 (apply locally first; requires explicit approval before production Neon)

CREATE TABLE IF NOT EXISTS service_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    tracking_code VARCHAR(32) NOT NULL UNIQUE,
    requester_name VARCHAR(160) NOT NULL,
    requester_email VARCHAR(255) NOT NULL,
    phone VARCHAR(40),
    organization VARCHAR(200),
    service_category VARCHAR(60) NOT NULL,
    title VARCHAR(220) NOT NULL,
    description TEXT NOT NULL,
    budget_range VARCHAR(80),
    timeline VARCHAR(80),
    status VARCHAR(30) NOT NULL DEFAULT 'SUBMITTED',
    assigned_to_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    admin_notes TEXT,
    admin_response TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_service_requests_email ON service_requests (LOWER(requester_email));
CREATE INDEX IF NOT EXISTS idx_service_requests_status ON service_requests (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_service_requests_user ON service_requests (user_id);
CREATE INDEX IF NOT EXISTS idx_service_requests_assigned ON service_requests (assigned_to_user_id);

CREATE TABLE IF NOT EXISTS job_postings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug VARCHAR(140) NOT NULL UNIQUE,
    title VARCHAR(200) NOT NULL,
    department VARCHAR(120) NOT NULL,
    location VARCHAR(160) NOT NULL,
    employment_type VARCHAR(60) NOT NULL,
    experience_level VARCHAR(80) NOT NULL,
    salary_range VARCHAR(100),
    description TEXT NOT NULL,
    eligibility_criteria TEXT,
    required_skills JSONB NOT NULL DEFAULT '[]'::jsonb,
    openings_count INTEGER NOT NULL DEFAULT 1,
    application_deadline DATE,
    status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_job_postings_status ON job_postings (status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_job_postings_created_by ON job_postings (created_by);

CREATE TABLE IF NOT EXISTS job_applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES job_postings(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    tracking_code VARCHAR(32) NOT NULL UNIQUE,
    candidate_name VARCHAR(160) NOT NULL,
    candidate_email VARCHAR(255) NOT NULL,
    phone VARCHAR(40),
    portfolio_url TEXT,
    resume_storage_key TEXT,
    resume_filename VARCHAR(255),
    cover_letter TEXT,
    experience_years NUMERIC(4,1) DEFAULT 0,
    current_stage VARCHAR(30) NOT NULL DEFAULT 'APPLIED',
    offer_status VARCHAR(30),
    onboarding_status VARCHAR(30),
    reviewer_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_job_applications_job ON job_applications (job_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_job_applications_email ON job_applications (LOWER(candidate_email));
CREATE INDEX IF NOT EXISTS idx_job_applications_user ON job_applications (user_id);

CREATE TABLE IF NOT EXISTS interview_rounds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL REFERENCES job_applications(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL DEFAULT 1,
    round_name VARCHAR(140) NOT NULL,
    interviewer_name VARCHAR(160) NOT NULL,
    interviewer_email VARCHAR(255),
    scheduled_at TIMESTAMPTZ,
    meeting_link TEXT,
    mode VARCHAR(40) NOT NULL DEFAULT 'ONLINE',
    status VARCHAR(30) NOT NULL DEFAULT 'SCHEDULED',
    score NUMERIC(5,2),
    feedback TEXT,
    recommendation VARCHAR(30),
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_interview_rounds_app ON interview_rounds (application_id, round_number);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_service_requests_status') THEN
        ALTER TABLE service_requests ADD CONSTRAINT chk_service_requests_status
            CHECK (status IN ('SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'IN_PROGRESS', 'COMPLETED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_job_postings_status') THEN
        ALTER TABLE job_postings ADD CONSTRAINT chk_job_postings_status
            CHECK (status IN ('DRAFT', 'OPEN', 'PAUSED', 'CLOSED', 'ARCHIVED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_job_applications_stage') THEN
        ALTER TABLE job_applications ADD CONSTRAINT chk_job_applications_stage
            CHECK (current_stage IN ('APPLIED', 'SCREENING', 'INTERVIEWING', 'SELECTED', 'OFFERED', 'HIRED', 'REJECTED', 'WITHDRAWN'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_job_applications_offer_status') THEN
        ALTER TABLE job_applications ADD CONSTRAINT chk_job_applications_offer_status
            CHECK (offer_status IS NULL OR offer_status IN ('PENDING', 'SENT', 'ACCEPTED', 'DECLINED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_job_applications_onboarding_status') THEN
        ALTER TABLE job_applications ADD CONSTRAINT chk_job_applications_onboarding_status
            CHECK (onboarding_status IS NULL OR onboarding_status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_interview_rounds_status') THEN
        ALTER TABLE interview_rounds ADD CONSTRAINT chk_interview_rounds_status
            CHECK (status IN ('SCHEDULED', 'COMPLETED', 'CANCELLED', 'NO_SHOW'));
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cnc_lms_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON service_requests, job_postings, job_applications, interview_rounds TO cnc_lms_app;
    END IF;
END $$;

-- Rollback (manual, only if reverting 048 before production usage):
-- DROP TABLE IF EXISTS interview_rounds, job_applications, job_postings, service_requests;
