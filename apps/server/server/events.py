"""Read-only projections over the append-only event stream."""

import csv
import io
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.encoders import jsonable_encoder

from server.core.audit import audit
from server.core.database import one, pool

from .auth import auditor, member

router = APIRouter()


@router.get("/runs/{rid}/events")
def timeline(rid: int, u=Depends(member)):
    with pool.connection() as c:
        one(c, "SELECT id FROM runs WHERE id=%s", rid)
        audit(c, u["username"], "access.timeline", rid)
        if "content" not in u["permissions"]:
            return c.execute(
                "SELECT id,run_id,action,outcome,created_at,'{}'::jsonb AS details FROM audit WHERE run_id=%s AND starts_with(action,'run.') ORDER BY id",
                (rid,),
            ).fetchall()
        return c.execute(
            "SELECT * FROM audit WHERE run_id=%s ORDER BY id", (rid,)
        ).fetchall()


def csv_export(rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        rows[0].keys()
        if rows
        else [
            "id",
            "actor",
            "action",
            "target",
            "created_at",
            "run_id",
            "details",
            "request_id",
            "outcome",
            "workflow_id",
            "agent_id",
        ]
    )
    for row in rows:
        fields = []
        for value in row.values():
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False)
            if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                value = "'" + value
            fields.append(value)
        writer.writerow(fields)
    return stream.getvalue()


@router.get("/audit")
def audit_page(
    before: int | None = None,
    run_id: int | None = None,
    workflow_id: int | None = None,
    agent_id: int | None = None,
    actor: str = "",
    action: str = "",
    outcome: str = "",
    since: datetime | None = None,
    until: datetime | None = None,
    q: str = Query("", max_length=200),
    export: Literal["csv", "json"] | None = None,
    u=Depends(auditor),
):
    full = "admin" in u["permissions"]
    columns = (
        "a.*"
        if full
        else "a.id,a.actor,a.action,a.target,a.request_id,a.run_id,a.outcome,a.created_at,'{}'::jsonb AS details"
    )
    conditions = []
    values = []
    for condition, value in [
        ("a.id < %s", before),
        ("a.run_id=%s", run_id),
        (
            "(r.workflow_id=%s OR (split_part(a.action,'.',1) IN ('workflow','webhook','schedule','email') AND a.target=%s::text))",
            workflow_id,
        ),
        (
            "(r.agent_id=%s OR (a.action LIKE 'agent.%%' AND a.target=%s::text))",
            agent_id,
        ),
        ("a.actor=%s", actor),
        ("starts_with(a.action,%s)", action),
        ("a.outcome=%s", outcome),
        ("a.created_at >= %s", since),
        ("a.created_at < %s", until),
        (
            "strpos(lower(concat_ws(' ',a.id,a.actor,a.action,a.target,a.request_id,a.details)),lower(%s))>0"
            if full
            else "strpos(lower(concat_ws(' ',a.id,a.actor,a.action,a.target)),lower(%s))>0",
            q,
        ),
    ]:
        if value is not None and value != "":
            conditions.append(condition)
            values.extend([value] * condition.count("%s"))
    where = " AND ".join(conditions) or "true"
    with pool.connection() as c:
        rows = c.execute(
            f"""SELECT {columns},r.workflow_id,r.agent_id FROM audit a
            LEFT JOIN runs r ON r.id=a.run_id WHERE {where} ORDER BY a.id DESC LIMIT 200""",
            values,
        ).fetchall()
        audit(
            c,
            u["username"],
            "access.export" if export else "access.audit",
            "audit",
            format=export,
            count=len(rows),
            first=rows[0]["id"] if rows else None,
            last=rows[-1]["id"] if rows else None,
        )
    if not export:
        return rows
    return Response(
        csv_export(rows) if export == "csv" else json.dumps(jsonable_encoder(rows)),
        media_type="text/csv" if export == "csv" else "application/json",
        headers={"Content-Disposition": f'attachment; filename="audit.{export}"'},
    )


@router.get("/runs/{rid}/diagnostics")
def diagnostics(rid: int, u=Depends(auditor)):
    """Project only fixed run outcomes. The scoped transaction rechecks access."""
    from relaydesk_diagnostics import clean, utc

    with pool.connection() as c:
        one(c, "SELECT id FROM runs WHERE id=%s", rid)
        rows = c.execute(
            """SELECT outcome, created_at, request_id FROM audit
            WHERE run_id=%s AND starts_with(action,'run.')
            ORDER BY id DESC LIMIT 201""",
            (rid,),
        ).fetchall()
        audit(c, u["username"], "access.diagnostics", rid, records=min(len(rows), 200))
    result = []
    for row in reversed(rows[:200]):
        code = (row["outcome"] or "").upper()
        try:
            result.append(
                clean(
                    dict(
                        schema=1,
                        source="app",
                        utc=utc(row["created_at"].timestamp()),
                        code=code,
                        phase="run",
                        level="WARN" if code in ("FAILED", "UNCERTAIN") else "INFO",
                        request_id=row["request_id"],
                    )
                )
            )
        except ValueError:
            continue
    return {"events": result, "omitted": len(rows) - len(result)}
