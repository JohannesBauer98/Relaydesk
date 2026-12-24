"""Run transitions. Keep the condition, mutation and audit in one transaction."""

from fastapi import HTTPException

from server.core.audit import audit
from . import approvals
from server.core.database import RUN, digest, one, pool, token

ACTIVE = """id=%s AND agent_id=%s AND lease=%s AND status='running'
          AND expires>clock_timestamp() AND deadline>clock_timestamp()"""


def active(data, aid):
    return data.id, aid, digest(data.lease)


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


def finish(c, data, aid):
    row = one(
        c,
        f"""UPDATE runs SET status=CASE WHEN %s THEN 'failed'
        WHEN (SELECT require_approval FROM workflows WHERE id=runs.workflow_id) THEN 'pending'
        ELSE 'succeeded' END, result=%s,error=%s,finished_at=now(),history='[]',lease=NULL
        WHERE {ACTIVE} AND step_token IS NULL RETURNING status, steps, approval IS NULL AND (SELECT approval IS NOT NULL FROM workflows WHERE id=runs.workflow_id) AS prepare""",
        bool(data.error),
        data.result,
        data.error,
        *active(data, aid),
        code=409,
        detail="Lease inactive",
    )
    steps = row.pop("steps")
    if row.pop("prepare") and not data.error:
        return approvals.prepare(c, data.id, steps)
    audit(c, f"agent:{aid}", "run." + row["status"], data.id)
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
