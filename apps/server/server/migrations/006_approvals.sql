-- Inherit workflow/run workspace isolation and existing row-level policies.
ALTER TABLE workflows ADD COLUMN IF NOT EXISTS approval jsonb;
ALTER TABLE workflows ADD COLUMN IF NOT EXISTS approval_owner int REFERENCES users;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS preparation_hash text;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS approval jsonb;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS approval_until timestamptz;
CREATE INDEX IF NOT EXISTS approval_due ON runs(approval_until)
 WHERE status='awaiting_approval' OR (status='queued' AND approval IS NOT NULL);
