from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server import triggers
from server.core.audit import audit
from server.core.database import FLOW, one, pool
from server.runs import approvals
from server.runs.lifecycle import interrupt
from server.skills import export as skill_files

from . import versions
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


def save_workflow(data, u, wid=None, *, restore=None):
    with pool.connection() as c:
        if restore is not None:
            lock_idle(c, wid)
            data = versions.restore_data(c, wid, restore, data)
        ids = sorted(set(data.agent_ids))
        agents = c.execute(
            "SELECT id,platform FROM agents WHERE id=ANY(%s) AND enabled AND NOT deleted ORDER BY id FOR SHARE",
            (ids,),
        ).fetchall()
        if len(agents) != len(ids):
            raise HTTPException(422, "Invalid or disabled computer")
        old = None
        if wid is not None:
            if restore is None:
                lock_idle(c, wid)
                versions.check_version(c, wid, data.expected_version)
            old = current_skill(c, wid)
        if data.approval:
            approvals.validate(c, u["workspace_id"], data.approval)
            if not data.plan:
                raise HTTPException(
                    422, "Approval requires workflow-owned instructions"
                )
        elif (
            wid
            and "approval" not in data.model_fields_set
            and one(c, "SELECT approval FROM workflows WHERE id=%s", wid)["approval"]
        ):
            raise HTTPException(409, "Explicitly retain or remove the approval step")
        sid = save_plan(c, data, old, u["username"])
        # Legacy PUT clients omit both limits. Preserve the current policy.
        limits = {}
        if wid is not None:
            limits = one(c, "SELECT max_steps,loop_detection FROM workflows WHERE id=%s", wid)
        for key in ("max_steps", "loop_detection"):
            if key in data.model_fields_set or wid is None:
                limits[key] = getattr(data, key)
        values = (data.name, sid, data.require_approval, data.timeout,
                  limits["max_steps"], limits["loop_detection"])
        legacy = None
        if wid is None:
            action = "workflow.created"
            wid = one(
                c,
                """INSERT INTO workflows(name,skill_id,require_approval,timeout,max_steps,loop_detection)
                   VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
                *values,
            )["id"]
        else:
            action = "workflow.updated"
            # Pre-upgrade limits may never be cleared by a workflow edit.
            legacy = one(c, "SELECT app_paths FROM workflows WHERE id=%s", wid)[
                "app_paths"
            ]
            if legacy is not None and any(a["platform"] not in legacy for a in agents):
                raise HTTPException(
                    409, "This platform is outside the saved workflow restrictions."
                )
            c.execute(
                """UPDATE workflows SET name=%s,skill_id=%s,require_approval=%s,
                   timeout=%s,max_steps=%s,loop_detection=%s WHERE id=%s""",
                (*values, wid),
            )
            c.execute("DELETE FROM pool WHERE workflow_id=%s", (wid,))
        c.execute(
            "UPDATE workflows SET approval=%s,approval_owner=%s WHERE id=%s",
            (
                Jsonb(data.approval.model_dump()) if data.approval else None,
                u["id"] if data.approval else None,
                wid,
            ),
        )
        c.execute("INSERT INTO pool SELECT %s,unnest(%s::int[])", (wid, ids))
        audit(
            c,
            u["username"],
            action,
            wid,
            skill_id=sid,
            agent_ids=ids,
            app_paths=legacy,
            timeout=data.timeout,
            **limits,
            require_approval=data.require_approval,
            protected_mode=data.approval.mode if data.approval else None,
        )
        if restore is not None:
            c.execute("UPDATE workflows SET enabled=false WHERE id=%s", (wid,))
        versions.record(c, wid, u["username"], data.comment, restore)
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
                """workflow_id=%s AND status='running' AND EXISTS (
                   SELECT FROM workflows WHERE id=runs.workflow_id AND approval IS NOT NULL)""",
                (wid,),
                "Workflow disabled during execution. Check for partial effects.",
                u["username"],
            )
            interrupt(
                c,
                "workflow_id=%s AND status IN ('queued','awaiting_approval')",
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
