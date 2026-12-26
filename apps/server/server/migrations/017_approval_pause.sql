-- Old agents can continue taking ordinary work during a rolling upgrade.
ALTER TABLE agents ADD COLUMN IF NOT EXISTS approval_pause boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS reserved_desktop ON runs(agent_id)
  WHERE status='running' OR (status='awaiting_approval' AND lease IS NOT NULL);
