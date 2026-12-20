import hashlib
import os
import secrets
from contextvars import ContextVar

from argon2 import PasswordHasher
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

hasher = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1)
pool = ConnectionPool(
    open=False,
    min_size=1,
    max_size=16,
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
MODEL = os.getenv("OPENAI_MODEL", "gpt-6.2-sol")
KEY = os.getenv("OPENAI_API_KEY", "").strip()
RUN = "id,workflow_id,agent_id,input,source,status,result,error,created_at,started_at,finished_at,actor"
USER = "id,username,role,enabled,sso"
AGENT = """id,name,platform,enabled,last_seen,poll_mode,path_filter,
 coalesce(enabled AND last_seen > now()-interval '30 seconds',false) AS online,
 EXISTS(SELECT FROM runs r WHERE r.agent_id=agents.id AND status='running') AS busy"""
FLOW = """id,name,app_paths,skill_id,enabled,salt IS NOT NULL AS webhook,require_approval,timeout,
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


request_id = ContextVar("request_id", default=None)


def audit(c, actor, action, target, *, outcome=None, **details):
    if outcome is None:
        status = action.split(".")[-1]
        if status == "model_failed":
            status = "failed"
        outcome = (
            status
            if status
            in {
                "failed",
                "skipped",
                "cancelled",
                "uncertain",
                "rejected",
                "pending",
                "started",
                "queued",
                "approved",
                "requested",
            }
            else "succeeded"
        )
    c.execute(
        "INSERT INTO audit(actor,action,target,details,request_id,outcome,created_at) VALUES (%s,%s,%s,%s,%s,%s,clock_timestamp())",
        (actor, action, str(target), Jsonb(details), request_id.get(), outcome),
    )


def interrupt(c, where, args, reason, actor="system", status="uncertain"):
    # Never reissue a lease after an ambiguous desktop side effect.
    rows = c.execute(
        f"""UPDATE runs SET status=%s,error=%s,finished_at=now(),history='[]',
                       lease=NULL,step_token=NULL WHERE ({where}) RETURNING id""",
        (status, reason, *args),
    )
    for row in rows:
        audit(c, actor, "run." + status, row["id"], reason=reason)
    return rows.rowcount


def cleanup():
    with pool.connection() as c:
        interrupt(
            c,
            "status='running' AND (expires<=now() OR deadline<=now())",
            (),
            "Lease expired. Check the target before rerunning.",
        )
        c.execute("DELETE FROM sso_logins WHERE expires<now()")
        for row in c.execute(
            "DELETE FROM sessions WHERE expires<now() RETURNING user_id"
        ):
            audit(c, "system", "session.expired", row["user_id"])
        for row in c.execute("""UPDATE agents SET connected=false WHERE connected AND
            (last_seen IS NULL OR last_seen <= now()-interval '30 seconds') RETURNING id"""):
            audit(c, "system", "agent.disconnected", row["id"])
        c.execute("DELETE FROM login_limits WHERE since<now()-interval '5 minutes'")
