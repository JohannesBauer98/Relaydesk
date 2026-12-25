ALTER TABLE agents ADD COLUMN IF NOT EXISTS agent_version text;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS path_filter boolean NOT NULL DEFAULT false;
