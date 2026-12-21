import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb

from server.core.audit import audit
from server.core.database import digest, one, pool
from server.runs import lifecycle
from server.runs.lifecycle import ACTIVE, active

from .inference import decide
from .leases import authenticate
from .schemas import ActionReport, Finish, Lease, Poll, Step, Verify

router = APIRouter(prefix="/agent")
LIMIT = int(os.getenv("RELAYDESK_INFERENCE_LIMIT", "8"))
inference = ThreadPoolExecutor(max_workers=LIMIT, thread_name_prefix="inference")
slots = BoundedSemaphore(2 * LIMIT)


@router.post("/verify")
def verify(data: Verify, request: Request):
    """Check credentials without a heartbeat, inventory update or lease."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    with pool.connection() as c:
        agent = one(
            c,
            "SELECT platform FROM agents WHERE digest=%s AND enabled",
            digest(auth[7:]),
            code=401,
            detail="Unknown or disabled agent",
        )
        if agent["platform"] != data.platform:
            raise HTTPException(403, "Agent registration mismatch")
    return {"verified": True}


@router.post("/claim")
def claim(data: Poll, request: Request):
    with pool.connection() as c:
        agent = authenticate(c, request, data)
        aid = agent["id"]
        if data.platform != agent["platform"]:
            raise HTTPException(403, "Agent registration mismatch")
        policy = c.execute(
            "SELECT phase FROM power WHERE agent_id=%s FOR UPDATE", (aid,)
        ).fetchone()
        managed = data.mode == "managed"
        managed_ready = (
            managed
            and data.desktop_readiness == "ready"
            and bool(agent["approved_apps"])
        )
        if policy and policy["phase"] == "stopping":
            return {"job": None}
        if c.execute(
            "SELECT id FROM runs WHERE agent_id=%s AND status='running'", (aid,)
        ).fetchone():
            return {"job": None}
        job = c.execute(
            """SELECT r.id,r.input,s.instructions,s.kind,w.timeout,w.skill_id,
                   w.app_paths -> %s::text AS app_paths
            FROM pool p JOIN workflows w ON p.workflow_id=w.id JOIN runs r ON r.workflow_id=w.id
            JOIN skills s ON w.skill_id=s.id
            WHERE p.agent_id=%s AND w.enabled AND r.status='queued'
              AND s.kind='computer'
              AND ((w.app_paths IS NULL AND %s)
                OR (w.app_paths ? %s AND (%s OR
                    (%s AND (w.app_paths -> %s::text) <@ %s::jsonb))))
            ORDER BY r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
            (
                data.platform,
                aid,
                managed_ready
                or (not managed and (not policy or data.readiness == "ready")),
                data.platform,
                data.mode == "desktop"
                and data.path_filter
                and (not policy or data.readiness == "ready"),
                managed_ready,
                data.platform,
                Jsonb(agent["approved_apps"]),
            ),
        ).fetchone()
        if job:
            # Snapshot local consent for this lease. Legacy lists can only narrow it.
            if managed and job["app_paths"] is None:
                job["app_paths"] = agent["approved_apps"]
            lifecycle.start(c, aid, job)
    return {"job": job}


@router.post("/heartbeat")
def heartbeat(data: Lease, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        update = c.execute(
            f"UPDATE runs SET expires=now()+interval '30 seconds' WHERE {ACTIVE}",
            active(data, aid),
        )
        return {"cancel": update.rowcount == 0}


@router.post("/finish")
def finish(data: Finish, request: Request):
    if not (data.error.strip() or data.result.strip()):
        raise HTTPException(422, "Empty result")
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        return lifecycle.finish(c, data, aid)


@router.post("/step")
async def step(data: Step, request: Request):
    # Separate capacity from both FastAPI sync routes and asyncio maintenance.
    if not slots.acquire(blocking=False):
        raise HTTPException(503, "Inference capacity exhausted")
    try:
        future = inference.submit(copy_context().run, decide, data, request)
    except Exception:
        slots.release()
        raise
    # Cancellation of the HTTP request cannot stop an already running thread.
    future.add_done_callback(lambda _: slots.release())
    return await asyncio.wrap_future(future)


@router.post("/action")
def report(data: ActionReport, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        row = one(
            c,
            f"""SELECT history, action_cursor FROM runs WHERE {ACTIVE}
            AND steps=%s AND step_token IS NULL FOR UPDATE""",
            *active(data, aid),
            data.step,
            code=409,
            detail="Inactive step",
        )
        actions = row["history"][-1]["actions"] if row["history"] else []
        cursor = 2 * (data.index - 1) + int(data.phase != "started")
        if data.index > len(actions) or cursor != row["action_cursor"]:
            raise HTTPException(409, "Unexpected action sequence")
        c.execute(
            "UPDATE runs SET action_cursor=%s WHERE id=%s",
            (-1 if data.phase == "failed" else cursor + 1, data.id),
        )
        audit(
            c,
            f"agent:{aid}",
            "action." + data.phase,
            data.id,
            step=data.step,
            index=data.index,
            kind=actions[data.index - 1]["type"],
        )
    return {"ok": True}
