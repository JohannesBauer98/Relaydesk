CREATE TABLE IF NOT EXISTS hosts(
 id serial PRIMARY KEY, name text NOT NULL UNIQUE, digest text NOT NULL UNIQUE,
 enabled boolean NOT NULL DEFAULT true, last_seen timestamptz,
 max_starts integer NOT NULL, max_running integer NOT NULL,
 targets jsonb NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS power(
 agent_id integer PRIMARY KEY REFERENCES agents, host_id integer NOT NULL REFERENCES hosts,
 target text NOT NULL, fingerprint text NOT NULL, UNIQUE(host_id,target),
 auto_start boolean NOT NULL, auto_resume boolean NOT NULL,
 idle_action text NOT NULL, idle_minutes integer NOT NULL, startup_timeout integer NOT NULL,
 status text NOT NULL DEFAULT 'unknown', phase text, run_id bigint REFERENCES runs,
 command text UNIQUE, operation text, deadline timestamptz, owned_since timestamptz);
CREATE UNIQUE INDEX IF NOT EXISTS preparing_run ON power(run_id) WHERE phase IN ('starting','waiting');
ALTER TABLE agents ADD COLUMN IF NOT EXISTS readiness text;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS poll_mode text;
CREATE INDEX IF NOT EXISTS worker_history ON runs(agent_id,started_at DESC);
GRANT USAGE ON SEQUENCE hosts_id_seq TO rd_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON hosts TO rd_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON power TO rd_app;
