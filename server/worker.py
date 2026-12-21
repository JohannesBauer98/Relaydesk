import asyncio

"""Lease protocol. Never keep a database transaction open during inference."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictBool

from . import model
from .control import AppSelection, Platform, validate_paths
from .db import audit, digest, one, pool, token
from .openai_settings import credentials

router = APIRouter(prefix="/agent")


Readiness = Literal["ready", "locked", "app_missing", "unavailable"]


class Poll(BaseModel):
    path_filter: bool = Field(default=False, strict=True)
    readiness: Readiness | None = None
    desktop_readiness: Readiness | None = None
    desktop_apps: AppSelection | None = None
    checked_apps: dict[str, StrictBool] | None = Field(default=None, max_length=32)
    platform: Platform
    mode: Literal["desktop", "managed"] = "desktop"


class Lease(BaseModel):
    id: int
    lease: str = Field(max_length=100)


class Finish(Lease):
    result: str = Field(max_length=12000)
    error: str = Field(max_length=1000)


class Step(Lease):
    full_desktop: StrictBool = False
    multi_app: bool = False
    shortcut_modifier: Literal["cmd", "ctrl"] | None = None
    can_close_window: StrictBool = False
    # Accept legacy workers during rolling upgrades.
    can_close_browser: StrictBool = False
    browser_modifier: Literal["cmd", "ctrl"] | None = None
    image: str = Field(max_length=model.MAX_IMAGE_CHARS)
    feedback: str = Field(max_length=1000)


def authenticate(c, request, poll=None):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    agent = one(
        c,
        """SELECT id,platform,connected,approved_apps,manual_apps FROM agents WHERE digest=%s AND enabled FOR UPDATE""",
        digest(auth[7:]),
        code=401,
        detail="Unknown or disabled agent",
    )
    request.state.actor = f"agent:{agent['id']}"
    if not agent["connected"]:
        audit(c, request.state.actor, "agent.connected", agent["id"])
    if poll:
        manual = None
        if poll.mode == "managed":
            if poll.desktop_apps is None or poll.desktop_readiness is None:
                raise HTTPException(422, "Missing desktop inventory or readiness")
            paths = poll.desktop_apps.paths
            validate_paths({poll.platform: paths}, {poll.platform})
            approved = set(agent["approved_apps"]).intersection(paths)
            approved.difference_update(agent["manual_apps"] or {})
            if poll.platform == "macos" and poll.checked_apps is not None:
                manual = agent["manual_apps"] or {}
                for path, status in manual.items():
                    if status == "unavailable":
                        continue
                    if path not in poll.checked_apps:
                        manual[path] = "pending"
                        continue
                    result = "approved" if poll.checked_apps[path] else "unavailable"
                    if result != status:
                        manual[path] = result
                        audit(c, request.state.actor, "agent.app_checked", agent["id"],
                              path=path, result=result)
                    if result == "approved":
                        approved.add(path)
            agent["approved_apps"] = sorted(approved)
        else:
            paths = None
            agent["approved_apps"] = []
        c.execute(
            """UPDATE agents SET last_seen=now(),connected=true,readiness=%s,poll_mode=%s,
               desktop_apps=%s,approved_apps=%s,desktop_readiness=%s,manual_apps=%s WHERE id=%s""",
            (poll.readiness, poll.mode, Jsonb(paths) if paths is not None else None,
             Jsonb(agent["approved_apps"]), poll.desktop_readiness,
             Jsonb(manual) if manual is not None else None, agent["id"]),
        )
        agent["manual_apps"] = manual
    else:
        c.execute(
            "UPDATE agents SET last_seen=now(),connected=true WHERE id=%s", (agent["id"],)
        )
    return agent


class Verify(BaseModel):
    platform: Platform


@router.post("/verify")
def verify(data: Verify, request: Request):
    """Check credentials without a heartbeat, inventory update or lease."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    with pool.connection() as c:
        agent = one(
            c, "SELECT platform FROM agents WHERE digest=%s AND enabled",
            digest(auth[7:]), code=401, detail="Unknown or disabled agent",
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
                data.mode == "desktop" and data.path_filter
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
            path for path, status in agent["manual_apps"].items() if status != "unavailable"
        ]
    return response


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
        agent = authenticate(c, request)
        aid = agent["id"]
        job = one(
            c,
            f"""UPDATE runs SET step_token=%s,steps=steps+1
             WHERE {ACTIVE} AND step_token IS NULL AND steps<%s
             RETURNING input,history,workflow_id,steps,openai_model""",
            marker,
            *active(data, aid),
            model.MAX_STEPS,
            code=409,
            detail="Lease inactive, decision pending or step limit reached",
        )
        _, api_key, _ = credentials(c)
        spec = one(
            c,
            """SELECT instructions, w.app_paths FROM skills s JOIN workflows w ON w.skill_id=s.id
               WHERE w.id=%s AND kind='computer'""",
            job["workflow_id"],
            code=403,
            detail="Not a computer skill",
        )

        if data.full_desktop and (data.multi_app or spec["app_paths"] is not None):
            raise HTTPException(422, "Full desktop is incompatible with app restrictions")

    def trace(status, metadata):
        # Commit independently so a late response survives cancellation.
        with pool.connection() as c:
            audit(
                c,
                "system",
                "openai." + status,
                data.id,
                step=job["steps"],
                agent_id=aid,
                **metadata,
            )

    try:
        decision, history = model.step(
            api_key=api_key,
            model=job["openai_model"],
            instructions=spec["instructions"],
            user_input=job["input"],
            image=data.image,
            feedback=data.feedback,
            multi_app=data.multi_app,
            desktop_platform=agent["platform"] if data.full_desktop else None,
            shortcut_modifier=data.shortcut_modifier or data.browser_modifier,
            can_close_window=data.can_close_window if data.shortcut_modifier else data.can_close_browser,
            history=job["history"],
            trace=trace,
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
            f"UPDATE runs SET history=%s,step_token=NULL,action_cursor=0 WHERE {ACTIVE} AND step_token=%s RETURNING id",
            Jsonb(history),
            *active(data, aid),
            marker,
            code=409,
            detail="Lease inactive",
        )
        audit(
            c,
            f"agent:{aid}",
            "run.step",
            data.id,
            step=job["steps"],
            actions=[a["type"] for a in decision["actions"]],
        )
    if data.browser_modifier and not data.shortcut_modifier and decision.get("close_window"):
        decision["close_browser"] = decision.pop("close_window")
    return decision


class ActionReport(Lease):
    step: int = Field(ge=1, le=model.MAX_STEPS)
    index: int = Field(ge=1, le=model.MAX_ACTIONS)
    phase: Literal["started", "completed", "failed"]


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
