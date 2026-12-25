ALTER TABLE sessions ADD COLUMN IF NOT EXISTS session_id bigint GENERATED ALWAYS AS IDENTITY;
CREATE UNIQUE INDEX IF NOT EXISTS session_reference ON sessions(session_id);
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS started_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_active timestamptz NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS session_activity ON sessions(last_active);
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS enrollment bytea;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS enroll_until timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp bytea;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_counter bigint;
ALTER TABLE users ADD COLUMN IF NOT EXISTS recovery_codes text[] NOT NULL DEFAULT '{}';
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_digest text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_until timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS directory_version bigint;
ALTER TABLE users ADD COLUMN IF NOT EXISTS directory_blocked boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS password_resets ON users(reset_digest) WHERE reset_digest IS NOT NULL;

CREATE TABLE IF NOT EXISTS grant_reviews(
 grant_key text PRIMARY KEY, reviewer int NOT NULL REFERENCES users, reviewed timestamptz NOT NULL
);
GRANT SELECT, INSERT, UPDATE ON grant_reviews TO rd_app;
GRANT USAGE ON SEQUENCE sessions_session_id_seq TO rd_app;

ALTER TABLE users ADD COLUMN IF NOT EXISTS access_revision bigint NOT NULL DEFAULT 0;
CREATE OR REPLACE FUNCTION bump_access_revision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (OLD.enabled,OLD.role) IS DISTINCT FROM (NEW.enabled,NEW.role) THEN
   NEW.access_revision := OLD.access_revision + 1;
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER user_access_revision BEFORE UPDATE OF enabled,role ON users
 FOR EACH ROW EXECUTE FUNCTION bump_access_revision();

-- Reviews bind to the assignment and its permissions. Edits invalidate evidence.
CREATE OR REPLACE VIEW identity_grants WITH (security_invoker=true) AS
 SELECT encode(sha256(convert_to(jsonb_build_array(kind,scope_id,principal,role,
       permissions,subject,version)::text,'UTF8')),'hex') AS grant_key, g.*
 FROM (
   SELECT 'Organization' AS kind,0 AS scope_id,'Organization' AS scope,
       username AS principal,role,ARRAY['organization admin'] AS permissions,id AS subject,
       NULL::uuid AS group_id,NULL::text AS issuer,NULL::text AS tenant,access_revision::text AS version
   FROM users WHERE enabled AND role='admin'
   UNION ALL
   SELECT 'Direct',w.id,w.name,u.username,m.role,r.permissions,u.id,NULL,NULL,NULL,
       u.access_revision::text || '/' || m.xmin::text || '/' || r.xmin::text
   FROM workspace_memberships m JOIN users u ON u.id=m.user_id
   JOIN workspaces w ON w.id=m.workspace_id
   JOIN workspace_roles r ON r.workspace_id=w.id AND r.name=m.role
   WHERE u.enabled AND (m.expires_at IS NULL OR m.expires_at>now())
   UNION ALL
   SELECT 'Group',w.id,w.name,b.label,b.role,r.permissions,NULL,b.external_id,b.issuer,b.tenant,
       b.external_id::text || '/' || b.xmin::text || '/' || r.xmin::text
   FROM group_role_bindings b JOIN workspaces w ON w.id=b.workspace_id
   JOIN workspace_roles r ON r.workspace_id=w.id AND r.name=b.role
 ) g;
GRANT SELECT ON identity_grants TO rd_app;
