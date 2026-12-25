"""Append-only definitions. Writers hold the workflow row lock until commit."""

from fastapi import HTTPException
from pydantic import ValidationError

from server.core.audit import audit
from server.core.database import one, pool

from .schemas import Workflow


def latest(c, wid):
    return one(
        c,
        "SELECT coalesce(max(version),0) AS v FROM workflow_versions WHERE workflow_id=%s",
        wid,
    )["v"]


def check_version(c, wid, expected):
    if expected is not None and latest(c, wid) != expected:
        raise HTTPException(
            409, "Workflow changed. Reload the latest version before continuing."
        )


def record(c, wid, actor, comment="", restored_from=None):
    row = c.execute(
        """INSERT INTO workflow_versions(workspace_id,workflow_id,version,actor,comment,definition,restored_from)
           SELECT d.workspace_id,d.workflow_id,coalesce(v.version,0)+1,%s,%s,d.definition,%s
           FROM workflow_definitions d LEFT JOIN LATERAL
           (SELECT version,definition FROM workflow_versions WHERE workflow_id=d.workflow_id
            ORDER BY version DESC LIMIT 1) v ON true
           WHERE d.workflow_id=%s AND (d.definition IS DISTINCT FROM v.definition OR %s)
           RETURNING version""",
        (actor, comment, restored_from, wid, restored_from is not None),
    ).fetchone()
    if row:
        audit(
            c,
            actor,
            "workflow.restored" if restored_from else "workflow.versioned",
            wid,
            version=row["version"],
            previous=row["version"] - 1,
            restored_from=restored_from,
            comment=comment,
        )


def history(wid, before, user):
    with pool.connection() as c:
        one(c, "SELECT id FROM workflows WHERE id=%s AND deleted_at IS NULL FOR SHARE", wid)
        rows = c.execute(
            """SELECT version,created_at,actor,comment,restored_from FROM workflow_versions
            WHERE workflow_id=%s AND version<%s ORDER BY version DESC LIMIT 20""",
            (wid, before),
        ).fetchall()
        audit(c, user["username"], "access.workflow_versions", wid)
        return {"versions": rows, "current": latest(c, wid)}


def read(wid, version, user):
    with pool.connection() as c:
        row = one(
            c,
            """SELECT v.version,v.definition,v.actor,v.created_at,v.comment,v.restored_from,
                EXISTS(SELECT FROM runs WHERE workflow_id=w.id AND status IN
                   ('queued','running','awaiting_approval')) AS busy
              FROM workflow_versions v JOIN workflows w ON w.id=v.workflow_id
              WHERE w.id=%s AND w.deleted_at IS NULL AND v.version=%s""",
            wid,
            version,
        )
        audit(c, user["username"], "access.workflow_version", wid, version=version)
        return row


def restore_data(c, wid, version, request):
    check_version(c, wid, request.expected_version)
    if version >= request.expected_version:
        raise HTTPException(409, "Choose an earlier version.")
    definition = one(
        c,
        "SELECT definition FROM workflow_versions WHERE workflow_id=%s AND version=%s",
        wid,
        version,
    )["definition"]
    if definition.pop("kind") != "computer":
        raise HTTPException(409, "Retired instructions cannot be restored.")
    definition["agent_ids"] = [
        a["agent_id"]
        for a in c.execute(
            "SELECT agent_id FROM pool WHERE workflow_id=%s ORDER BY agent_id", (wid,)
        )
    ]
    try:
        return Workflow(
            **definition,
            comment=request.reason,
            expected_version=request.expected_version,
        )
    except ValidationError:
        raise HTTPException(
            409,
            "Review the current computer pool and version compatibility before restoring.",
        ) from None
