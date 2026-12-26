-- Only invoked against the disposable recovery database after migration replay.
BEGIN;
DO $$
DECLARE
  wid int;
  aid int;
  hid int;
  uid int;
  rev bigint;
  item record;
  assigned int;
BEGIN
  INSERT INTO workspaces(name) VALUES ('Scope test') RETURNING id INTO wid;
  IF (SELECT count(*) FROM workspace_roles WHERE workspace_id=wid) <> 5 THEN
    RAISE EXCEPTION 'Default workspace roles missing';
  END IF;
  INSERT INTO agents(workspace_id,name,platform,digest)
    VALUES (wid,'Example','linux','fixture-agent') RETURNING id INTO aid;
  INSERT INTO hosts(workspace_id,name,digest,max_starts,max_running)
    VALUES (wid,'Example','fixture-host',1,1) RETURNING id INTO hid;

  FOR item IN
    SELECT 'agent.test' AS action, aid::text AS target, wid AS expected
    UNION ALL SELECT 'host.test',hid::text,wid
    UNION ALL SELECT 'run.test',id::text,workspace_id FROM runs WHERE actor='upgrade'
    UNION ALL SELECT 'workflow.test',workflow_id::text,workspace_id FROM runs WHERE actor='upgrade'
    UNION ALL SELECT 'other.test',aid::text,NULL
    UNION ALL SELECT 'agent.test','non-numeric',NULL
  LOOP
    INSERT INTO audit(actor,action,target,workspace_id)
      VALUES ('scope-fixture',item.action,item.target,NULL) RETURNING workspace_id INTO assigned;
    IF assigned IS DISTINCT FROM item.expected THEN
      RAISE EXCEPTION 'Unexpected audit scope for %', item.action;
    END IF;
  END LOOP;
  PERFORM set_config('relaydesk.workspace',wid::text,true);
  INSERT INTO audit(actor,action,target) VALUES ('scope-fixture','other.test','local')
    RETURNING workspace_id INTO assigned;
  IF assigned IS DISTINCT FROM wid THEN RAISE EXCEPTION 'Explicit workspace lost'; END IF;

  INSERT INTO users(username,password_hash,role) VALUES ('scope-fixture','unused','viewer')
    RETURNING id INTO uid;
  UPDATE users SET enabled=true WHERE id=uid RETURNING access_revision INTO rev;
  IF rev <> 0 THEN RAISE EXCEPTION 'No-op invalidated access'; END IF;
  UPDATE users SET role='operator' WHERE id=uid RETURNING access_revision INTO rev;
  IF rev <> 1 THEN RAISE EXCEPTION 'Changed role did not invalidate access'; END IF;
  UPDATE users SET enabled=false WHERE id=uid RETURNING access_revision INTO rev;
  IF rev <> 2 THEN RAISE EXCEPTION 'Disabled account did not invalidate access'; END IF;
  BEGIN
    DELETE FROM audit WHERE actor='scope-fixture';
    RAISE EXCEPTION 'Audit modification was accepted';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Audit log is append-only' THEN RAISE; END IF;
  END;
END $$;
ROLLBACK;
