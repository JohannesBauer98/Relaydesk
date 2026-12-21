import re

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server.agents.validation import validate_paths
from server.core.audit import audit
from server.core.database import AGENT, digest, one, pool, token
from server.runs.lifecycle import interrupt

from .schemas import Agent


def approve_apps(aid, data, u):
    with pool.connection() as c:
        agent = one(
            c,
            """SELECT desktop_apps,approved_apps,manual_apps FROM agents
                          WHERE id=%s AND NOT deleted FOR UPDATE""",
            aid,
        )
        previous = agent["manual_apps"]
        if data.manual and previous is None:
            raise HTTPException(422, "Update the managed macOS worker to add apps.")
        validate_paths({"macos": data.manual}, {"macos"})
        for path in data.manual:
            if not re.fullmatch(r"/(?:System/)?Applications/[^/.][^/]*[.]app", path):
                raise HTTPException(
                    422, "Use a top-level application bundle in Applications."
                )
        catalog = set(agent["desktop_apps"] or [])
        if catalog.intersection(data.manual):
            raise HTTPException(
                422,
                "The app inventory changed. Reopen Manage apps and add the URL again.",
            )
        manual = (
            None
            if previous is None
            else {path: previous.get(path, "pending") for path in data.manual}
        )
        paths = sorted(
            set(data.paths)
            | {path for path, status in (manual or {}).items() if status == "approved"}
        )
        if not set(data.paths).issubset(catalog):
            raise HTTPException(
                422,
                "The worker no longer reports this app. Refresh the computer details.",
            )
        if c.execute(
            "SELECT id FROM runs WHERE agent_id=%s AND status='running'", (aid,)
        ).fetchone():
            raise HTTPException(409, "Stop the active run before changing app access.")
        c.execute(
            "UPDATE agents SET approved_apps=%s,manual_apps=%s WHERE id=%s",
            (Jsonb(paths), Jsonb(manual) if manual is not None else None, aid),
        )
        audit(
            c,
            u["username"],
            "agent.apps_updated",
            aid,
            before=agent["approved_apps"],
            after=paths,
            requested=data.manual,
        )
        return {"paths": paths, "manual_apps": manual}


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
        """UPDATE agents SET desktop_apps=NULL,manual_apps=NULL,approved_apps='[]',
                 desktop_readiness=NULL,poll_mode=NULL WHERE id=%s""",
        (aid,),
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
        c.execute("DELETE FROM pool WHERE agent_id=%s", (aid,))
        for flow in flows:
            wid = flow["id"]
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
