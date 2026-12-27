import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import Lock

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb

from server.agents.release import VERSION, compatible
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest, one, pool
from server.runs import approvals, cleanup, lifecycle, previews
from server.runs.lifecycle import ACTIVE, active

from .inference import decide
from .leases import authenticate
from .schemas import ActionReport, Finish, Lease, Pause, Poll, Step, Verify

router = APIRouter(prefix="/agent")
LIMIT = int(os.getenv("RELAYDESK_INFERENCE_LIMIT", "8"))
inference = ThreadPoolExecutor(max_workers=LIMIT, thread_name_prefix="inference")
slots = asyncio.BoundedSemaphore(LIMIT)
inflight = {}
inflight_lock = Lock()


def capacity_available(c):
    # Serialize only eligible starts. A separate READ COMMITTED statement sees
    # the previous claimant's commit, including claims from other API processes.
    c.execute("SELECT pg_advisory_xact_lock(481232)")
    running = c.execute("SELECT id FROM runs WHERE status IN ('running','awaiting_approval')").fetchall()
    # A cancelled lease may still have an outstanding provider call on this process.
    with inflight_lock:
        occupied = {row["id"] for row in running}.union(inflight.values())
    return len(occupied) < LIMIT


@router.post("/verify")
def verify(data: Verify, request: Request):
    """Check credentials without a heartbeat, inventory update or lease."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    with pool.connection() as c:
        agent = one(
            c,
            "SELECT id,workspace_id,platform FROM agents WHERE digest=%s AND enabled",
            digest(auth[7:]),
            code=401,
            detail="Unknown or disabled agent",
        )
        request.state.actor = f"agent:{agent['id']}"
        request.state.workspace = agent["workspace_id"]
        if agent["platform"] != data.platform:
            raise HTTPException(403, "Agent registration mismatch")
        match = compatible(data.agent_version)
        audit(
            c, request.state.actor, "agent.incompatible" if match is False else "agent.verified",
            agent["id"], outcome="failed" if match is False else "succeeded",
            agent_version=data.agent_version, compatible=match,
        )
    if match is None:
        return {"verified": True}
    return {"verified": match, "compatible": match, "server_version": VERSION}


@router.post("/claim")
def claim(data: Poll, request: Request):
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock_shared(481233)")
        agent = authenticate(c, request, data)
        aid = agent["id"]
        if data.platform != agent["platform"]:
            raise HTTPException(403, "Agent registration mismatch")
        if compatible(data.agent_version) is False:
            return {"job": None, "incompatible": True}
        # Even without a host policy, honor explicit negative readiness.
        if data.readiness not in (None, "ready"):
            return {"job": None}
        policy = c.execute(
            "SELECT phase FROM power WHERE agent_id=%s FOR UPDATE", (aid,)
        ).fetchone()
        managed = data.mode == "managed"
        if controls.managed_only and not managed:
            return {"job": None}
        managed_ready = (
            managed
            and data.desktop_readiness == "ready"
            and bool(agent["approved_apps"])
        )
        if policy and policy["phase"] == "stopping":
            return {"job": None}
        if c.execute(
            "SELECT id FROM runs WHERE agent_id=%s AND status IN ('running','awaiting_approval')", (aid,)
        ).fetchone():
            return {"job": None}
        if controls.parallel:
            c.execute("SELECT pg_advisory_xact_lock(481232)")
        job = c.execute(
            """SELECT r.id,r.input,s.instructions,s.kind,w.timeout,w.skill_id,
                   w.max_steps-r.steps AS remaining_steps,w.loop_detection,
                   w.app_paths -> %s::text AS app_paths,
                   w.approval IS NOT NULL AS pause_for_approval
            FROM pool p JOIN workflows w ON p.workflow_id=w.id JOIN runs r ON r.workflow_id=w.id
            JOIN skills s ON w.skill_id=s.id
            WHERE p.agent_id=%s AND w.enabled AND r.status='queued'
              AND (%s::int[] IS NULL OR w.id=ANY(%s::int[]))
              AND NOT %s AND (w.approval IS NULL OR (%s AND w.approval->>'mode'='continue'))
              AND (%s=0 OR r.created_at>clock_timestamp()-%s*interval '1 second')
              AND (%s=0 OR (SELECT count(*) FROM runs busy WHERE busy.workspace_id=r.workspace_id
                            AND busy.status IN ('running','awaiting_approval'))<%s)
              AND s.kind='computer' AND r.approval IS NULL
              AND (r.source<>'service' OR EXISTS(
                SELECT FROM service_accounts svc JOIN workspace_access a ON a.workspace_id=svc.workspace_id AND a.user_id=svc.owner_id
                WHERE svc.workspace_id=r.workspace_id AND svc.workflow_id=w.id AND 'service:'||svc.id=r.actor
                AND svc.digest IS NOT NULL AND svc.expires_at>now() AND a.admin))
              AND (r.source<>'manual' OR EXISTS(
                SELECT FROM workspace_access a JOIN users u ON a.user_id=u.id
                WHERE a.workspace_id=r.workspace_id AND u.username=r.actor AND 'run'=ANY(a.permissions)))
              AND ((w.app_paths IS NULL AND %s)
                OR (w.app_paths ? %s AND (%s OR
                    (%s AND (w.app_paths -> %s::text) <@ %s::jsonb))))
            ORDER BY r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
            (
                data.platform,
                aid,
                controls.workflows, controls.workflows, controls.simulation_only, data.approval_pause,
                controls.queue_seconds, controls.queue_seconds,
                controls.parallel, controls.parallel,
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
        if not job or not capacity_available(c):
            return {"job": None}
        # Snapshot local consent for this lease. Legacy lists can only narrow it.
        if managed and job["app_paths"] is None:
            job["app_paths"] = agent["approved_apps"]
        lifecycle.start(c, aid, job)
        if job["pause_for_approval"]:
            approvals.pin(c, job["id"])
    return {"job": job}


@router.post("/heartbeat")
def heartbeat(data: Lease, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        update = c.execute(
            """UPDATE runs SET expires=clock_timestamp()+interval '30 seconds'
               WHERE id=%s AND agent_id=%s AND lease=%s AND expires>clock_timestamp()
               AND ((status='running' AND deadline>clock_timestamp()) OR status='awaiting_approval')""",
            active(data, aid),
        )
        return {"cancel": update.rowcount == 0}


@router.post("/pause")
def pause(data: Pause, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        image = previews.decode(data.image)
        fingerprint = lifecycle.pause(c, data, aid)
    if not fingerprint:
        return {"status": "failed"}
    # Publish only committed requests, so maintenance cannot evict an in-flight pause.
    previews.remember(data.id, fingerprint, image)
    return {"status": "awaiting_approval"}


@router.post("/continuation")
def continuation(data: Lease, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        return approvals.resume(c, *active(data, aid))


@router.post("/finish")
def finish(data: Finish, request: Request):
    if not (data.error.strip() or data.result.strip()):
        raise HTTPException(422, "Empty result")
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        return lifecycle.finish(c, data, aid)


@router.post("/step")
async def step(data: Step, request: Request):
    # Existing leases can temporarily exceed the limit after a configuration
    # change. Wait outside the database and revalidate the lease in decide().
    loop = asyncio.get_running_loop()
    await slots.acquire()
    try:
        with inflight_lock:
            future = inference.submit(copy_context().run, decide, data, request)
            inflight[future] = data.id
    except Exception:
        slots.release()
        raise

    def release(done):
        # Cancelling an HTTP request cannot stop a running thread.
        with inflight_lock:
            del inflight[done]
        loop.call_soon_threadsafe(slots.release)

    future.add_done_callback(release)
    return await asyncio.wrap_future(future)


@router.post("/action")
def report(data: ActionReport, request: Request):
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        # The preparation result occupies one history entry across the pause.
        row = one(
            c,
            f"""SELECT history, action_cursor, steps FROM runs WHERE {ACTIVE}
            AND jsonb_array_length(history)=%s AND (step_token IS NULL OR
                (step_token=%s AND approval#>>'{{cleanup,state}}'='issued')) FOR UPDATE""",
            *active(data, aid),
            data.step,
            cleanup.TOKEN,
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
            step=row["steps"],
            index=data.index,
            kind=actions[data.index - 1]["type"],
        )
    return {"ok": True}
