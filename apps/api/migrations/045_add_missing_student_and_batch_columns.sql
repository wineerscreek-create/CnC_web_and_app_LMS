-- 045: add columns the application code already uses but no earlier migration created.
--
-- Found in Phase 1 by building an empty database from migrations 000-044 and running
-- the test suite. Additive only: every statement is ADD COLUMN IF NOT EXISTS, so a
-- database that already has these columns is left exactly as it is.
--
--   student_profiles.current_semester  - read by EEDI dashboards/exports, written by
--                                        the student import (also added to 000 so that
--                                        migration 016 works on a fresh database)
--   student_profiles.is_hosteler       - read by the trainer evaluation workspace
--   batches.capacity                   - read/written by admin batch management and import

ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS current_semester INT DEFAULT 1;
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS is_hosteler BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE batches ADD COLUMN IF NOT EXISTS capacity INT;
