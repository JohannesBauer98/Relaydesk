"""Outbound host inventory, admin bindings and demand-driven power operations."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .auth import admin
from .db import audit, digest, one, pool, token

router = APIRouter()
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
          CASE WHEN NOT h.enabled OR h.last_seen IS NULL OR h.last_seen<=now()-interval '45 seconds'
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
            "SELECT 1 FROM runs WHERE agent_id=%s AND status='running'", (aid,)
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


def event(c, row, action, outcome="succeeded"):
    if row["run_id"]:
        audit(
            c,
            "host:" + str(row["host_id"]),
            "run.power_" + action,
            row["run_id"],
            outcome=outcome,
            agent_id=row["agent_id"],
            operation=row["operation"],
        )
    else:
        audit(
            c,
            "host:" + str(row["host_id"]),
            "agent.power_" + action,
            row["agent_id"],
            outcome=outcome,
            operation=row["operation"],
        )


def reconcile(c, row, target, receipts):
    """Only acknowledged startups with uninterrupted observations can own idle shutdown."""
    phase = row["phase"]
    valid = target and target.fingerprint == row["fingerprint"]
    status = target.status if valid else "unknown"
    receipt = receipts.get(row["command"])
    owned = row["owned_since"]
    rid = row["run_id"]
    command = row["command"]
    if not row["enabled"]:
        phase, command, owned, rid = None, None, None, None
    elif not valid:
        phase, command, owned, rid = "failed", None, None, None
    elif phase in ("starting", "waiting", "stopping"):
        if receipt is False:
            phase, command, owned = "failed", None, None
            event(c, row, "failed", "failed")
        elif phase == "stopping" and status in ("suspended", "off"):
            phase, command, owned = None, None, None
            event(c, row, "stopped")
        elif row["expired"]:
            phase, command, owned = "timeout", None, None
            event(c, row, "timeout", "failed")
        elif receipt is True:
            command = None
            if phase == "starting":
                phase = "waiting"
                if row["operation"] != "wake" and not row["stale"]:
                    owned = row["requested_at"]
            event(c, row, "accepted")
    if rid and not row["queued"] and phase != "starting":
        if phase == "waiting":
            event(c, row, "released")
        phase, rid, command = None, None, None
    if (
        status != "running"
        and phase != "waiting"
        and not (receipt and status == "transitioning")
    ):
        owned = None
    if phase == "waiting" and row["status"] == "running" and status != "running":
        owned = None
    c.execute(
        """UPDATE power SET phase=%s,status=%s,run_id=%s,command=%s,owned_since=%s
        WHERE agent_id=%s""",
        (phase, status, rid, command, owned, row["agent_id"]),
    )


def dispatch(c, row, operation, rid=None):
    command = token()
    phase = "starting" if rid else "stopping"
    c.execute(
        """UPDATE power SET command=%s,operation=%s,phase=%s,run_id=%s,
                 deadline=now()+startup_timeout*interval '1 second',owned_since=NULL
                 WHERE agent_id=%s""",
        (command, operation, phase, rid, row["agent_id"]),
    )
    event(c, dict(row, run_id=rid, operation=operation), "requested", "requested")
    return dict(id=command, target=row["target"], action=operation)


def demand(c, row):
    # A run lock serializes competing hosts. An awake compatible worker gets first refusal.
    return c.execute(
        """
        SELECT r.id FROM runs r JOIN pool p ON p.workflow_id=r.workflow_id
        JOIN workflows w ON w.id=r.workflow_id JOIN skills s ON s.id=w.skill_id
        JOIN agents fr ON fr.id=p.agent_id
        WHERE p.agent_id=%s AND w.enabled AND r.status='queued'
          AND (s.kind='computer' OR %s::text IS DISTINCT FROM 'desktop')
          AND (fr.poll_mode IS DISTINCT FROM 'managed' OR w.app_paths IS NULL
               OR (w.app_paths -> fr.platform) <@ fr.approved_apps)
          AND NOT EXISTS (SELECT FROM power b WHERE b.run_id=r.id AND b.phase IN ('starting','waiting'))
          AND NOT EXISTS (
            SELECT FROM pool q JOIN agents a ON a.id=q.agent_id
            LEFT JOIN power b ON b.agent_id=a.id
            WHERE q.workflow_id=r.workflow_id AND a.enabled
              AND a.last_seen>now()-interval '30 seconds'
              AND (s.kind='computer' OR a.poll_mode IS DISTINCT FROM 'desktop')
              AND b.phase IS DISTINCT FROM 'stopping'
              AND CASE WHEN a.poll_mode='managed' AND w.app_paths IS NOT NULL
                       THEN a.desktop_readiness='ready' AND (w.app_paths -> a.platform) <@ a.approved_apps
                       ELSE (b.agent_id IS NULL AND a.poll_mode IS DISTINCT FROM 'managed')
                            OR a.readiness='ready' END
              AND NOT EXISTS (SELECT FROM runs x WHERE x.agent_id=a.id AND x.status='running'))
        ORDER BY r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
        (row["agent_id"], row["poll_mode"]),
    ).fetchone()


def schedule(c, host, inventory):
    rows = c.execute(
        """
        SELECT p.*,a.enabled,a.poll_mode,coalesce(a.last_seen>now()-interval '30 seconds',false) AS online,
          EXISTS(SELECT FROM runs WHERE agent_id=a.id AND status='running') AS busy
        FROM power p JOIN agents a ON a.id=p.agent_id WHERE host_id=%s ORDER BY p.agent_id""",
        (host["id"],),
    ).fetchall()
    active = {
        t.key for t in inventory.values() if t.status in ("running", "transitioning")
    }
    pending = {r["target"] for r in rows if r["phase"] in ("starting", "waiting")}
    slots = min(
        host["max_starts"] - len(pending), host["max_running"] - len(active | pending)
    )
    commands = []
    for row in rows:
        t = inventory.get(row["target"])
        if not t or row["phase"] or not row["enabled"] or row["busy"]:
            continue
        if (
            row["owned_since"]
            and t.status == "running"
            and row["idle_action"] in t.actions
            and row["online"]
        ):
            # Fail closed after a lost lease, cancellation, failure or uncertain result.
            safe = c.execute(
                """
                SELECT 1 FROM runs WHERE agent_id=%s AND started_at>=%s
                HAVING count(*)>0 AND bool_and(status IN ('succeeded','approved','rejected','pending'))
                    AND max(finished_at)<now()-%s*interval '1 minute'
                    AND NOT EXISTS (SELECT FROM runs r JOIN pool p ON p.workflow_id=r.workflow_id
                                    WHERE p.agent_id=%s AND r.status='queued')""",
                (
                    row["agent_id"],
                    row["owned_since"],
                    row["idle_minutes"],
                    row["agent_id"],
                ),
            ).fetchone()
            if safe:
                commands.append(dispatch(c, row, row["idle_action"]))
        elif slots > 0 and not row["online"]:
            action = None
            if row["auto_resume"] and t.status == "suspended":
                action = "resume"
            elif row["auto_start"]:
                action = {"off": "start", "unknown": "wake"}.get(t.status)
            if action in t.actions:
                job = demand(c, row)
                if job:
                    commands.append(dispatch(c, row, action, job["id"]))
                    slots -= 1
    return commands


@router.post("/agent/host")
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
            """SELECT id,max_running,max_starts,last_seen<now()-interval '45 seconds' AS stale
            FROM hosts WHERE digest=%s AND enabled FOR UPDATE""",
            digest(auth[7:]),
            code=401,
            detail="Unknown or disabled host",
        )
        hid = host["id"]
        request.state.actor = f"host:{hid}"
        if host["stale"]:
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
        return {"commands": schedule(c, host, inventory)}


def expire():
    """Release startup slots even when a host stops polling completely."""
    with pool.connection() as c:
        for row in c.execute("""
            UPDATE power SET phase='timeout',command=NULL,owned_since=NULL
            WHERE agent_id IN (SELECT agent_id FROM power
              WHERE deadline<=now() AND phase IN ('starting','waiting','stopping')
              ORDER BY agent_id FOR UPDATE SKIP LOCKED)
            RETURNING *"""):
            event(c, row, "timeout", "failed")
