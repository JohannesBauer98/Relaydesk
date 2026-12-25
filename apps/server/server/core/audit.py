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
    if action.startswith("run."):
        event(
            outcome.upper(),
            "WARN" if outcome in ("failed", "uncertain") else "INFO",
            phase="run",
            request_id=request_id.get(),
            run=target,
        )
    c.execute(
        "INSERT INTO audit(actor,action,target,details,request_id,outcome,created_at) VALUES (%s,%s,%s,%s,%s,%s,clock_timestamp())",
        (actor, action, str(target), Jsonb(details), request_id.get(), outcome),
    )
