import re

from fastapi import HTTPException

from server.core.audit import audit
from server.core.database import RUN, interrupt, one, pool
from server.queueing import enqueue


def manual(wid, data, u):
    with pool.connection() as c:
        return enqueue(c, wid, data, u["username"])


def run_history(page, size, q, status, source, since, until, sort, direction, u):
    # Include queued runs in chronological order before they have a start time.
    timestamp = "coalesce(r.started_at,r.created_at)"
    order = {
        "id": "r.id",
        "workflow": "lower(w.name)",
        "status": "r.status",
        "source": "r.source",
        "computer": "lower(a.name)",
        "started": timestamp,
    }[sort]
    way = "ASC" if direction == "asc" else "DESC"
    conditions, args = [], []
    for condition, value in (
        ("r.status = %s", status),
        ("r.source = %s", source),
        (timestamp + " >= %s", since),
        (timestamp + " < %s", until),
    ):
        if value is not None:
            conditions.append(condition)
            args.append(value)
    term = q.strip()
    if term:
        if re.fullmatch(r"#?[0-9]+", term):
            conditions.append("r.id = %s")
            rid = int(term.lstrip("#"))
            args.append(rid if rid < 2**63 else -1)
        else:
            conditions.append("""(strpos(lower(w.name), lower(%s)) > 0 OR
                strpos(lower(a.name), lower(%s)) > 0 OR strpos(lower(r.actor), lower(%s)) > 0)""")
            args.extend([term] * 3)
    tables = """ FROM runs r JOIN workflows w ON w.id=r.workflow_id
                 LEFT JOIN agents a ON a.id=r.agent_id"""
    if conditions:
        tables += " WHERE " + " AND ".join(conditions)
    with pool.connection() as c:
        # Keep the count and page consistent if a worker updates a run mid-read.
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        total = c.execute("SELECT count(*) AS n" + tables, args).fetchone()["n"]
        rows = c.execute(
            """SELECT r.id,w.name AS workflow,a.name AS computer,r.source,r.status,
                      r.created_at,r.started_at"""
            + tables
            + f" ORDER BY {order} {way}, r.id {way} LIMIT %s OFFSET %s",
            [*args, size, (page - 1) * size],
        ).fetchall()
        return dict(total=total, rows=rows)


def get_run(rid, u):
    with pool.connection() as c:
        audit(c, u["username"], "access.run", rid)
        return one(c, f"SELECT {RUN} FROM runs WHERE id=%s", rid)


def cancel(rid, u):
    with pool.connection() as c:
        if not interrupt(
            c,
            "id=%s AND status IN ('queued','running')",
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
