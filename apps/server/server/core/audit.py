from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar

from psycopg.types.json import Jsonb
from relaydesk_diagnostics import event

request_id = ContextVar("request_id", default=None)


def audit(c, actor, action, target, *, outcome=None, **details):
    if outcome is None:
        status = action.split(".")[-1]
        if status == "model_failed":
            status = "failed"
        outcome = (
            status
            if status
            in {
                "failed",
                "skipped",
                "cancelled",
                "uncertain",
                "rejected",
                "pending",
                "started",
                "queued",
                "approved",
                "requested",
            }
            else "succeeded"
        )
    try:
        c.execute(
            "INSERT INTO audit(actor,action,target,details,request_id,outcome,created_at) VALUES (%s,%s,%s,%s,%s,%s,clock_timestamp())",
            (actor, action, str(target), Jsonb(details), request_id.get(), outcome),
        )
    except Exception as exc:
        if action not in ("request.failed", "request.denied"):
            event("AUDIT_FAILED", "ERROR", request_id=request_id.get(), exc=exc)
        raise
    pending = _run_events.get()
    if pending is not None and action.startswith("run."):
        pending.append((action, outcome, request_id.get(), target))


_run_events = ContextVar("run_events", default=None)


@contextmanager
def committed_run_events():
    # Bound diagnostic memory during bulk changes. PostgreSQL retains every audit row.
    pending = deque(maxlen=256)
    marker = _run_events.set(pending)
    try:
        yield
    finally:
        _run_events.reset(marker)
    # Reached only after a successful exit from the pool transaction.
    for action, outcome, rid, target in pending:
        intermediate = outcome == "succeeded" and action != "run.succeeded"
        event(
            "RUN_EVENT" if intermediate else outcome.upper(),
            "WARN" if outcome in ("failed", "uncertain") else "INFO",
            phase="run",
            run_event=action.removeprefix("run."),
            request_id=rid,
            run=target,
        )


def audit_access(c, user, session, kind):
    key = f"{kind}:{user['workspace_id']}"
    if c.execute(
        """UPDATE sessions
           SET access_windows=jsonb_set(access_windows,ARRAY[%s::text],to_jsonb(now()))
           WHERE digest=%s AND coalesce((access_windows->>%s)::timestamptz,
                 '-infinity'::timestamptz) < now()-interval '15 minutes'""",
        (key, session, key),
    ).rowcount:
        audit(c, user["username"], "access." + kind, "console", role=user["role"])
