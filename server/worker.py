import asyncio

"""Lease protocol. Never keep a database transaction open during inference."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import model
from .control import Platform
from .db import KEY, MODEL, audit, digest, one, pool, token

router = APIRouter(prefix="/agent")


class Poll(BaseModel):
    platform: Platform
    mode: Literal["browser", "desktop"] = "browser"


class Lease(BaseModel):
    id: int
    lease: str = Field(max_length=100)


class Finish(Lease):
    result: str = Field(max_length=12000)
    error: str = Field(max_length=1000)


class Step(Lease):
    image: str = Field(max_length=model.MAX_IMAGE_CHARS)
    feedback: str = Field(max_length=1000)


def authenticate(c, request):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    return one(
        c,
        """UPDATE agents SET last_seen=now() WHERE digest=%s AND enabled
             RETURNING id,platform""",
        digest(auth[7:]),
        code=401,
        detail="Unknown or disabled agent",
    )


@router.post("/claim")
def claim(data: Poll, request: Request):
    with pool.connection() as c:
        agent = authenticate(c, request)
        aid = agent["id"]
        if data.platform != agent["platform"] or (
            data.platform == "linux" and data.mode == "desktop"
        ):
            raise HTTPException(403, "Agent registration mismatch")
        if c.execute(
            "SELECT id FROM runs WHERE agent_id=%s AND status='running'", (aid,)
        ).fetchone():
            return {"job": None}
        job = c.execute(
            """SELECT r.id,r.input,s.instructions,s.kind,w.timeout
            FROM pool p JOIN workflows w ON p.workflow_id=w.id JOIN runs r ON r.workflow_id=w.id
            JOIN skills s ON w.skill_id=s.id
            WHERE p.agent_id=%s AND w.enabled AND r.status='queued'
              AND (%s OR s.kind='computer')
            ORDER BY r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
            (aid, data.mode == "browser"),
        ).fetchone()
        if job:
            lease = token()
            c.execute(
                """UPDATE runs SET agent_id=%s,status='running',started_at=now(),
                expires=now()+interval '30 seconds',deadline=now()+%s*interval '1 second',lease=%s
                WHERE id=%s""",
                (aid, job["timeout"], digest(lease), job["id"]),
            )
            job["lease"] = lease
            audit(c, f"agent:{aid}", "run.started", job["id"])
    return {"job": job}


ACTIVE = """id=%s AND agent_id=%s AND lease=%s AND status='running'
          AND expires>clock_timestamp() AND deadline>clock_timestamp()"""


def active(data, aid):
    return data.id, aid, digest(data.lease)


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


def decide(data: Step, request: Request):
    marker = token()
    with pool.connection() as c:
        aid = authenticate(c, request)["id"]
        job = one(
            c,
            f"""UPDATE runs SET step_token=%s,steps=steps+1
             WHERE {ACTIVE} AND step_token IS NULL AND steps<%s
             RETURNING input,history,workflow_id""",
            marker,
            *active(data, aid),
            model.MAX_STEPS,
            code=409,
            detail="Lease inactive, decision pending or step limit reached",
        )
        spec = one(
            c,
            """SELECT instructions FROM skills s JOIN workflows w ON w.skill_id=s.id
               WHERE w.id=%s AND kind='computer'""",
            job["workflow_id"],
            code=403,
            detail="Not a computer skill",
        )
    try:
        decision, history = model.step(
            api_key=KEY,
            model=MODEL,
            instructions=spec["instructions"],
            user_input=job["input"],
            image=data.image,
            feedback=data.feedback,
            history=job["history"],
        )
    except model.ModelError as exc:
        with pool.connection() as c:
            if c.execute(
                """UPDATE runs SET status='failed',finished_at=now(),error=%s,lease=NULL,
                         history='[]',step_token=NULL WHERE id=%s AND step_token=%s""",
                (str(exc), data.id, marker),
            ).rowcount:
                audit(c, f"agent:{aid}", "run.model_failed", data.id)
        raise HTTPException(502, str(exc)) from None
    with pool.connection() as c:
        authenticate(c, request)
        one(
            c,
            f"UPDATE runs SET history=%s,step_token=NULL WHERE {ACTIVE} AND step_token=%s RETURNING id",
            Jsonb(history),
            *active(data, aid),
            marker,
            code=409,
            detail="Lease inactive",
        )
        audit(c, f"agent:{aid}", "run.step", data.id)
    return decision
