CREATE TABLE IF NOT EXISTS users(
 id serial PRIMARY KEY, username text UNIQUE NOT NULL, password_hash text NOT NULL,
 role text NOT NULL CHECK(role IN ('admin','operator','viewer')), enabled boolean DEFAULT true NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
 digest text PRIMARY KEY, user_id int REFERENCES users NOT NULL, expires timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS login_limits(
 username text PRIMARY KEY, attempts integer NOT NULL, since timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS agents(
 id serial PRIMARY KEY, name text NOT NULL, platform text NOT NULL,
 digest text UNIQUE NOT NULL, enabled boolean DEFAULT true NOT NULL, last_seen timestamptz);
ALTER TABLE agents ADD COLUMN IF NOT EXISTS deleted boolean NOT NULL DEFAULT false;
ALTER TABLE agents DROP COLUMN IF EXISTS mode;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS apps_reported_at timestamptz;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS approved_apps jsonb NOT NULL DEFAULT '[]';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS desktop_readiness text;
-- Legacy console grants are not evidence of local consent.
UPDATE agents SET approved_apps='[]',desktop_readiness=NULL
 WHERE apps_reported_at IS NULL AND approved_apps <> '[]';
ALTER TABLE agents DROP COLUMN IF EXISTS desktop_apps;
ALTER TABLE agents DROP COLUMN IF EXISTS manual_apps;
ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS active_agent_name ON agents(name) WHERE NOT deleted;
CREATE TABLE IF NOT EXISTS skills(
 id serial PRIMARY KEY, name text NOT NULL UNIQUE, kind text NOT NULL, instructions text NOT NULL);
ALTER TABLE skills ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE skills ADD COLUMN IF NOT EXISTS plan jsonb;
CREATE TABLE IF NOT EXISTS workflows(
 id serial PRIMARY KEY, name text NOT NULL UNIQUE, skill_id int REFERENCES skills NOT NULL,
 enabled boolean DEFAULT true NOT NULL, salt text, require_approval boolean NOT NULL, timeout int NOT NULL);
-- Deleted workflow identities retain run history without retaining the skill.
ALTER TABLE workflows ADD COLUMN IF NOT EXISTS app_paths jsonb;
ALTER TABLE workflows ALTER COLUMN skill_id DROP NOT NULL;
ALTER TABLE workflows ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
ALTER TABLE workflows DROP CONSTRAINT IF EXISTS workflows_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS live_workflow_names ON workflows(name) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS pool(
 workflow_id int REFERENCES workflows, agent_id int REFERENCES agents, PRIMARY KEY(workflow_id,agent_id));
CREATE INDEX IF NOT EXISTS pool_by_agent ON pool(agent_id, workflow_id);
CREATE TABLE IF NOT EXISTS runs(
 id bigserial PRIMARY KEY, workflow_id int REFERENCES workflows NOT NULL, agent_id int REFERENCES agents,
 actor text NOT NULL, source text NOT NULL, input text NOT NULL, status text NOT NULL DEFAULT 'queued',
 result text NOT NULL DEFAULT '', error text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now(),
 started_at timestamptz, finished_at timestamptz, expires timestamptz, deadline timestamptz,
 lease text, history jsonb NOT NULL DEFAULT '[]', step_token text, steps int NOT NULL DEFAULT 0,
 request_id text, UNIQUE(workflow_id,request_id));
CREATE INDEX IF NOT EXISTS workflow_activity ON runs(workflow_id,created_at);
CREATE INDEX IF NOT EXISTS queue ON runs(workflow_id,id) WHERE status='queued';
CREATE INDEX IF NOT EXISTS pending_runs ON runs(id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS expired ON runs(expires) WHERE status='running';
CREATE UNIQUE INDEX IF NOT EXISTS one_job ON runs(agent_id) WHERE status='running';
CREATE TABLE IF NOT EXISTS audit(
 id bigserial PRIMARY KEY, actor text NOT NULL, action text NOT NULL, target text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now());
CREATE OR REPLACE FUNCTION prevent_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Audit log is append-only'; END; $$;
CREATE OR REPLACE TRIGGER audit_no_mutation BEFORE UPDATE OR DELETE OR TRUNCATE ON audit
 FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_change();

-- Derive links for existing run events without mutating immutable rows.
ALTER TABLE audit ADD COLUMN IF NOT EXISTS run_id bigint GENERATED ALWAYS AS
 (CASE WHEN split_part(action,'.',1) IN ('run','openai','action')
 AND target ~ '^[0-9]{1,19}$' THEN target::bigint END) STORED;
ALTER TABLE audit ADD COLUMN IF NOT EXISTS details jsonb NOT NULL DEFAULT '{}';
ALTER TABLE audit ADD COLUMN IF NOT EXISTS request_id text;
ALTER TABLE audit ADD COLUMN IF NOT EXISTS outcome text;
CREATE INDEX IF NOT EXISTS audit_run ON audit(run_id,id);
CREATE INDEX IF NOT EXISTS audit_time ON audit(created_at);
CREATE INDEX IF NOT EXISTS audit_action ON audit(action,id);
ALTER TABLE runs ADD COLUMN IF NOT EXISTS action_cursor int NOT NULL DEFAULT 0;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS connected boolean NOT NULL DEFAULT false;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS state_read timestamptz;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS worker_mode text;

CREATE TABLE IF NOT EXISTS openai_settings(
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 model text NOT NULL, encrypted_key bytea, revision bigint NOT NULL DEFAULT 1);
ALTER TABLE runs ADD COLUMN IF NOT EXISTS openai_model text;
