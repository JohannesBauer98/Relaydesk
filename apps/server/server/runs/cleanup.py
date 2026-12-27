"""One fixed close request on the original lease. Never enter model inference."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest

# Keep step_token occupied until the lease ends. Even a server without cleanup
# support cannot dispatch the approved instructions or accept a normal finish.
TOKEN = "cleanup"
LIMIT_SECONDS = 20


def observation(data):
    """Compare the same capture mode, shortcut and PNG without retaining pixels."""
    if data.shortcut_modifier and data.multi_app != data.full_desktop:
        return dict(image_hash=digest(data.image), modifier=data.shortcut_modifier, multi_app=data.multi_app)
    return None


def schedule(c, r, status, reason, actor):
    g = r["approval"]
    field = "close_on_rejection" if status == "action_rejected" else "close_on_timeout"
    if not g["rule"].get(field) or "approved_by" in g or r["status"] != "awaiting_approval":
        return False

    # No close for legacy workers, unverified windows or missing observations.
    history = r["history"]
    if history and len(history) == r["steps"] and history[-1].get("close_guard"):
        g["cleanup"] = {"outcome": status, "state": "pending"}
        reserved = c.execute(
            """UPDATE runs SET status='running', approval=%s, error=%s, step_token=%s,
               deadline=clock_timestamp()+%s*interval '1 second'
               WHERE id=%s AND lease IS NOT NULL AND expires>clock_timestamp()
               AND step_token IS NULL AND status='awaiting_approval'""",
            (Jsonb(g), reason, TOKEN, min(LIMIT_SECONDS, g["remaining"]), r["id"]),
        )
        if reserved.rowcount:
            audit(c, actor, "run.cleanup_requested", r["id"], outcome="requested")
            return True

    g["cleanup"] = {"outcome": status, "state": "skipped"}
    audit(c, actor, "run.cleanup_skipped", r["id"], outcome="skipped")
    return False


def end(c, r, actor, state):
    g = r["approval"]
    cleanup = g["cleanup"]
    cleanup["state"] = state
    c.execute(
        """UPDATE runs SET status=%s,approval=%s,lease=NULL,step_token=NULL,
           history='[]',finished_at=clock_timestamp() WHERE id=%s""",
        (cleanup["outcome"], Jsonb(g), r["id"]),
    )
    audit(c, actor, "run.cleanup_" + state, r["id"],
          outcome="succeeded" if state == "closed" else state)


def resume(c, r, aid, valid):
    # The deadline starts at the rejection or expiry, not at acknowledgement.
    remaining = r["cleanup_seconds"]
    if not valid or controls.simulation_only or not remaining or remaining < 1:
        end(c, r, "system", "skipped")
        return {"status": "stopped"}
    g = r["approval"]
    g["cleanup"]["state"] = "checking"
    c.execute("UPDATE runs SET approval=%s WHERE id=%s", (Jsonb(g), r["id"]))
    audit(c, f"agent:{aid}", "run.cleanup_checking", r["id"], outcome="started")
    return {"status": "running", "timeout": remaining, "cleanup_only": True}


def step(c, r, data, aid, permitted):
    g = r["approval"]
    history = r["history"]
    if g["cleanup"]["state"] != "checking":
        raise HTTPException(409, "Cleanup unavailable")
    if not (
        permitted and data.can_close_window and history and history[-1].get("close_guard")
        and history[-1]["close_guard"] == observation(data)
    ):
        end(c, r, f"agent:{aid}", "skipped")
        return None

    action = {"type": "keypress", "keys": [data.shortcut_modifier, "w"]}
    g["cleanup"]["state"] = "issued"
    history.append({"actions": [action]})
    c.execute(
        """UPDATE runs SET steps=steps+1,history=%s,approval=%s,action_cursor=0
           WHERE id=%s""", (Jsonb(history), Jsonb(g), r["id"]),
    )
    audit(c, f"agent:{aid}", "run.cleanup_issued", r["id"], outcome="started")
    return {"actions": [action], "result": "Window cleanup", "close_window": True}


def finish(c, r, data, aid):
    closed = r["approval"]["cleanup"]["state"] == "issued" and r["action_cursor"] == 2
    if not data.error and not closed:
        raise HTTPException(409, "Missing cleanup receipts")
    state = "failed" if data.error else "closed"
    end(c, r, f"agent:{aid}", state)
    # The worker acknowledges just the close operation. The original decision
    # remains the run outcome, even when the close itself succeeded.
    return {"status": "failed" if data.error else "succeeded",
            "run_status": r["approval"]["cleanup"]["outcome"]}
