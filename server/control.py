"""Configuration, run lifecycle and inbound signed webhooks."""

import hmac
import os
import re
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, ValidationError

from . import openai_settings, power, skill_files, sso, triggers
from .auth import COOKIE, admin, member, operator
from .db import (
    AGENT,
    FLOW,
    RUN,
    USER,
    audit,
    digest,
    interrupt,
    one,
    pool,
    token,
)
from .queueing import Run, enqueue

router = APIRouter()
Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Platform = Literal["macos", "windows", "linux"]


class Enable(BaseModel):
    enabled: bool


class Agent(BaseModel):
    name: Label
    platform: Platform


class Skill(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=1024)
    ] = ""
    name: Label
    kind: Literal["computer"] = "computer"
    instructions: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


def validate_paths(paths, platforms):
    if paths is None:
        return
    if set(paths) != platforms:
        raise HTTPException(
            422,
            "Specify apps for every selected computer platform on a Computer Use skill.",
        )
    for platform, entries in paths.items():
        seen = set()
        for path in entries:
            windows = platform == "windows"
            if windows:
                valid = re.fullmatch(r'[A-Za-z]:\\[^<>:"/|?*]+\.exe', path, re.I)
                parts = path[3:].split("\\")
            else:
                valid = path.startswith("/") and (
                    platform != "macos" or path.endswith(".app")
                )
                parts = path[1:].split("/")
            key = path.casefold() if windows else path
            if (
                not valid
                or not path.isprintable()
                or key in seen
                or any(
                    p in ("", ".", "..")
                    or p != p.strip()
                    or (windows and p.endswith("."))
                    for p in parts
                )
            ):
                raise HTTPException(
                    422, f"Use unique absolute local app paths for {platform}."
                )
            seen.add(key)


AppPaths = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=1024)]],
    Field(min_length=1, max_length=6),
]


class AppSelection(BaseModel):
    paths: list[Annotated[str, Field(min_length=1, max_length=1024)]] = Field(max_length=64)


class AppGrants(AppSelection):
    manual: list[Annotated[str, Field(min_length=1, max_length=1024)]] = Field(
        default_factory=list, max_length=32
    )


@router.put("/agents/{aid}/apps")
def approve_apps(aid: int, data: AppGrants, u=Depends(admin)):
    with pool.connection() as c:
        agent = one(c, """SELECT desktop_apps,approved_apps,manual_apps FROM agents
                          WHERE id=%s AND NOT deleted FOR UPDATE""", aid)
        previous = agent["manual_apps"]
        if data.manual and previous is None:
            raise HTTPException(422, "Update the managed macOS worker to add apps.")
        validate_paths({"macos": data.manual}, {"macos"})
        for path in data.manual:
            if not re.fullmatch(r"/(?:System/)?Applications/[^/.][^/]*[.]app", path):
                raise HTTPException(422, "Use a top-level application bundle in Applications.")
        catalog = set(agent["desktop_apps"] or [])
        if catalog.intersection(data.manual):
            raise HTTPException(422, "The app inventory changed. Reopen Manage apps and add the URL again.")
        manual = None if previous is None else {
            path: previous.get(path, "pending") for path in data.manual
        }
        paths = sorted(set(data.paths) | {
            path for path, status in (manual or {}).items() if status == "approved"
        })
        if not set(data.paths).issubset(catalog):
            raise HTTPException(422, "The worker no longer reports this app. Refresh the computer details.")
        if c.execute("SELECT id FROM runs WHERE agent_id=%s AND status='running'", (aid,)).fetchone():
            raise HTTPException(409, "Stop the active run before changing app access.")
        c.execute(
            "UPDATE agents SET approved_apps=%s,manual_apps=%s WHERE id=%s",
            (Jsonb(paths), Jsonb(manual) if manual is not None else None, aid),
        )
        audit(c, u["username"], "agent.apps_updated", aid,
              before=agent["approved_apps"], after=paths, requested=data.manual)
        return {"paths": paths, "manual_apps": manual}


class Workflow(BaseModel):
    app_paths: dict[Platform, AppPaths] | None = None
    name: Label
    skill_id: int
    agent_ids: list[int] = Field(min_length=1, max_length=1000)
    require_approval: bool
    timeout: int = Field(ge=30, le=1800)


class Review(BaseModel):
    approve: bool


@router.get("/state")
def state(request: Request, u=Depends(member)):
    with pool.connection() as c:
        privileged = u["role"] == "admin"
        # Console refreshes every five seconds. Record one access per session window.
        if c.execute(
            """UPDATE sessions SET state_read=now() WHERE digest=%s
               AND (state_read IS NULL OR state_read < now()-interval '15 minutes')""",
            (digest(request.cookies.get(COOKIE, "")),),
        ).rowcount:
            audit(c, u["username"], "access.state", "console", role=u["role"])
        app_fields = ",desktop_apps,approved_apps,desktop_readiness,manual_apps" if privileged else ""
        return dict(
            users=c.execute(f"SELECT {USER} FROM users ORDER BY id").fetchall()
            if privileged
            else [],
            agents=c.execute(
                f"SELECT {AGENT}{app_fields} FROM agents WHERE NOT deleted ORDER BY id"
            ).fetchall(),
            skills=c.execute("SELECT * FROM skills ORDER BY id").fetchall(),
            workflows=c.execute(
                f"SELECT {FLOW} FROM workflows WHERE deleted_at IS NULL ORDER BY id"
            ).fetchall(),
            runs=c.execute(
                f"""SELECT {RUN},latest.last_event,latest.last_event_id FROM runs
                LEFT JOIN LATERAL (SELECT action AS last_event,id AS last_event_id
                  FROM audit WHERE run_id=runs.id ORDER BY id DESC LIMIT 1) latest ON true
                ORDER BY runs.id DESC LIMIT 100"""
            ).fetchall(),
            pending=c.execute(
                f"SELECT {RUN} FROM runs WHERE status='pending' ORDER BY id LIMIT 100"
            ).fetchall(),
            audit=c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100").fetchall()
            if privileged
            else [],
            **openai_settings.summary(c, privileged),
            sso_enabled=sso.enabled(),
            **power.state(c, privileged),
            **triggers.mail_status(c),
        )


@router.post("/agents")
def add_agent(data: Agent, u=Depends(admin)):
    secret = token()
    with pool.connection() as c:
        row = one(
            c,
            f"INSERT INTO agents(name,platform,digest) VALUES(%s,%s,%s) RETURNING {AGENT}",
            data.name,
            data.platform,
            digest(secret),
        )
        audit(c, u["username"], "agent.created", row["id"])
        return dict(row, token=secret)


def revoke(c, aid, actor):
    c.execute("""UPDATE agents SET desktop_apps=NULL,manual_apps=NULL,approved_apps='[]',
                 desktop_readiness=NULL,poll_mode=NULL WHERE id=%s""", (aid,))
    interrupt(
        c,
        "agent_id=%s AND status='running'",
        (aid,),
        "Agent access revoked; check the target.",
        actor,
    )


@router.post("/agents/{aid}/rotate")
def rotate(aid: int, u=Depends(admin)):
    secret = token()
    with pool.connection() as c:
        one(
            c,
            "UPDATE agents SET digest=%s,last_seen=NULL WHERE id=%s AND NOT deleted RETURNING id",
            digest(secret),
            aid,
        )
        revoke(c, aid, u["username"])
        audit(c, u["username"], "agent.rotated", aid)
        return dict(token=secret)


@router.patch("/agents/{aid}")
def update_agent(aid: int, data: Agent | Enable, u=Depends(admin)):
    with pool.connection() as c:
        previous = one(
            c, "SELECT enabled,platform FROM agents WHERE id=%s AND NOT deleted FOR UPDATE", aid
        )
        if isinstance(data, Agent):
            changed = previous["platform"] != data.platform
            c.execute(
                """UPDATE agents SET name=%s, platform=%s,
                   last_seen=CASE WHEN %s THEN NULL ELSE last_seen END WHERE id=%s""",
                (data.name, data.platform, changed, aid),
            )
            if changed:
                revoke(c, aid, u["username"])
            action = "agent.updated"
        else:
            c.execute(
                "UPDATE agents SET enabled=%s,last_seen=NULL WHERE id=%s",
                (data.enabled, aid),
            )
            if not data.enabled:
                revoke(c, aid, u["username"])
            action = "agent.enabled" if data.enabled else "agent.disabled"
        audit(c, u["username"], action, aid, before=previous, after=data.model_dump(exclude={"name"}))
        return one(c, f"SELECT {AGENT} FROM agents WHERE id=%s", aid)


@router.delete("/agents/{aid}")
def delete_agent(aid: int, u=Depends(admin)):
    actor = u["username"]
    with pool.connection() as c:
        # Keep the ID for historical runs, but permanently invalidate the credential.
        one(
            c,
            """UPDATE agents SET deleted=true, enabled=false, last_seen=NULL, digest=%s
                  WHERE id=%s AND NOT deleted RETURNING id""",
            digest(token()),
            aid,
        )
        revoke(c, aid, actor)
        c.execute("DELETE FROM power WHERE agent_id=%s", (aid,))
        flows = c.execute(
            """SELECT id FROM workflows JOIN pool ON workflow_id=id
               WHERE agent_id=%s ORDER BY id FOR UPDATE OF workflows""",
            (aid,),
        ).fetchall()
        c.execute("DELETE FROM pool WHERE agent_id=%s", (aid,))
        for flow in flows:
            wid = flow["id"]
            if not c.execute(
                "SELECT 1 FROM pool WHERE workflow_id=%s", (wid,)
            ).fetchone():
                c.execute("UPDATE workflows SET enabled=false WHERE id=%s", (wid,))
                interrupt(
                    c,
                    "workflow_id=%s AND status='queued'",
                    (wid,),
                    "Last computer removed.",
                    actor,
                    "cancelled",
                )
                audit(c, actor, "workflow.disabled", wid)
        audit(c, actor, "agent.deleted", aid)
        return {"id": aid}


@router.post("/skills")
def skill(data: Skill, u=Depends(admin)):
    return save_skill(data, u["username"])


@router.put("/skills/{sid}")
def edit_skill(sid: int, data: Skill, u=Depends(admin)):
    return save_skill(data, u["username"], sid)


def save_skill(data, actor, sid=None):
    with pool.connection() as c:
        values = (data.name, data.kind, data.instructions, data.description)
        if sid is None:
            row = one(
                c,
                """INSERT INTO skills(name,kind,instructions,description)
                   VALUES(%s,%s,%s,%s) RETURNING *""",
                *values,
            )
            action = "skill.created"
        else:
            old = one(
                c,
                "SELECT kind,name,instructions,description FROM skills WHERE id=%s FOR UPDATE",
                sid,
            )
            if old["kind"] != data.kind:
                raise HTTPException(409, "Retired skill. Create a new skill.")
            if c.execute(
                """SELECT 1 FROM runs r JOIN workflows w ON r.workflow_id=w.id
                   WHERE w.skill_id=%s AND r.status IN ('queued','running') LIMIT 1""",
                (sid,),
            ).fetchone():
                raise HTTPException(409, "Wait for queued and running jobs to finish")
            row = one(
                c,
                """UPDATE skills SET name=%s,kind=%s,instructions=%s,description=%s
                   WHERE id=%s RETURNING *""",
                *values,
                sid,
            )
            action = "skill.updated"
        audit(
            c,
            actor,
            action,
            row["id"],
            kind=row["kind"],
            changed_fields=[
                key
                for key in ("name", "instructions", "description")
                if sid is None or old[key] != row[key]
            ],
            previous_version=digest(old["instructions"]) if sid else None,
            version=digest(row["instructions"]),
        )
        skill_files.write_skill(row)
        return row


@router.delete("/skills/{sid}")
def delete_skill(sid: int, u=Depends(admin)):
    with pool.connection() as c:
        one(c, "SELECT id FROM skills WHERE id=%s FOR UPDATE", sid)
        if c.execute("SELECT 1 FROM workflows WHERE skill_id=%s", (sid,)).fetchone():
            raise HTTPException(409, "A workflow still uses this skill")
        c.execute("DELETE FROM skills WHERE id=%s", (sid,))
        audit(c, u["username"], "skill.deleted", sid)
        skill_files.remove_skill(sid)
        return {"id": sid}


@router.post("/workflows")
def workflow(data: Workflow, u=Depends(admin)):
    return save_workflow(data, u)


def lock_idle(c, wid):
    triggers.locked_workflow(c, wid)
    if c.execute(
        """SELECT 1 FROM runs WHERE workflow_id=%s
           AND status IN ('queued','running') LIMIT 1""",
        (wid,),
    ).fetchone():
        raise HTTPException(
            409, "Wait for queued and running jobs to finish or cancel them first."
        )


@router.delete("/workflows/{wid}")
def delete_workflow(wid: int, u=Depends(admin)):
    with pool.connection() as c:
        lock_idle(c, wid)
        c.execute("DELETE FROM schedules WHERE workflow_id=%s", (wid,))
        c.execute("DELETE FROM email_rules WHERE workflow_id=%s", (wid,))
        c.execute("DELETE FROM pool WHERE workflow_id=%s", (wid,))
        c.execute(
            """UPDATE workflows SET enabled=false, salt=NULL, skill_id=NULL,
               deleted_at=now() WHERE id=%s""",
            (wid,),
        )
        audit(c, u["username"], "workflow.deleted", wid)
        return {"id": wid}


@router.put("/workflows/{wid}")
def update_workflow(wid: int, data: Workflow, u=Depends(admin)):
    return save_workflow(data, u, wid)


def save_workflow(data, u, wid=None):
    ids = sorted(set(data.agent_ids))
    with pool.connection() as c:
        kind = one(c, "SELECT kind FROM skills WHERE id=%s FOR SHARE", data.skill_id)[
            "kind"
        ]
        agents = c.execute(
            "SELECT id,platform FROM agents WHERE id=ANY(%s) AND enabled AND NOT deleted ORDER BY id FOR SHARE",
            (ids,),
        ).fetchall()
        if len(agents) != len(ids):
            raise HTTPException(422, "Invalid or disabled computer")
        if kind != "computer":
            raise HTTPException(409, "Choose an active skill")
        validate_paths(data.app_paths, {a["platform"] for a in agents})
        policy = Jsonb(data.app_paths) if data.app_paths is not None else None
        values = (data.name, data.skill_id, data.require_approval, data.timeout, policy)
        if wid is None:
            action = "workflow.created"
            wid = one(
                c,
                """INSERT INTO workflows(name,skill_id,require_approval,timeout,app_paths)
                   VALUES(%s,%s,%s,%s,%s) RETURNING id""",
                *values,
            )["id"]
        else:
            action = "workflow.updated"
            lock_idle(c, wid)
            if (
                "app_paths" not in data.model_fields_set
                and one(c, "SELECT app_paths FROM workflows WHERE id=%s", wid)[
                    "app_paths"
                ]
                is not None
            ):
                raise HTTPException(
                    409,
                    "Specify app permissions explicitly when editing this workflow.",
                )
            c.execute(
                """UPDATE workflows SET name=%s,skill_id=%s,require_approval=%s,
                   timeout=%s,app_paths=%s WHERE id=%s""",
                (*values, wid),
            )
            c.execute("DELETE FROM pool WHERE workflow_id=%s", (wid,))
        c.execute("INSERT INTO pool SELECT %s,unnest(%s::int[])", (wid, ids))
        audit(
            c,
            u["username"],
            action,
            wid,
            skill_id=data.skill_id,
            agent_ids=ids,
            app_paths=data.app_paths,
            timeout=data.timeout,
            require_approval=data.require_approval,
        )
        return one(c, f"SELECT {FLOW} FROM workflows WHERE id=%s", wid)


@router.patch("/workflows/{wid}")
def toggle_flow(wid: int, data: Enable, u=Depends(admin)):
    with pool.connection() as c:
        previous = one(
            c,
            "SELECT enabled FROM workflows WHERE id=%s AND deleted_at IS NULL FOR UPDATE",
            wid,
        )
        if not previous["enabled"] and data.enabled:
            if not c.execute(
                "SELECT 1 FROM pool WHERE workflow_id=%s", (wid,)
            ).fetchone():
                raise HTTPException(
                    409, "Edit the workflow to assign a registered computer"
                )
            if not c.execute(
                "SELECT 1 FROM workflows w JOIN skills s ON w.skill_id=s.id WHERE w.id=%s AND s.kind='computer'",
                (wid,),
            ).fetchone():
                raise HTTPException(409, "Choose an active skill before enabling")
            triggers.resume(c, wid)
        row = one(
            c,
            f"UPDATE workflows SET enabled=%s WHERE id=%s RETURNING {FLOW}",
            data.enabled,
            wid,
        )
        if not data.enabled:
            interrupt(
                c,
                "workflow_id=%s AND status='queued'",
                (wid,),
                "Workflow disabled.",
                u["username"],
                "cancelled",
            )
        audit(
            c,
            u["username"],
            "workflow.enabled" if data.enabled else "workflow.disabled",
            wid,
            before=previous,
            after=data.model_dump(),
        )
        return row


def signing_secret(salt):
    return hmac.digest(
        os.environ["HOOK_MASTER"].encode(), salt.encode(), "sha256"
    ).hex()


@router.post("/workflows/{wid}/webhook")
def webhook(wid: int, data: Enable, u=Depends(admin)):
    salt = token() if data.enabled else None
    with pool.connection() as c:
        one(
            c,
            "UPDATE workflows SET salt=%s WHERE id=%s AND deleted_at IS NULL RETURNING id",
            salt,
            wid,
        )
        audit(c, u["username"], "webhook.rotated" if salt else "webhook.disabled", wid)
    return dict(secret=signing_secret(salt) if salt else None)


@router.post("/workflows/{wid}/run", status_code=202)
def manual(wid: int, data: Run, u=Depends(operator)):
    with pool.connection() as c:
        return enqueue(c, wid, data, u["username"])


@router.post("/hooks/{wid}", status_code=202)
def inbound(wid: int, request: Request):
    stamp = request.headers.get("X-Relaydesk-Timestamp", "")
    sig = request.headers.get("X-Relaydesk-Signature", "")
    key = request.headers.get("Idempotency-Key", "")
    if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,120}", key):
        raise HTTPException(400, "Invalid or missing Idempotency-Key")
    if (
        not re.fullmatch("[0-9]{10}", stamp)
        or abs(time.time() - int(stamp)) > 300
        or not re.fullmatch("[a-f0-9]{64}", sig)
    ):
        raise HTTPException(401, "Invalid or expired signature")
    body = request.state.raw
    with pool.connection() as c:
        salt = one(
            c,
            "SELECT salt FROM workflows WHERE id=%s AND salt IS NOT NULL FOR SHARE",
            wid,
        )["salt"]
        message = f"{stamp}.{key}.".encode() + body
        if not hmac.compare_digest(
            sig, hmac.digest(signing_secret(salt).encode(), message, "sha256").hex()
        ):
            raise HTTPException(401, "Invalid signature")
        try:
            data = Run.model_validate_json(body)
        except ValidationError:
            raise HTTPException(
                422, "Expected a JSON object with a non-empty input string"
            ) from None
        return enqueue(c, wid, data, f"hook:{wid}", key, source="webhook")


@router.get("/runs")
def run_history(
    page: int = Query(1, ge=1, le=2147483647),
    size: int = Query(10, ge=1, le=250),
    q: str = Query("", max_length=200),
    status: Literal["queued", "running", "pending", "approved", "rejected",
                    "succeeded", "failed", "cancelled", "uncertain"] | None = None,
    source: Literal["manual", "schedule", "webhook", "email"] | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
    sort: Literal["id", "workflow", "status", "source", "computer", "started"] = "started",
    direction: Literal["asc", "desc"] = "desc",
    u=Depends(member),
):
    # Include queued runs in chronological order before they have a start time.
    timestamp = "coalesce(r.started_at,r.created_at)"
    order = {
        "id": "r.id", "workflow": "lower(w.name)", "status": "r.status",
        "source": "r.source", "computer": "lower(a.name)", "started": timestamp,
    }[sort]
    way = "ASC" if direction == "asc" else "DESC"
    conditions, args = [], []
    for condition, value in (
        ("r.status = %s", status), ("r.source = %s", source),
        (timestamp + " >= %s", since), (timestamp + " < %s", until),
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
    with pool.connection() as c:
        # Keep the count and page consistent if a worker updates a run mid-read.
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        total = c.execute("SELECT count(*) AS n" + tables, args).fetchone()["n"]
        rows = c.execute(
            """SELECT r.id,w.name AS workflow,a.name AS computer,r.source,r.status,
                      r.created_at,r.started_at""" + tables +
            f" ORDER BY {order} {way}, r.id {way} LIMIT %s OFFSET %s",
            [*args, size, (page - 1) * size],
        ).fetchall()
        return dict(total=total, rows=rows)


@router.get("/runs/{rid}")
def get_run(rid: int, u=Depends(member)):
    with pool.connection() as c:
        audit(c, u["username"], "access.run", rid)
        return one(c, f"SELECT {RUN} FROM runs WHERE id=%s", rid)


@router.post("/runs/{rid}/cancel")
def cancel(rid: int, u=Depends(operator)):
    with pool.connection() as c:
        if not interrupt(
            c,
            "id=%s AND status IN ('queued','running')",
            (rid,),
            "Cancellation requested; check for partial effects.",
            u["username"],
            "cancelled",
        ):
            raise HTTPException(409, "Run is not active")
        return one(c, f"SELECT {RUN} FROM runs WHERE id=%s", rid)


@router.post("/runs/{rid}/review")
def review(rid: int, data: Review, u=Depends(admin)):
    status = "approved" if data.approve else "rejected"
    with pool.connection() as c:
        row = one(
            c,
            f"UPDATE runs SET status=%s WHERE id=%s AND status='pending' RETURNING {RUN}",
            status,
            rid,
            code=409,
            detail="Run is not pending review",
        )
        audit(c, u["username"], "run." + status, rid)
        return row
