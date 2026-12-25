from server.core.audit import audit
from server.workflows.versions import record
from server.core.database import AGENT, digest, one, pool, token
from server.runs.lifecycle import interrupt

from .schemas import Agent


def record_download(user, target, source):
    with pool.connection() as c:
        audit(c, user["username"], "access.agent_download", target, source=source)


def add_agent(data, u):
    secret = token()
    with pool.connection() as c:
        row = one(
            c,
            f"INSERT INTO agents(name,platform,digest) VALUES(%s,%s,%s) RETURNING {AGENT}",
            data.name,
            data.platform,
            digest(secret),
        )
        audit(c, u["username"], "agent.created", row["id"])
        return dict(row, token=secret)


def revoke(c, aid, actor):
    c.execute(
        """UPDATE agents SET apps_reported_at=NULL,approved_apps='[]',
                 desktop_readiness=NULL,readiness=NULL,poll_mode=NULL,agent_version=NULL,path_filter=false WHERE id=%s""",
        (aid,),
    )
    interrupt(
        c,
        "agent_id=%s AND approval IS NOT NULL AND status IN ('queued','awaiting_approval')",
        (aid,),
        "Approval computer revoked.",
        actor,
        "cancelled",
    )
    interrupt(
        c,
        "agent_id=%s AND status='running'",
        (aid,),
        "Agent access revoked; check the target.",
        actor,
    )


def rotate(aid, u):
    secret = token()
    with pool.connection() as c:
        one(
            c,
            "UPDATE agents SET digest=%s,last_seen=NULL WHERE id=%s AND NOT deleted RETURNING id",
            digest(secret),
            aid,
        )
        revoke(c, aid, u["username"])
        audit(c, u["username"], "agent.rotated", aid)
        return dict(token=secret)


def update_agent(aid, data, u):
    with pool.connection() as c:
        previous = one(
            c,
            "SELECT enabled,platform FROM agents WHERE id=%s AND NOT deleted FOR UPDATE",
            aid,
        )
        if isinstance(data, Agent):
            changed = previous["platform"] != data.platform
            c.execute(
                """UPDATE agents SET name=%s, platform=%s,
                   last_seen=CASE WHEN %s THEN NULL ELSE last_seen END WHERE id=%s""",
                (data.name, data.platform, changed, aid),
            )
            if changed:
                revoke(c, aid, u["username"])
            action = "agent.updated"
        else:
            c.execute(
                "UPDATE agents SET enabled=%s,last_seen=NULL WHERE id=%s",
                (data.enabled, aid),
            )
            if not data.enabled:
                revoke(c, aid, u["username"])
            action = "agent.enabled" if data.enabled else "agent.disabled"
        audit(
            c,
            u["username"],
            action,
            aid,
            before=previous,
            after=data.model_dump(exclude={"name"}),
        )
        return one(c, f"SELECT {AGENT} FROM agents WHERE id=%s", aid)


def delete_agent(aid, u):
    actor = u["username"]
    with pool.connection() as c:
        # Keep the ID for historical runs, but permanently invalidate the credential.
        one(
            c,
            """UPDATE agents SET deleted=true, enabled=false, last_seen=NULL, digest=%s
                  WHERE id=%s AND NOT deleted RETURNING id""",
            digest(token()),
            aid,
        )
        revoke(c, aid, actor)
        c.execute("DELETE FROM power WHERE agent_id=%s", (aid,))
        flows = c.execute(
            """SELECT id FROM workflows JOIN pool ON workflow_id=id
               WHERE agent_id=%s ORDER BY id FOR UPDATE OF workflows""",
            (aid,),
        ).fetchall()
        c.execute("DELETE FROM computer_pool_members WHERE agent_id=%s", (aid,))
        c.execute("DELETE FROM pool WHERE agent_id=%s", (aid,))
        for flow in flows:
            wid = flow["id"]
            record(c, wid, actor, "Removed a computer from the pool")
            if not c.execute(
                "SELECT 1 FROM pool WHERE workflow_id=%s", (wid,)
            ).fetchone():
                c.execute("UPDATE workflows SET enabled=false WHERE id=%s", (wid,))
                interrupt(
                    c,
                    "workflow_id=%s AND status='queued'",
                    (wid,),
                    "Last computer removed.",
                    actor,
                    "cancelled",
                )
                audit(c, actor, "workflow.disabled", wid)
        audit(c, actor, "agent.deleted", aid)
        return {"id": aid}
