import asyncio
import os
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import USER, digest, hasher, one, pool, token
from server.core.factors import consume
from server.core.scope import Scope, current

router = APIRouter()
Name = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")]
Password = Annotated[str, Field(min_length=12, max_length=128)]
Role = Literal["admin", "operator", "viewer"]
DUMMY = hasher.hash(token())
SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE = "__Host-rd" if SECURE else "rd_session"


class Login(BaseModel):
    username: Name
    code: str = Field(default="", max_length=80)
    password: str = Field(max_length=128)


class NewUser(BaseModel):
    # Legacy clients explicitly chose the initial role in Default.
    default_access: bool = True
    username: Name
    password: Password
    role: Role


class EditUser(BaseModel):
    role: Role
    enabled: bool


class Change(BaseModel):
    current: str = Field(max_length=128)
    password: Password


def check(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False


def authenticate():
    with pool.connection():
        return current.get().user


@asynccontextmanager
async def principal(request: Request, workspace=None):
    route = request.scope["route"].path
    scope = Scope(
        digest(request.cookies.get(COOKIE, "")),
        workspace,
        exclusive=request.method != "GET"
        and any(
            part in route
            for part in (
                "/users",
                "/members",
                "/group-bindings",
                "/roles",
                "/service-accounts",
                "/organization",
                "/sso/settings",
                "/identity/",
                "/skills",
                "/versions/",
            )
        ),
    )
    marker = current.set(scope)
    try:
        try:
            user = await asyncio.to_thread(authenticate)
        except HTTPException:
            if scope.actor:
                request.state.actor = scope.actor
            raise
        request.state.actor = user["username"]
        request.state.workspace = workspace
        yield user
    finally:
        current.reset(marker)


async def identity(request: Request):
    async with principal(request) as user:
        yield user


async def workspace_path(workspace_id: int):
    if workspace_id < 1:
        raise HTTPException(404, "Workspace not found")


async def member(request: Request):
    raw = request.path_params.get("workspace_id", "1")
    if not str(raw).isdecimal() or len(str(raw)) > 9:
        raise HTTPException(404, "Workspace not found")
    async with principal(request, int(raw)) as user:
        yield user


def organization(u=Depends(identity)):
    if not u["org_admin"]:
        raise HTTPException(403, "Organization administrator required")
    return u


def require(permission):
    def check_permission(u=Depends(member)):
        if permission not in u["permissions"]:
            raise HTTPException(403, "Workspace permission required")
        return u

    return check_permission


operator = require("run")
admin = require("admin")
reviewer = require("review")
auditor = require("audit")


def issue_session(c, response: Response, user_id: int, *, mfa_skipped=False):
    sid = token()
    c.execute(
        """INSERT INTO sessions(digest,user_id,expires,mfa_skipped)
           VALUES(%s,%s,now()+%s*interval '1 minute',%s)""",
        (digest(sid), user_id, controls.session_minutes, mfa_skipped),
    )
    response.set_cookie(
        COOKIE,
        sid,
        secure=SECURE,
        httponly=True,
        samesite="strict",
        max_age=controls.session_minutes * 60,
    )


@router.post("/login")
def login(data: Login, response: Response):
    if controls.sso_only:
        raise HTTPException(403, "Single sign-on required")
    name = data.username.lower()
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock_shared(481233)")
        attempts = one(
            c,
            """INSERT INTO login_limits VALUES(%s,1,now()) ON CONFLICT(username)
         DO UPDATE SET attempts=login_limits.attempts+1 RETURNING attempts""",
            name,
        )["attempts"]
        if attempts > 10:
            raise HTTPException(429, "Try again in five minutes")
        u = c.execute(
            f"""SELECT {USER},password_hash,totp,last_counter,recovery_codes,
                (SELECT enabled FROM mfa_settings) AS mfa_enabled
                FROM users WHERE username=%s AND NOT sso FOR UPDATE""",
            (name,),
        ).fetchone()
        valid = (
            check(u["password_hash"] if u else DUMMY, data.password)
            and u
            and u["enabled"]
        )
        # Only an explicit pause can relax verification. The shared access
        # lock keeps the policy stable until this session has committed.
        skipped = bool(valid and u["totp"] and u["mfa_enabled"] is False)
        if valid and u["totp"] and not skipped and not data.code:
            # Roll back the provisional attempt without clearing prior failures.
            raise HTTPException(
                401, "Verification required", headers={"X-Relaydesk-MFA": "required"}
            )
        if valid and (skipped or consume(c, u, data.code.strip())):
            c.execute("DELETE FROM login_limits WHERE username=%s", (name,))
            issue_session(c, response, u["id"], mfa_skipped=skipped)
            audit(c, name, "login", "session", mfa_skipped=skipped)
            if u["role"] == "admin" and name in controls.emergency_admins:
                audit(c, name, "emergency.login", "session")
            return {k: u[k] for k in ("id", "username", "role", "enabled", "sso")}
        if name in controls.emergency_admins:
            audit(c, "anonymous", "emergency.failed", name)
        audit(c, "anonymous", "login.failed", name)
    raise HTTPException(401, "Invalid credentials")


@router.get("/me")
def me(u=Depends(identity)):
    return u


@router.post("/logout")
def logout(request: Request, response: Response, u=Depends(identity)):
    with pool.connection() as c:
        c.execute(
            "DELETE FROM sessions WHERE digest=%s", (digest(request.cookies[COOKIE]),)
        )
        audit(c, u["username"], "logout", "session")
    response.delete_cookie(COOKIE, secure=SECURE)
    return {}


@router.post("/password")
def change(data: Change, request: Request, u=Depends(identity)):
    if u["sso"]:
        raise HTTPException(403, "SSO passwords are managed by the identity provider")
    with pool.connection() as c:
        row = one(c, "SELECT password_hash FROM users WHERE id=%s FOR UPDATE", u["id"])
        if not check(row["password_hash"], data.current):
            raise HTTPException(403, "Incorrect password")
        c.execute(
            "UPDATE users SET password_hash=%s,reset_digest=NULL,reset_until=NULL WHERE id=%s",
            (hasher.hash(data.password), u["id"]),
        )
        c.execute(
            "DELETE FROM sessions WHERE user_id=%s AND digest<>%s",
            (u["id"], digest(request.cookies[COOKIE])),
        )
        if u["username"] in controls.emergency_admins:
            audit(c, u["username"], "emergency.changed", u["id"])
        audit(c, u["username"], "password.changed", u["id"])
    return {}


@router.post("/users")
def create(data: NewUser, u=Depends(organization)):
    with pool.connection() as c:
        row = one(
            c,
            f"INSERT INTO users(username,password_hash,role) VALUES(%s,%s,%s) RETURNING {USER}",
            data.username.lower(),
            hasher.hash(data.password),
            data.role,
        )
        if data.default_access:
            c.execute(
                "INSERT INTO workspace_memberships(workspace_id,user_id,role) VALUES(1,%s,%s)",
                (row["id"], data.role),
            )
            c.execute("UPDATE workspaces SET revision=revision+1 WHERE id=1")
        audit(c, u["username"], "user.created." + data.role, row["username"])
        return row


@router.patch("/users/{uid}")
def edit(uid: int, data: EditUser, u=Depends(organization)):
    if uid == u["id"]:
        raise HTTPException(409, "Cannot change your own role or access")
    with pool.connection() as c:
        before = one(
            c,
            "SELECT role,enabled,directory_blocked FROM users WHERE id=%s FOR UPDATE",
            uid,
        )
        if before.pop("directory_blocked") and data.enabled:
            raise HTTPException(409, "Activate this identity in the directory first.")
        row = one(
            c,
            f"UPDATE users SET role=%s,enabled=%s,reset_digest=NULL,reset_until=NULL WHERE id=%s RETURNING {USER}",
            data.role,
            data.enabled,
            uid,
        )
        c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
        if data.role != before["role"]:
            c.execute("UPDATE workspaces SET revision=revision+1 WHERE id=1")
            c.execute(
                "UPDATE workspace_memberships SET role=%s WHERE workspace_id=1 AND user_id=%s",
                (data.role, uid),
            )
        from server.workspaces.service import protect_admins, reconcile

        if row["username"] in controls.emergency_admins:
            audit(c, u["username"], "emergency.changed", row["username"])
        protect_admins(c)
        reconcile(c, u["username"])
        audit(
            c,
            u["username"],
            f"user.{data.role}." + ("enabled" if data.enabled else "disabled"),
            row["username"],
            before=before,
            after=data.model_dump(),
            user_id=uid,
        )
        return row
