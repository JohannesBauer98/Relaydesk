"""Workspace administration. Access mutations serialize with console transactions."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from server import skill_files
from server.auth import admin, identity, organization, workspace_path
from server.core.audit import audit
from server.core.database import digest, one, pool, token
from server.core.scope import set_workspace
from server.integrations import sso
from server.runs.lifecycle import interrupt
from server.runs.queueing import Run, enqueue

router = APIRouter()
scoped = APIRouter(dependencies=[Depends(workspace_path)])
ROOT = "/workspaces/{workspace_id}"


class Named(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: str = Field(min_length=1, max_length=64)


class Grant(BaseModel, extra="forbid"):
    role: str = Field(min_length=1, max_length=64)
    days: int | None = Field(default=None, ge=1, le=365)
    revision: int


class Block(BaseModel, extra="forbid", str_strip_whitespace=True):
    reason: str = Field(min_length=1, max_length=240)
    revision: int


class Group(Named):
    role: str
    revision: int


class Role(Named):
    permissions: set[Literal["run", "content", "review", "audit"]]


class Account(Named):
    workflow_id: int


class Computers(Named):
    agent_ids: set[int] = Field(min_length=1, max_length=1000)


class Budget(BaseModel, extra="forbid"):
    cost_center: str = Field(max_length=64)
    monthly_budget: int | None = Field(default=None, gt=0, le=999999999)


def protect_admins(c):
    if c.execute("""SELECT 1 FROM workspaces w WHERE NOT EXISTS(
        SELECT FROM workspace_memberships m JOIN workspace_access a USING(workspace_id,user_id)
        WHERE m.workspace_id=w.id AND m.role='admin' AND m.expires_at IS NULL AND a.admin)""").fetchone():
        raise HTTPException(409, "Keep at least one permanent workspace administrator")


def reconcile(c, actor):
    """Stop personal jobs on loss of execute rights. Schedules use their own identity."""
    for account in c.execute("""UPDATE service_accounts s SET digest=NULL WHERE digest IS NOT NULL AND
       (expires_at<=now() OR NOT EXISTS(SELECT FROM workspace_access a WHERE a.workspace_id=s.workspace_id
        AND a.user_id=s.owner_id AND a.admin)) RETURNING id"""):
        audit(c, actor, "service.revoked", account["id"])
    for status, result in (
        ("queued", "cancelled"),
        ("awaiting_approval", "cancelled"),
        ("running", "uncertain"),
    ):
        interrupt(
            c,
            """status=%s AND ((source='service' AND NOT EXISTS(
              SELECT FROM service_accounts s WHERE s.workspace_id=runs.workspace_id AND
              'service:'||s.id=runs.actor AND s.digest IS NOT NULL AND s.expires_at>now()))
            OR (source='manual' AND NOT EXISTS(
            SELECT FROM workspace_access a JOIN users u ON a.user_id=u.id
            WHERE a.workspace_id=runs.workspace_id AND u.username=runs.actor AND 'run'=ANY(a.permissions))))""",
            (status,),
            "Access revoked. Check for partial effects.",
            actor,
            result,
        )


def directory(c, u):
    return c.execute(
        """SELECT w.id,w.name,a.permissions FROM workspaces w
        JOIN workspace_access a ON a.workspace_id=w.id WHERE a.user_id=%s ORDER BY w.name""",
        (u["id"],),
    ).fetchall()


@router.get("/workspaces")
def list_workspaces(u=Depends(identity)):
    with pool.connection() as c:
        return directory(c, u)


@router.post("/workspaces", status_code=201)
def create(data: Named, u=Depends(organization)):
    with pool.connection() as c:
        row = one(
            c, "INSERT INTO workspaces(name) VALUES(%s) RETURNING id,name", data.name
        )
        c.execute(
            "INSERT INTO workspace_memberships(workspace_id,user_id,role) VALUES(%s,%s,'admin')",
            (row["id"], u["id"]),
        )
        set_workspace(c, row["id"])
        audit(c, u["username"], "workspace.created", row["id"], administrator=u["id"])
        return row


def overview(c, w):
    return dict(
        workspace=one(
            c,
            """SELECT id,name,revision,cost_center,monthly_budget,
            (SELECT coalesce(sum((details#>>'{estimated_cost_usd,input}')::numeric+
            (details#>>'{estimated_cost_usd,output}')::numeric),0) FROM audit
            WHERE workspace_id=%s AND created_at>=date_trunc('month',now())) AS estimated
            FROM workspaces WHERE id=%s""",
            w,
            w,
        ),
        members=c.execute(
            """SELECT DISTINCT u.id,u.username,g.role,g.source,g.expires_at,
          s.reason AS suspended, a.permissions,m.reviewed_at,
          (SELECT count(*) FROM runs WHERE source='manual' AND actor=u.username AND status='queued') AS queued,
          (SELECT count(*) FROM runs WHERE source='manual' AND actor=u.username AND status='running') AS running
          FROM users u LEFT JOIN workspace_grants g ON u.id=g.user_id AND g.workspace_id=%s
          LEFT JOIN workspace_suspensions s ON s.user_id=u.id AND s.workspace_id=%s
          LEFT JOIN workspace_access a ON a.user_id=u.id AND a.workspace_id=%s
          LEFT JOIN workspace_memberships m ON m.user_id=u.id AND m.workspace_id=%s
          WHERE g.user_id IS NOT NULL OR s.user_id IS NOT NULL ORDER BY u.username""",
            (w,) * 4,
        ).fetchall(),
        roles=c.execute(
            "SELECT name,permissions FROM workspace_roles WHERE workspace_id=%s ORDER BY name",
            (w,),
        ).fetchall(),
        groups=c.execute(
            """SELECT label,external_id,role,(SELECT count(*) FROM identity_group_memberships i
          WHERE i.external_id=b.external_id AND i.issuer=b.issuer AND i.tenant=b.tenant AND i.expires_at>now()) AS members
          FROM group_role_bindings b WHERE workspace_id=%s ORDER BY label""",
            (w,),
        ).fetchall(),
        accounts=c.execute("""SELECT s.id,s.name,s.workflow_id,s.expires_at,s.last_used,s.digest IS NOT NULL AS enabled,
          u.username AS owner FROM service_accounts s JOIN users u ON s.owner_id=u.id ORDER BY s.name""").fetchall(),
        computer_pools=c.execute(
            """SELECT id,name,ARRAY(SELECT agent_id FROM computer_pool_members WHERE pool_id=p.id ORDER BY agent_id) AS agent_ids FROM computer_pools p ORDER BY name"""
        ).fetchall(),
    )


@scoped.get(ROOT + "/members")
def members(u=Depends(admin)):
    with pool.connection() as c:
        return overview(c, u["workspace_id"])


def revision(c, w, expected):
    one(
        c,
        "UPDATE workspaces SET revision=revision+1 WHERE id=%s AND revision=%s RETURNING id",
        w,
        expected,
        code=409,
        detail="Access changed. Refresh and retry.",
    )


def valid_role(c, w, role):
    one(
        c,
        "SELECT name FROM workspace_roles WHERE workspace_id=%s AND name=%s",
        w,
        role,
        code=422,
        detail="Unknown workspace role",
    )


def changed(c, u, action, target, **details):
    protect_admins(c)
    reconcile(c, u["username"])
    audit(c, u["username"], action, target, **details)
    return {"ok": True}


@scoped.put(ROOT + "/members/{username}")
def assign(username: str, data: Grant, u=Depends(admin)):
    w = u["workspace_id"]
    with pool.connection() as c:
        revision(c, w, data.revision)
        valid_role(c, w, data.role)
        uid = one(c, "SELECT id FROM users WHERE username=%s AND enabled", username)[
            "id"
        ]
        c.execute(
            """INSERT INTO workspace_memberships(workspace_id,user_id,role,expires_at)
          VALUES(%s,%s,%s,now()+%s*interval '1 day') ON CONFLICT(workspace_id,user_id)
          DO UPDATE SET role=excluded.role,expires_at=excluded.expires_at,reviewed_at=now()""",
            (w, uid, data.role, data.days),
        )
        return changed(c, u, "membership.granted", uid, role=data.role, days=data.days)


@scoped.delete(ROOT + "/members/{uid}")
def remove(uid: int, version: int, u=Depends(admin)):
    with pool.connection() as c:
        revision(c, u["workspace_id"], version)
        one(
            c,
            "DELETE FROM workspace_memberships WHERE workspace_id=%s AND user_id=%s RETURNING user_id",
            u["workspace_id"],
            uid,
        )
        return changed(c, u, "membership.removed", uid)


@scoped.post(ROOT + "/members/{uid}/suspend")
def suspend(uid: int, data: Block, u=Depends(admin)):
    w = u["workspace_id"]
    with pool.connection() as c:
        revision(c, w, data.revision)
        one(
            c,
            "SELECT user_id FROM workspace_grants WHERE workspace_id=%s AND user_id=%s",
            w,
            uid,
        )
        c.execute(
            "INSERT INTO workspace_suspensions VALUES(%s,%s,%s,%s)",
            (w, uid, data.reason, u["id"]),
        )
        return changed(c, u, "membership.suspended", uid, reason=data.reason)


@scoped.delete(ROOT + "/members/{uid}/suspension")
def restore(uid: int, version: int, u=Depends(admin)):
    with pool.connection() as c:
        revision(c, u["workspace_id"], version)
        one(
            c,
            "DELETE FROM workspace_suspensions WHERE workspace_id=%s AND user_id=%s RETURNING user_id",
            u["workspace_id"],
            uid,
        )
        return changed(c, u, "membership.restored", uid)


@scoped.put(ROOT + "/group-bindings/{gid}")
def bind(gid: UUID, data: Group, u=Depends(admin)):
    cfg = sso.settings()
    if not cfg or not cfg.tenant:
        raise HTTPException(409, "Configure Microsoft Entra ID first")
    w = u["workspace_id"]
    with pool.connection() as c:
        revision(c, w, data.revision)
        valid_role(c, w, data.role)
        c.execute(
            """INSERT INTO group_role_bindings VALUES(%s,%s,%s,%s,%s,%s)
          ON CONFLICT(workspace_id,issuer,tenant,external_id) DO UPDATE SET role=excluded.role,label=excluded.label""",
            (w, cfg.issuer, cfg.tenant, gid, data.name, data.role),
        )
        return changed(c, u, "group.bound", gid, role=data.role)


@scoped.delete(ROOT + "/group-bindings/{gid}")
def unbind(gid: UUID, version: int, u=Depends(admin)):
    with pool.connection() as c:
        revision(c, u["workspace_id"], version)
        one(
            c,
            "DELETE FROM group_role_bindings WHERE workspace_id=%s AND external_id=%s RETURNING role",
            u["workspace_id"],
            gid,
        )
        return changed(c, u, "group.removed", gid)


@scoped.post(ROOT + "/roles")
def role(data: Role, u=Depends(admin)):
    if data.permissions & {"review", "run"}:
        data.permissions.add("content")
    with pool.connection() as c:
        c.execute(
            "INSERT INTO workspace_roles VALUES(%s,%s,%s)",
            (u["workspace_id"], data.name, sorted(data.permissions)),
        )
        audit(
            c,
            u["username"],
            "role.created",
            data.name,
            permissions=sorted(data.permissions),
        )
        return {"ok": True}


@scoped.put(ROOT + "/budget")
def budget(data: Budget, u=Depends(admin)):
    with pool.connection() as c:
        c.execute(
            "UPDATE workspaces SET cost_center=%s,monthly_budget=%s WHERE id=%s",
            (data.cost_center, data.monthly_budget, u["workspace_id"]),
        )
        audit(
            c, u["username"], "budget.updated", u["workspace_id"], **data.model_dump()
        )
        return {"ok": True}


@scoped.post(ROOT + "/pools")
def create_pool(data: Computers, u=Depends(admin)):
    with pool.connection() as c:
        ids = sorted(data.agent_ids)
        agents = c.execute(
            "SELECT id FROM agents WHERE id=ANY(%s) AND NOT deleted AND enabled ORDER BY id FOR SHARE",
            (ids,),
        ).fetchall()
        if len(agents) != len(ids):
            raise HTTPException(422, "Choose active computers from this workspace")
        pid = one(
            c, "INSERT INTO computer_pools(name) VALUES(%s) RETURNING id", data.name
        )["id"]
        c.execute(
            "INSERT INTO computer_pool_members(pool_id,agent_id) SELECT %s,unnest(%s::int[])",
            (pid, ids),
        )
        audit(c, u["username"], "pool.created", pid, agent_ids=ids)
        return {"id": pid}


@scoped.post(ROOT + "/skills/{sid}/copy/{target}")
def copy_skill(sid: int, target: int, data: Named, u=Depends(admin)):
    with pool.connection() as c:
        row = one(
            c,
            "SELECT kind,instructions,description FROM skills WHERE id=%s AND plan IS NULL AND kind='computer' FOR SHARE",
            sid,
        )
        one(
            c,
            "SELECT 1 FROM workspace_access WHERE workspace_id=%s AND user_id=%s AND admin",
            target,
            u["id"],
        )
        audit(c, u["username"], "skill.copied", sid, destination=target)
        set_workspace(c, target)
        new = one(
            c,
            "INSERT INTO skills(name,kind,instructions,description) VALUES(%s,%s,%s,%s) RETURNING *",
            data.name,
            row["kind"],
            row["instructions"],
            row["description"],
        )
        audit(c, u["username"], "skill.imported", new["id"], origin=u["workspace_id"])
        skill_files.write_skill(new)
        return {"id": new["id"]}


@scoped.post(ROOT + "/service-accounts")
def account(data: Account, u=Depends(admin)):
    with pool.connection() as c:
        one(
            c,
            "SELECT id FROM workflows WHERE id=%s AND deleted_at IS NULL FOR SHARE",
            data.workflow_id,
        )
        secret = token()
        row = one(
            c,
            """INSERT INTO service_accounts(name,workflow_id,owner_id,digest,expires_at)
          VALUES(%s,%s,%s,%s,now()+interval '90 days') RETURNING id""",
            data.name,
            data.workflow_id,
            u["id"],
            digest(secret),
        )
        audit(
            c, u["username"], "service.created", row["id"], workflow_id=data.workflow_id
        )
        return dict(row, token=secret)


@scoped.post(ROOT + "/service-accounts/{sid}/rotate")
def rotate(sid: int, u=Depends(admin)):
    with pool.connection() as c:
        secret = token()
        account = one(
            c, "SELECT owner_id FROM service_accounts WHERE id=%s FOR UPDATE", sid
        )
        if account["owner_id"] != u["id"]:
            # Do not let a queued request acquire a different four-eyes identity.
            # Rotation holds the exclusive access lock shared by invoke and claim.
            gated = """source='service' AND actor=%s AND EXISTS (
                SELECT FROM workflows WHERE id=runs.workflow_id AND approval IS NOT NULL)"""
            reason = "Service owner changed. Check for partial effects."
            args = (f"service:{sid}",)
            interrupt(c, gated + " AND status='running'", args, reason, u["username"])
            interrupt(
                c,
                gated + " AND status IN ('queued','awaiting_approval')",
                args,
                reason,
                u["username"],
                "cancelled",
            )
        one(
            c,
            "UPDATE service_accounts SET owner_id=%s,digest=%s,expires_at=now()+interval '90 days' WHERE id=%s RETURNING id",
            u["id"],
            digest(secret),
            sid,
        )
        audit(c, u["username"], "service.rotated", sid, owner_id=u["id"])
        return {"token": secret}


@scoped.delete(ROOT + "/service-accounts/{sid}")
def revoke(sid: int, u=Depends(admin)):
    with pool.connection() as c:
        one(c, "UPDATE service_accounts SET digest=NULL WHERE id=%s RETURNING id", sid)
        reconcile(c, u["username"])
        audit(c, u["username"], "service.revoked", sid)
        return {"ok": True}


@scoped.post(ROOT + "/workflows/{wid}/invoke", status_code=202)
def invoke(workspace_id: int, wid: int, data: Run, request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Service token required")
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock_shared(481233)")
        set_workspace(c, workspace_id)
        account = one(
            c,
            """UPDATE service_accounts s SET last_used=now()
           WHERE digest=%s AND workflow_id=%s AND expires_at>now()
           AND EXISTS(SELECT FROM workspace_access a WHERE a.user_id=s.owner_id AND a.workspace_id=s.workspace_id AND a.admin)
           RETURNING id""",
            digest(auth[7:]),
            wid,
            code=401,
            detail="Invalid service token",
        )
        run = enqueue(c, wid, data, f"service:{account['id']}", source="service")
        return {"id": run["id"], "status": run["status"]}


@scoped.delete(ROOT + "/pools/{pid}")
def delete_pool(pid: int, u=Depends(admin)):
    with pool.connection() as c:
        one(c, "DELETE FROM computer_pools WHERE id=%s RETURNING id", pid)
        audit(c, u["username"], "pool.deleted", pid)
        return {"ok": True}


router.include_router(scoped)
