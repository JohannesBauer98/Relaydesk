import re

from fastapi import HTTPException

from server.core.audit import audit, audit_access
from server.core.scope import current
from server.core.database import RUN_DETAIL, one, pool
from server.runs.queueing import Run, enqueue


def manual(wid, data, u):
    with pool.connection() as c:
        return enqueue(c, wid, data, u["username"])


def retry(rid, u):
    with pool.connection() as c:
        original = one(
            c,
            """SELECT id,workflow_id,workflow_version,status,input FROM runs
               WHERE id=%s FOR SHARE""",
            rid,
        )
        if original["status"] != "failed":
            raise HTTPException(409, "Only failed runs can be retried.")
        if not original["input"] or not original["workflow_version"]:
            raise HTTPException(409, "Original input or workflow version unavailable.")
        return enqueue(
            c, original["workflow_id"], Run(input=original["input"]), u["username"],
            retry=original,
        )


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
    with pool.connection(history=True) as c:
        # Keep the count and page consistent if a worker updates a run mid-read.

        total = c.execute("SELECT count(*) AS n" + tables, args).fetchone()["n"]
        rows = c.execute(
            """SELECT r.id,r.workflow_version,w.name AS workflow,a.name AS computer,r.source,r.status,
                      r.created_at,r.started_at"""
            + tables
            + f" ORDER BY {order} {way}, r.id {way} LIMIT %s OFFSET %s",
            [*args, size, (page - 1) * size],
        ).fetchall()
    # Revalidate and audit before releasing the read-only snapshot to the caller.
    with pool.connection() as c:
        audit_access(c, u, current.get().session, "run_history")
    return dict(total=total, rows=rows)


def get_run(rid, u):
    with pool.connection() as c:
        audit(c, u["username"], "access.run", rid)
        fields = (
            RUN_DETAIL
            if "content" in u["permissions"]
            else "id,workflow_id,workflow_version,agent_id,status,source,created_at,started_at,finished_at"
        )
        return one(c, f"SELECT {fields} FROM runs WHERE id=%s", rid)
