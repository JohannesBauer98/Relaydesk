import asyncio

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb

from server.core.audit import audit
from server.core.database import digest, one, pool, token

from .inference import decide
from .leases import ACTIVE, active, authenticate
from .schemas import ActionReport, Finish, Lease, Poll, Step, Verify

router = APIRouter(prefix="/agent")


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
                not managed and (not policy or data.readiness == "ready"),
                data.platform,
                data.mode == "desktop"
                and data.path_filter
                and (not policy or data.readiness == "ready"),
                managed and data.desktop_readiness == "ready",
                data.platform,
                Jsonb(agent["approved_apps"]),
            ),
        ).fetchone()
        if job:
            lease = token()
            c.execute(
                """UPDATE runs SET agent_id=%s,worker_mode=%s,status='running',started_at=now(),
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
    response = {"job": job}
    if agent["manual_apps"] is not None:
        response["manual_apps"] = [
            path
            for path, status in agent["manual_apps"].items()
            if status != "unavailable"
        ]
    return response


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
        row = one(
            c,
            f"""UPDATE runs SET status=CASE WHEN %s THEN 'failed'
            WHEN (SELECT require_approval FROM workflows WHERE id=runs.workflow_id) THEN 'pending'
            ELSE 'succeeded' END, result=%s,error=%s,finished_at=now(),history='[]',lease=NULL
            WHERE {ACTIVE} AND step_token IS NULL RETURNING status""",
            bool(data.error),
            data.result,
            data.error,
            *active(data, aid),
            code=409,
            detail="Lease inactive",
        )
        audit(c, f"agent:{aid}", "run." + row["status"], data.id)
        return row


@router.post("/step")
async def step(data: Step, request: Request):
    # Use the asyncio executor for inference, leaving FastAPI workers available
    # to renew leases, poll, and cancel even while model responses are slow.
    return await asyncio.to_thread(decide, data, request)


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
