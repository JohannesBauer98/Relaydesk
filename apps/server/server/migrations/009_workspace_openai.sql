-- The old singleton belongs to Default only. Never copy a credential.
DO $$ BEGIN
 IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='public'
            AND table_name='openai_settings' AND column_name='singleton') THEN
  ALTER TABLE openai_settings DROP COLUMN singleton,
    ADD COLUMN workspace_id int NOT NULL DEFAULT 1 REFERENCES workspaces,
    ADD COLUMN key_fingerprint bytea UNIQUE;
  ALTER TABLE openai_settings ALTER COLUMN workspace_id DROP DEFAULT,
    ADD PRIMARY KEY (workspace_id);
 END IF;
END $$;
ALTER TABLE openai_settings ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workspace ON openai_settings;
CREATE POLICY workspace ON openai_settings
 USING (workspace_scope() IS NULL OR workspace_id=workspace_scope())
 WITH CHECK (workspace_id=workspace_scope());
GRANT INSERT ON openai_settings TO rd_app;
