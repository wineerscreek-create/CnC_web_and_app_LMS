-- 047: Add columns the application code already reads/writes but that no
-- earlier migration created. Found by comparing SQL in app/ with migrations.
-- Additive only: every statement is ADD COLUMN IF NOT EXISTS, so it is safe
-- on a fresh database and on one where the columns were added by hand.

-- Payments: student payment submission (receipt, UPI id, metadata) and
-- admin refunds (payment_repo.create_payment / refund_payment).
ALTER TABLE payments ADD COLUMN IF NOT EXISTS receipt_url TEXT;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS payer_upi_id VARCHAR(128);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_amount NUMERIC(10,2);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_reason TEXT;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_ref VARCHAR(128);
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refunded_at TIMESTAMPTZ;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refunded_by UUID REFERENCES users(id) ON DELETE SET NULL;

-- Training sessions created from a course (learning_content_repo).
-- is_published defaults to TRUE, matching the trainer API default.
ALTER TABLE training_sessions ADD COLUMN IF NOT EXISTS course_id UUID REFERENCES courses(id) ON DELETE SET NULL;
ALTER TABLE training_sessions ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE training_sessions ADD COLUMN IF NOT EXISTS meeting_link TEXT;
ALTER TABLE training_sessions ADD COLUMN IF NOT EXISTS meeting_password TEXT;
CREATE INDEX IF NOT EXISTS idx_training_sessions_course ON training_sessions(course_id);

-- Game assignment notes (game_repo.create_assignment).
ALTER TABLE game_assignments ADD COLUMN IF NOT EXISTS notes TEXT;

-- Ebook publish request timestamps (student router insert).
ALTER TABLE ebook_publish_requests ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW();

-- Student section, written by the bulk student import (import_service).
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS section VARCHAR(50);
