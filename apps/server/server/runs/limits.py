"""Serialize workspace admission and charge a fixed allowance before each decision."""

from fastapi import HTTPException

from server.core.audit import audit
from server.core.controls import controls


def admit(c, wid, workspace, key):
    if controls.workflows is not None and wid not in controls.workflows:
        raise HTTPException(403, "Workflow outside deployment policy")
    if not controls.queue_limit:
        return
    c.execute("SELECT pg_advisory_xact_lock(481234,%s)", (workspace,))
    if (
        key is not None
        and c.execute(
            "SELECT FROM runs WHERE workflow_id=%s AND request_id=%s", (wid, key)
        ).fetchone()
    ):
        return
    if (
        c.execute(
            "SELECT count(*) AS n FROM runs WHERE workspace_id=%s AND status='queued'",
            (workspace,),
        ).fetchone()["n"]
        >= controls.queue_limit
    ):
        raise HTTPException(429, "Workspace queue full")


def reserve(c, rid, workspace):
    cents = controls.decision_cents
    if not cents:
        return True
    c.execute("SELECT pg_advisory_xact_lock(481235,%s)", (workspace,))
    row = c.execute(
        """SELECT monthly_budget*100 AS budget,
          (SELECT coalesce(sum((details->>'cents')::bigint),0) FROM audit
           WHERE workspace_id=%s AND action='run.reserved'
           AND created_at>=date_trunc('month',now(),'UTC')) AS spent
          FROM workspaces WHERE id=%s""",
        (workspace, workspace),
    ).fetchone()
    if not row["budget"] or row["spent"] + cents > row["budget"]:
        return False
    audit(c, "system", "run.reserved", rid, cents=cents)
    return True
