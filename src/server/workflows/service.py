from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server import skill_files, triggers
from server.agents.validation import validate_paths
from server.core.audit import audit
from server.core.database import FLOW, one, pool
from server.runs.lifecycle import interrupt

from .plans import current_skill, remove_plan, save_plan
from .repository import lock_idle


def delete_workflow(wid, u):
    with pool.connection() as c:
        lock_idle(c, wid)
        old = current_skill(c, wid)
        c.execute("DELETE FROM schedules WHERE workflow_id=%s", (wid,))
        c.execute("DELETE FROM email_rules WHERE workflow_id=%s", (wid,))
        c.execute("DELETE FROM pool WHERE workflow_id=%s", (wid,))
        c.execute(
            """UPDATE workflows SET enabled=false, salt=NULL, skill_id=NULL,
               deleted_at=now() WHERE id=%s""",
            (wid,),
        )
        remove_plan(c, old)
        audit(c, u["username"], "workflow.deleted", wid)
        return {"id": wid}


def save_workflow(data, u, wid=None):
    ids = sorted(set(data.agent_ids))
    with pool.connection() as c:
        agents = c.execute(
            "SELECT id,platform FROM agents WHERE id=ANY(%s) AND enabled AND NOT deleted ORDER BY id FOR SHARE",
            (ids,),
        ).fetchall()
        if len(agents) != len(ids):
            raise HTTPException(422, "Invalid or disabled computer")
        validate_paths(data.app_paths, {a["platform"] for a in agents})
        policy = Jsonb(data.app_paths) if data.app_paths is not None else None
        old = None
        if wid is not None:
            lock_idle(c, wid)
            old = current_skill(c, wid)
        sid = save_plan(c, data, old, u["username"])
        values = (data.name, sid, data.require_approval, data.timeout, policy)
        if wid is None:
            action = "workflow.created"
            wid = one(
                c,
                """INSERT INTO workflows(name,skill_id,require_approval,timeout,app_paths)
                   VALUES(%s,%s,%s,%s,%s) RETURNING id""",
                *values,
            )["id"]
        else:
            action = "workflow.updated"
            if (
                "app_paths" not in data.model_fields_set
                and one(c, "SELECT app_paths FROM workflows WHERE id=%s", wid)[
                    "app_paths"
                ]
                is not None
            ):
                raise HTTPException(
                    409,
                    "Specify app permissions explicitly when editing this workflow.",
                )
            c.execute(
                """UPDATE workflows SET name=%s,skill_id=%s,require_approval=%s,
                   timeout=%s,app_paths=%s WHERE id=%s""",
                (*values, wid),
            )
            c.execute("DELETE FROM pool WHERE workflow_id=%s", (wid,))
        c.execute("INSERT INTO pool SELECT %s,unnest(%s::int[])", (wid, ids))
        audit(
            c,
            u["username"],
            action,
            wid,
            skill_id=sid,
            agent_ids=ids,
            app_paths=data.app_paths,
            timeout=data.timeout,
            require_approval=data.require_approval,
        )
        if data.plan:
            skill_files.write_skill(one(c, "SELECT * FROM skills WHERE id=%s", sid))
        elif old:
            remove_plan(c, old)
        return one(c, f"SELECT {FLOW} FROM workflows WHERE id=%s", wid)


def toggle_flow(wid, data, u):
    with pool.connection() as c:
        previous = one(
            c,
            "SELECT enabled FROM workflows WHERE id=%s AND deleted_at IS NULL FOR UPDATE",
            wid,
        )
        if not previous["enabled"] and data.enabled:
            if not c.execute(
                "SELECT 1 FROM pool WHERE workflow_id=%s", (wid,)
            ).fetchone():
                raise HTTPException(
                    409, "Edit the workflow to assign a registered computer"
                )
            if not c.execute(
                "SELECT 1 FROM workflows w JOIN skills s ON w.skill_id=s.id WHERE w.id=%s AND s.kind='computer'",
                (wid,),
            ).fetchone():
                raise HTTPException(409, "Choose an active skill before enabling")
            triggers.resume(c, wid)
        row = one(
            c,
            f"UPDATE workflows SET enabled=%s WHERE id=%s RETURNING {FLOW}",
            data.enabled,
            wid,
        )
        if not data.enabled:
            interrupt(
                c,
                "workflow_id=%s AND status='queued'",
                (wid,),
                "Workflow disabled.",
                u["username"],
                "cancelled",
            )
        audit(
            c,
            u["username"],
            "workflow.enabled" if data.enabled else "workflow.disabled",
            wid,
            before=previous,
            after=data.model_dump(),
        )
        return row
