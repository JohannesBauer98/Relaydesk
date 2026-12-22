-- The first workspace preserves existing identities, resource IDs and audit rows.
CREATE TABLE IF NOT EXISTS workspaces(
 id serial PRIMARY KEY, name text UNIQUE NOT NULL, cost_center text NOT NULL DEFAULT '',
 monthly_budget numeric(12,2) CHECK(monthly_budget>0), revision bigint NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS workspace_roles(
 workspace_id int REFERENCES workspaces, name text NOT NULL, permissions text[] NOT NULL,
 PRIMARY KEY(workspace_id,name));
CREATE TABLE IF NOT EXISTS workspace_memberships(
 workspace_id int REFERENCES workspaces, user_id int REFERENCES users, role text NOT NULL,
 expires_at timestamptz, reviewed_at timestamptz DEFAULT now(), PRIMARY KEY(workspace_id,user_id),
 FOREIGN KEY(workspace_id,role) REFERENCES workspace_roles);
CREATE TABLE IF NOT EXISTS workspace_suspensions(
 workspace_id int REFERENCES workspaces, user_id int REFERENCES users, reason text NOT NULL,
 created_by int REFERENCES users, PRIMARY KEY(workspace_id,user_id));
CREATE TABLE IF NOT EXISTS group_role_bindings(
 workspace_id int REFERENCES workspaces, issuer text, tenant text, external_id uuid,
 label text NOT NULL, role text NOT NULL, PRIMARY KEY(workspace_id,issuer,tenant,external_id),
 FOREIGN KEY(workspace_id,role) REFERENCES workspace_roles);
CREATE TABLE IF NOT EXISTS identity_group_memberships(
 user_id int REFERENCES users, issuer text, tenant text, external_id uuid, expires_at timestamptz NOT NULL,
 PRIMARY KEY(user_id,issuer,tenant,external_id));
CREATE OR REPLACE FUNCTION seed_roles() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO workspace_roles VALUES
 (NEW.id,'viewer','{}'),(NEW.id,'operator','{run,content}'),
 (NEW.id,'auditor','{audit}'),(NEW.id,'reviewer','{review,content}'),
 (NEW.id,'admin','{admin,run,content,audit,review}');
 RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER seed_roles AFTER INSERT ON workspaces FOR EACH ROW EXECUTE FUNCTION seed_roles();
DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM workspaces) THEN
  INSERT INTO workspaces(name) VALUES('Default');
  INSERT INTO workspace_memberships(workspace_id,user_id,role) SELECT 1,id,role FROM users;
 END IF;
END $$;
CREATE OR REPLACE VIEW workspace_grants AS
 SELECT workspace_id,user_id,role,expires_at,'Direct' AS source FROM workspace_memberships
 UNION ALL SELECT b.workspace_id,g.user_id,b.role,g.expires_at,b.label
 FROM group_role_bindings b JOIN identity_group_memberships g USING(issuer,tenant,external_id);
CREATE OR REPLACE VIEW workspace_access AS
 SELECT g.workspace_id,g.user_id,bool_or(g.role='admin') AS admin,
 coalesce(array_agg(DISTINCT p ORDER BY p) FILTER(WHERE p IS NOT NULL),'{}') AS permissions
 FROM workspace_grants g JOIN users u ON u.id=g.user_id
 JOIN workspace_roles r ON r.workspace_id=g.workspace_id AND r.name=g.role
 LEFT JOIN LATERAL unnest(r.permissions) p ON true
 WHERE u.enabled AND (g.expires_at IS NULL OR g.expires_at>statement_timestamp())
 AND NOT EXISTS(SELECT FROM workspace_suspensions s WHERE s.user_id=g.user_id AND s.workspace_id=g.workspace_id)
 GROUP BY g.workspace_id,g.user_id;
-- Transaction-local scope. Internal workers operate across queues using their authenticated agent IDs.
CREATE OR REPLACE FUNCTION workspace_scope() RETURNS int LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('relaydesk.workspace',true),'')::int
$$;
ALTER TABLE skills DROP CONSTRAINT IF EXISTS skills_name_key;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['agents','skills','workflows','pool','runs','schedules','email_rules','power','hosts'] LOOP
  EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS workspace_id int NOT NULL DEFAULT coalesce(workspace_scope(),1) REFERENCES workspaces',t);
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS workspace ON %I',t);
  EXECUTE format('CREATE POLICY workspace ON %I USING(workspace_scope() IS NULL OR workspace_id=workspace_scope())',t);
 END LOOP;
 FOREACH t IN ARRAY ARRAY['agents','workflows','skills','runs','hosts'] LOOP
  EXECUTE format('CREATE UNIQUE INDEX IF NOT EXISTS %I ON %I(workspace_id,id)',t||'_workspace',t);
 END LOOP;
 IF NOT EXISTS(SELECT FROM pg_constraint WHERE conname='workflow_skill_scope') THEN
  DROP INDEX active_agent_name;
  DROP INDEX live_workflow_names;
  CREATE UNIQUE INDEX active_agent_name ON agents(workspace_id,name) WHERE NOT deleted;
  CREATE UNIQUE INDEX live_workflow_names ON workflows(workspace_id,name) WHERE deleted_at IS NULL;
  CREATE UNIQUE INDEX skills_workspace_name ON skills(workspace_id,name);
  ALTER TABLE workflows ADD CONSTRAINT workflow_skill_scope FOREIGN KEY(workspace_id,skill_id) REFERENCES skills(workspace_id,id);
  ALTER TABLE pool ADD FOREIGN KEY(workspace_id,workflow_id) REFERENCES workflows(workspace_id,id),
   ADD FOREIGN KEY(workspace_id,agent_id) REFERENCES agents(workspace_id,id);
  ALTER TABLE runs ADD FOREIGN KEY(workspace_id,workflow_id) REFERENCES workflows(workspace_id,id),
   ADD FOREIGN KEY(workspace_id,agent_id) REFERENCES agents(workspace_id,id);
  ALTER TABLE schedules ADD FOREIGN KEY(workspace_id,workflow_id) REFERENCES workflows(workspace_id,id);
  ALTER TABLE email_rules ADD FOREIGN KEY(workspace_id,workflow_id) REFERENCES workflows(workspace_id,id);
  ALTER TABLE power ADD FOREIGN KEY(workspace_id,agent_id) REFERENCES agents(workspace_id,id),
   ADD FOREIGN KEY(workspace_id,host_id) REFERENCES hosts(workspace_id,id),
   ADD FOREIGN KEY(workspace_id,run_id) REFERENCES runs(workspace_id,id);
 END IF;
END $$;
ALTER TABLE hosts DROP CONSTRAINT IF EXISTS hosts_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS hosts_workspace_name ON hosts(workspace_id,name);
ALTER TABLE audit ADD COLUMN IF NOT EXISTS workspace_id int DEFAULT 1 REFERENCES workspaces;
ALTER TABLE audit ALTER COLUMN workspace_id SET DEFAULT workspace_scope();
CREATE OR REPLACE FUNCTION scope_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.workspace_id IS NULL AND NEW.target ~ '^[0-9]{1,19}$' THEN
  CASE
   WHEN split_part(NEW.action,'.',1) IN ('run','openai','action') THEN
    SELECT workspace_id INTO NEW.workspace_id FROM runs WHERE id=NEW.target::bigint;
   WHEN split_part(NEW.action,'.',1) IN ('workflow','webhook','schedule','email') THEN
    SELECT workspace_id INTO NEW.workspace_id FROM workflows WHERE id=NEW.target::bigint;
   WHEN NEW.action LIKE 'agent.%' THEN
    SELECT workspace_id INTO NEW.workspace_id FROM agents WHERE id=NEW.target::bigint;
   WHEN NEW.action LIKE 'host.%' THEN
    SELECT workspace_id INTO NEW.workspace_id FROM hosts WHERE id=NEW.target::bigint;
   ELSE NULL;
  END CASE;
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER scope_event BEFORE INSERT ON audit FOR EACH ROW EXECUTE FUNCTION scope_event();
ALTER TABLE audit ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workspace ON audit;
CREATE POLICY workspace ON audit USING(workspace_scope() IS NULL OR workspace_id=workspace_scope()
 OR (workspace_id IS NULL AND current_setting('relaydesk.org',true)='yes' AND workspace_scope()=1));
CREATE INDEX IF NOT EXISTS audit_workspace ON audit(workspace_id,id);
CREATE TABLE IF NOT EXISTS computer_pools(
 id serial PRIMARY KEY, workspace_id int NOT NULL DEFAULT workspace_scope() REFERENCES workspaces,
 name text NOT NULL, UNIQUE(workspace_id,id), UNIQUE(workspace_id,name));
CREATE TABLE IF NOT EXISTS computer_pool_members(
 workspace_id int NOT NULL DEFAULT workspace_scope(), pool_id int, agent_id int,
 FOREIGN KEY(workspace_id,pool_id) REFERENCES computer_pools(workspace_id,id) ON DELETE CASCADE,
 FOREIGN KEY(workspace_id,agent_id) REFERENCES agents(workspace_id,id), PRIMARY KEY(pool_id,agent_id));
CREATE TABLE IF NOT EXISTS service_accounts(
 id serial PRIMARY KEY, workspace_id int NOT NULL DEFAULT workspace_scope(), name text NOT NULL,
 owner_id int NOT NULL REFERENCES users, workflow_id int NOT NULL,
 FOREIGN KEY(workspace_id,workflow_id) REFERENCES workflows(workspace_id,id),
 digest text UNIQUE, expires_at timestamptz NOT NULL, last_used timestamptz,
 UNIQUE(workspace_id,name));
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['computer_pools','computer_pool_members','service_accounts'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS workspace ON %I',t);
  EXECUTE format('CREATE POLICY workspace ON %I USING(workspace_scope() IS NULL OR workspace_id=workspace_scope())',t);
 END LOOP;
END $$;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO rd_app;
GRANT SELECT ON workspace_access,workspace_grants TO rd_app;
GRANT SELECT,INSERT,UPDATE ON workspaces,workspace_roles,service_accounts TO rd_app;
GRANT SELECT,INSERT,UPDATE,DELETE ON workspace_memberships,workspace_suspensions,group_role_bindings,
 identity_group_memberships,computer_pools,computer_pool_members TO rd_app;
