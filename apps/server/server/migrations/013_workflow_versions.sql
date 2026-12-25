-- Only workflow definition fields belong here. Do not copy deployment secrets or triggers.
CREATE TABLE IF NOT EXISTS workflow_versions (
 workspace_id int NOT NULL,
 workflow_id int NOT NULL,
 version int NOT NULL CHECK (version > 0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 actor text NOT NULL,
 comment text NOT NULL,
 restored_from int,
 definition jsonb NOT NULL,
 PRIMARY KEY (workspace_id,workflow_id,version),
 FOREIGN KEY (workspace_id,workflow_id) REFERENCES workflows(workspace_id,id),
 FOREIGN KEY (workspace_id,workflow_id,restored_from)
   REFERENCES workflow_versions(workspace_id,workflow_id,version)
);
CREATE INDEX IF NOT EXISTS workflow_version_lookup ON workflow_versions(workflow_id,version);
ALTER TABLE workflow_versions ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workspace ON workflow_versions;
CREATE POLICY workspace ON workflow_versions USING (workspace_scope() IS NULL OR workspace_id=workspace_scope());
GRANT SELECT, INSERT ON workflow_versions TO rd_app;

CREATE OR REPLACE VIEW workflow_definitions WITH (security_invoker=true) AS
 SELECT w.workspace_id,w.id AS workflow_id,jsonb_build_object(
   'name',w.name,'timeout',w.timeout,'max_steps',w.max_steps,'loop_detection',w.loop_detection,
   'require_approval',w.require_approval,'approval',w.approval,'kind',s.kind,
   'agent_ids',ARRAY(SELECT agent_id FROM pool WHERE workflow_id=w.id ORDER BY agent_id),
   'plan',coalesce(s.plan,jsonb_build_object('steps',jsonb_build_array(
       jsonb_build_object('name',s.name,'instructions',s.instructions)),'result',''))
 ) AS definition
 FROM workflows w JOIN skills s ON w.skill_id=s.id WHERE w.deleted_at IS NULL;
GRANT SELECT ON workflow_definitions TO rd_app;

INSERT INTO workflow_versions(workspace_id,workflow_id,version,actor,comment,definition)
 SELECT workspace_id,workflow_id,1,'system','Initial snapshot at upgrade',definition
 FROM workflow_definitions ON CONFLICT DO NOTHING;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS workflow_version int;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_constraint WHERE conname='run_workflow_version') THEN
   ALTER TABLE runs ADD CONSTRAINT run_workflow_version
     FOREIGN KEY (workspace_id,workflow_id,workflow_version)
     REFERENCES workflow_versions(workspace_id,workflow_id,version);
 END IF;
END $$;
