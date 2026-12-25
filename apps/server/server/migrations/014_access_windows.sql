-- Keep state_read for older servers during rollback.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS access_windows jsonb NOT NULL DEFAULT '{}';
