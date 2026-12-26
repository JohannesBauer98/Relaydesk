"""Outbound host inventory, admin bindings and demand-driven power operations."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from server.auth import admin
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest, one, pool, token

from .scheduler import expire as expire
from .scheduler import reconcile, schedule

router = APIRouter()
inbound_router = APIRouter()
Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$")]
Action = Literal["start", "resume", "wake", "suspend", "shutdown"]


class Limits(BaseModel):
    max_starts: int = Field(ge=1, le=100)
    max_running: int = Field(ge=1, le=1000)

    def model_post_init(self, context):
        if self.max_starts > self.max_running:
            raise ValueError("Too many concurrent starts")


class Host(Limits):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class Enable(BaseModel):
    enabled: bool


class Unlink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host_id: None


class Policy(BaseModel):
    host_id: int
    target: Key
    auto_start: bool
    auto_resume: bool
    idle_action: Literal["none", "suspend", "shutdown"]
    idle_minutes: int = Field(ge=1, le=1440)
    startup_timeout: int = Field(ge=30, le=3600)


class Target(BaseModel):
    key: Key
    provider: Key
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: Literal["running", "off", "suspended", "transitioning", "unknown"]
    actions: list[Action] = Field(max_length=5)


class Receipt(BaseModel):
    id: str = Field(max_length=64)
    ok: bool


class Poll(BaseModel):
    targets: list[Target] = Field(max_length=100)
    receipts: list[Receipt] = Field(default_factory=list, max_length=100)


def state(c, privileged):
    hosts = (
        c.execute("""
        SELECT id,name,enabled,last_seen,max_running,max_starts,targets,
          coalesce(enabled AND last_seen>now()-interval '45 seconds',false) AS online
        FROM hosts ORDER BY id""").fetchall()
        if privileged
        else []
    )
    for host in hosts:
        for target in host["targets"]:
            target.pop("fingerprint")
    links = c.execute("""
        SELECT p.agent_id,p.host_id,p.target,p.auto_start,p.auto_resume,p.idle_action,
          p.idle_minutes,p.startup_timeout,p.status,p.run_id,
          CASE WHEN p.phase='stopping' THEN p.phase
            WHEN NOT h.enabled OR h.last_seen IS NULL OR h.last_seen<=now()-interval '45 seconds'
            THEN 'offline' ELSE p.phase END AS phase,
          CASE WHEN a.last_seen>now()-interval '30 seconds' THEN a.readiness END AS readiness
        FROM power p JOIN hosts h ON h.id=p.host_id JOIN agents a ON a.id=p.agent_id
        ORDER BY p.agent_id""").fetchall()
    return dict(hosts=hosts, power=links)


@router.post("/hosts")
def create(data: Host, u=Depends(admin)):
    secret = token()
    with pool.connection() as c:
        host = one(
            c,
            """INSERT INTO hosts(name,digest,max_starts,max_running)
            VALUES(%s,%s,%s,%s) RETURNING id""",
            data.name,
            digest(secret),
            data.max_starts,
            data.max_running,
        )
        audit(c, u["username"], "host.created", host["id"])
        return dict(host, token=secret)


@router.delete("/hosts/{hid}")
def delete_host(hid: int, u=Depends(admin)):
    with pool.connection() as c:
        # Serialize with configuration and host polls before checking bindings.
        host = one(c, "SELECT id FROM hosts WHERE id=%s FOR UPDATE", hid)
        if c.execute("SELECT 1 FROM power WHERE host_id=%s", (hid,)).fetchone():
            raise HTTPException(409, "Unlink all computers before deleting this host.")
        c.execute("DELETE FROM hosts WHERE id=%s", (hid,))
        audit(c, u["username"], "host.deleted", hid)
        return host


@router.post("/hosts/{hid}/limits")
def limits(hid: int, data: Limits, u=Depends(admin)):
    with pool.connection() as c:
        row = one(
            c,
            "UPDATE hosts SET max_starts=%s,max_running=%s WHERE id=%s RETURNING id",
            data.max_starts,
            data.max_running,
            hid,
        )
        audit(c, u["username"], "host.limits", hid, **data.model_dump())
        return row


def reset(c, hid):
    # A previous credential or session can no longer establish ownership.
    c.execute(
        """UPDATE power SET owned_since=NULL,command=NULL,phase=NULL,run_id=NULL,
        status='unknown' WHERE host_id=%s""",
        (hid,),
    )


@router.post("/hosts/{hid}/enabled")
def enable(hid: int, data: Enable, u=Depends(admin)):
    with pool.connection() as c:
        row = one(
            c,
            "UPDATE hosts SET enabled=%s,last_seen=NULL WHERE id=%s RETURNING id",
            data.enabled,
            hid,
        )
        reset(c, hid)
        audit(
            c, u["username"], "host.enabled" if data.enabled else "host.disabled", hid
        )
        return row


@router.post("/hosts/{hid}/rotate")
def rotate(hid: int, u=Depends(admin)):
    secret = token()
    with pool.connection() as c:
        one(
            c,
            "UPDATE hosts SET digest=%s,last_seen=NULL WHERE id=%s RETURNING id",
            digest(secret),
            hid,
        )
        reset(c, hid)
        audit(c, u["username"], "host.rotated", hid)
        return dict(token=secret)


@router.post("/agents/{aid}/power")
def configure(aid: int, data: Policy | Unlink, u=Depends(admin)):
    with pool.connection() as c:
        if isinstance(data, Policy):
            h = one(
                c,
                "SELECT targets FROM hosts WHERE id=%s AND enabled FOR UPDATE",
                data.host_id,
            )
            t = next((t for t in h["targets"] if t["key"] == data.target), None)
            if not t:
                raise HTTPException(409, "Unknown host target")
            actions = set(t["actions"])
            if (
                (data.auto_start and not actions.intersection({"start", "wake"}))
                or (data.auto_resume and "resume" not in actions)
                or (data.idle_action != "none" and data.idle_action not in actions)
            ):
                raise HTTPException(409, "Unsupported power operation")
        one(c, "SELECT id FROM agents WHERE id=%s AND NOT deleted FOR UPDATE", aid)
        previous = c.execute(
            "SELECT phase,deadline>now() AS active FROM power WHERE agent_id=%s FOR UPDATE",
            (aid,),
        ).fetchone()
        if (
            previous
            and previous["active"]
            and previous["phase"] in ("starting", "waiting", "stopping")
        ):
            raise HTTPException(409, "Power operation in progress")
        if c.execute(
            "SELECT 1 FROM runs WHERE agent_id=%s AND status IN ('running','awaiting_approval')", (aid,)
        ).fetchone():
            raise HTTPException(409, "Computer is busy")
        c.execute("DELETE FROM power WHERE agent_id=%s", (aid,))
        if isinstance(data, Policy):
            c.execute(
                """INSERT INTO power(agent_id,host_id,target,fingerprint,status,
               auto_start,auto_resume,idle_action,idle_minutes,startup_timeout)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    aid,
                    data.host_id,
                    data.target,
                    t["fingerprint"],
                    t["status"],
                    data.auto_start,
                    data.auto_resume,
                    data.idle_action,
                    data.idle_minutes,
                    data.startup_timeout,
                ),
            )
        audit(c, u["username"], "agent.power", aid, policy=data.model_dump())
        return {"id": aid}


@inbound_router.post("/agent/host")
def poll(data: Poll, request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Host credentials required")
    inventory = {t.key: t for t in data.targets}
    if len(inventory) != len(data.targets):
        raise HTTPException(422, "Duplicate inventory target")
    receipts = {r.id: r.ok for r in data.receipts}
    with pool.connection() as c:
        host = one(
            c,
            """SELECT id,workspace_id,max_running,max_starts,last_seen IS NULL OR last_seen<now()-interval '45 seconds' AS stale
            FROM hosts WHERE digest=%s AND enabled FOR UPDATE""",
            digest(auth[7:]),
            code=401,
            detail="Unknown or disabled host",
        )
        hid = host["id"]
        request.state.actor = f"host:{hid}"
        request.state.workspace = host["workspace_id"]
        if host["stale"]:
            audit(c, request.state.actor, "host.connected", hid)
            c.execute("UPDATE power SET owned_since=NULL WHERE host_id=%s", (hid,))
        c.execute(
            "UPDATE hosts SET last_seen=now(),targets=%s WHERE id=%s",
            (Jsonb([t.model_dump() for t in data.targets]), hid),
        )
        rows = c.execute(
            """
            SELECT p.*,a.enabled,p.deadline-p.startup_timeout*interval '1 second' AS requested_at,p.deadline<=now() AS expired,
                   EXISTS(SELECT FROM runs r JOIN pool m ON m.workflow_id=r.workflow_id
                          WHERE r.id=p.run_id AND r.status='queued' AND m.agent_id=p.agent_id) AS queued
            FROM power p JOIN agents a ON a.id=p.agent_id
            WHERE p.host_id=%s ORDER BY p.agent_id FOR UPDATE OF p""",
            (hid,),
        ).fetchall()
        for row in rows:
            reconcile(
                c,
                dict(row, stale=host["stale"]),
                inventory.get(row["target"]),
                receipts,
            )
        return {"commands": schedule(c, host, inventory) if controls.power_enabled else []}
