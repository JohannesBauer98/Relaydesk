"""Run transitions. Keep the condition, mutation and audit in one transaction."""

from fastapi import HTTPException

from server.core.audit import audit
from . import approvals, previews
from server.core.database import RUN, digest, one, pool, token

ACTIVE = """id=%s AND agent_id=%s AND lease=%s AND status='running'
          AND expires>clock_timestamp() AND deadline>clock_timestamp()"""

# Use the run's pinned state. A workflow may change after the failure.
RUN_PHASE = """CASE WHEN approval IS NOT NULL THEN 'approved'
                   WHEN preparation_hash IS NOT NULL THEN 'preparation'
                   ELSE 'execution' END"""


def active(data, aid):
    return data.id, aid, digest(data.lease)


def interrupt(c, where, args, reason, actor="system", status="uncertain", *, failure_code=None):
    # Never reissue a lease after an ambiguous desktop side effect.
    rows = c.execute(
        f"""UPDATE runs SET status=%s,error=%s,finished_at=now(),history='[]',
                       lease=NULL,step_token=NULL WHERE ({where})
                       RETURNING id, steps, {RUN_PHASE} AS phase""",
        (status, reason, *args),
    )
    for row in rows:
        failure = (
            dict(failure_code=failure_code, step=row["steps"], phase=row["phase"])
            if failure_code else {}
        )
        audit(c, actor, "run." + status, row["id"], reason=reason, **failure)
    return rows.rowcount


def start(c, aid, job):
    lease = token()
    c.execute(
        """UPDATE runs SET agent_id=%s,worker_mode=%s,status='running',started_at=coalesce(started_at,now()),
        expires=now()+interval '30 seconds',deadline=now()+%s*interval '1 second',lease=%s
        WHERE id=%s""",
        (aid, "desktop", job["timeout"], digest(lease), job["id"]),
    )
    job["lease"] = lease
    job["trace_actions"] = True
    audit(
        c,
        f"agent:{aid}",
        "run.started",
        job["id"],
        skill_id=job["skill_id"],
        version=digest(job["instructions"]),
        mode="desktop",
        app_paths=job["app_paths"],
    )


def pause(c, data, aid):
    if not data.result.strip():
        raise HTTPException(422, "Empty preparation result")
    image = previews.decode(data.image)
    row = one(
        c,
        f"""UPDATE runs SET result=%s WHERE {ACTIVE} AND step_token IS NULL
        AND preparation_hash IS NOT NULL AND approval IS NULL RETURNING steps""",
        data.result, *active(data, aid), code=409, detail="No active preparation",
    )
    return approvals.prepare(c, data.id, row["steps"], image)


def finish(c, data, aid):
    row = one(
        c,
        f"""UPDATE runs SET status=CASE WHEN %s THEN 'failed'
        WHEN (SELECT require_approval FROM workflows WHERE id=runs.workflow_id) THEN 'pending'
        ELSE 'succeeded' END, result=%s,error=%s,finished_at=now(),history='[]',lease=NULL
        WHERE {ACTIVE} AND step_token IS NULL
        AND (preparation_hash IS NULL OR approval IS NOT NULL OR %s)
        RETURNING status, steps, {RUN_PHASE} AS phase""",
        bool(data.error),
        data.result,
        data.error,
        *active(data, aid), bool(data.error),
        code=409,
        detail="Lease inactive",
    )
    steps = row.pop("steps")
    phase = row.pop("phase")
    failure = {}
    if data.error:
        # Existing workers report text. Only recognize fixed messages, never copy
        # agent-provided error text into the audit.
        code = {
            "Workflow step limit reached.": "STEP_LIMIT_REACHED",
            "Cannot close a pre-existing window.": "WINDOW_NOT_VERIFIED",
        }.get(data.error, "AGENT_FAILED")
        failure = dict(failure_code=code, phase=phase, step=steps or None)
    audit(c, f"agent:{aid}", "run." + row["status"], data.id, **failure)
    return row


def cancel(rid, u):
    with pool.connection() as c:
        if not interrupt(
            c,
            "id=%s AND status IN ('queued','running','awaiting_approval')",
            (rid,),
            "Cancellation requested; check for partial effects.",
            u["username"],
            "cancelled",
        ):
            raise HTTPException(409, "Run is not active")
        return one(c, f"SELECT {RUN} FROM runs WHERE id=%s", rid)


def review(rid, data, u):
    status = "approved" if data.approve else "rejected"
    with pool.connection() as c:
        row = one(
            c,
            f"UPDATE runs SET status=%s WHERE id=%s AND status='pending' RETURNING {RUN}",
            status,
            rid,
            code=409,
            detail="Run is not pending review",
        )
        audit(c, u["username"], "run." + status, rid)
        return row
