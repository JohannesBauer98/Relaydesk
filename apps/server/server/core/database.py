import hashlib
import os
import secrets

from argon2 import PasswordHasher
from fastapi import HTTPException
from psycopg.rows import dict_row
from .scope import ScopedPool

hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
pool = ScopedPool(
    open=False,
    min_size=1,
    max_size=int(os.getenv("RELAYDESK_DB_POOL_SIZE", "16")),
    timeout=5,
    kwargs=dict(
        host="db",
        dbname="relaydesk",
        user="rd_app",
        password=os.getenv("APP_DB_PASSWORD"),
        row_factory=dict_row,
        options="-c statement_timeout=15000 -c idle_in_transaction_session_timeout=30000",
    ),
)
RUN = """id,workflow_id,workflow_version,agent_id,input,source,status,result,error,
 created_at,started_at,finished_at,actor,approval,approval_until,
 substring(request_id from '^@retry:([0-9]+)$')::bigint AS retry_of"""
RUN_DETAIL = RUN + """,CASE WHEN status='failed' THEN
 (SELECT child.id FROM runs child WHERE child.workflow_id=runs.workflow_id
  AND child.request_id='@retry:' || runs.id) END AS retry_id"""
USER = "id,username,role,enabled,sso"
AGENT = """id,name,platform,approval_pause,enabled,last_seen,poll_mode,
 coalesce(enabled AND last_seen > now()-interval '30 seconds',false) AS online,
 EXISTS(SELECT FROM runs r WHERE r.agent_id=agents.id AND status IN ('running','awaiting_approval')) AS busy"""
FLOW = """id,name,(SELECT max(version) FROM workflow_versions WHERE workflow_id=workflows.id) AS version,approval,app_paths,skill_id,enabled,salt IS NOT NULL AS webhook,require_approval,timeout,max_steps,loop_detection,
 (SELECT jsonb_build_object('enabled',true,'cron',cron,'timezone',timezone,
   'input',input,'next_at',next_at,'error',error) FROM schedules WHERE workflow_id=workflows.id) AS schedule,
 (SELECT jsonb_build_object('enabled',true,'sender',sender,'subject',subject,
   'mailbox',mailbox,'input',input,'input_mode',input_mode,'error',error) FROM email_rules WHERE workflow_id=workflows.id) AS email,
 (SELECT max(created_at) FROM runs WHERE workflow_id=workflows.id) AS last_run,
 ARRAY(SELECT agent_id FROM pool WHERE workflow_id=workflows.id ORDER BY agent_id) AS agent_ids"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token():
    return secrets.token_urlsafe(36)


def one(c, sql, *args, code=404, detail="Not found"):
    row = c.execute(sql, args).fetchone()
    if not row:
        raise HTTPException(code, detail)
    return row
