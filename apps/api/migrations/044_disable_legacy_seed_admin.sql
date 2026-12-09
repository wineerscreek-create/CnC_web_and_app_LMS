-- Migration 044: Disable the legacy seeded Super Admin account
-- Description:
-- 000_base_schema.sql used to seed a SUPER_ADMIN account (admin@eedilms.app)
-- with a password hash committed to the repository. That seed has been removed,
-- so new databases never contain it. This migration closes the gap on databases
-- that were created before the removal.
--
-- Scope (deliberately narrow):
--   * Touches only the row whose email is exactly 'admin@eedilms.app'.
--   * Sets status to DISABLED (the value the Operations Center check CHK-009
--     expects); it does not delete the row, change its password or role.
--   * Leaves every other user, including every other SUPER_ADMIN, untouched.
--   * On a new database the row does not exist and this is a no-op.

UPDATE users
SET status = 'DISABLED'::record_status_enum,
    updated_at = NOW()
WHERE email = 'admin@eedilms.app'
  AND status::text <> 'DISABLED';
