import os
from typing import Annotated, Literal

from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from server.core.audit import audit
from server.core.database import USER, digest, hasher, one, pool, token

router = APIRouter()
Name = Annotated[str, Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")]
Password = Annotated[str, Field(min_length=12, max_length=128)]
Role = Literal["admin", "operator", "viewer"]
DUMMY = hasher.hash(token())
SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE = "__Host-rd" if SECURE else "rd_session"


class Login(BaseModel):
    username: Name
    password: str = Field(max_length=128)


class NewUser(BaseModel):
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


def member(request: Request):
    with pool.connection() as c:
        user = one(
            c,
            f"""SELECT {USER} FROM users WHERE enabled AND id=(
          SELECT user_id FROM sessions WHERE digest=%s AND expires>now())""",
            digest(request.cookies.get(COOKIE, "")),
            code=401,
            detail="Sign in required",
        )
    request.state.actor = user["username"]
    return user


def operator(u=Depends(member)):
    if u["role"] == "viewer":
        raise HTTPException(403, "Operator access required")
    return u


def admin(u=Depends(member)):
    if u["role"] != "admin":
        raise HTTPException(403, "Administrator access required")
    return u


def issue_session(c, response: Response, user_id: int):
    sid = token()
    c.execute(
        "INSERT INTO sessions(digest,user_id,expires) VALUES(%s,%s,now()+interval '8 hours')",
        (digest(sid), user_id),
    )
    response.set_cookie(
        COOKIE,
        sid,
        secure=SECURE,
        httponly=True,
        samesite="strict",
        max_age=28800,
    )


@router.post("/login")
def login(data: Login, response: Response):
    name = data.username.lower()
    with pool.connection() as c:
        attempts = one(
            c,
            """INSERT INTO login_limits VALUES(%s,1,now()) ON CONFLICT(username)
         DO UPDATE SET attempts=login_limits.attempts+1 RETURNING attempts""",
            name,
        )["attempts"]
        if attempts > 10:
            raise HTTPException(429, "Try again in five minutes")
        u = c.execute(
            f"SELECT {USER},password_hash FROM users WHERE username=%s AND NOT sso FOR UPDATE",
            (name,),
        ).fetchone()
        if (
            check(u["password_hash"] if u else DUMMY, data.password)
            and u
            and u["enabled"]
        ):
            c.execute("DELETE FROM login_limits WHERE username=%s", (name,))
            issue_session(c, response, u["id"])
            audit(c, name, "login", "session")
            del u["password_hash"]
            return u
        audit(c, "anonymous", "login.failed", name)
    raise HTTPException(401, "Invalid credentials")


@router.get("/me")
def me(u=Depends(member)):
    return u


@router.post("/logout")
def logout(request: Request, response: Response, u=Depends(member)):
    with pool.connection() as c:
        c.execute(
            "DELETE FROM sessions WHERE digest=%s", (digest(request.cookies[COOKIE]),)
        )
        audit(c, u["username"], "logout", "session")
    response.delete_cookie(COOKIE, secure=SECURE)
    return {}


@router.post("/password")
def change(data: Change, request: Request, u=Depends(member)):
    if u["sso"]:
        raise HTTPException(403, "SSO passwords are managed by the identity provider")
    with pool.connection() as c:
        row = one(c, "SELECT password_hash FROM users WHERE id=%s FOR UPDATE", u["id"])
        if not check(row["password_hash"], data.current):
            raise HTTPException(403, "Incorrect password")
        c.execute(
            "UPDATE users SET password_hash=%s WHERE id=%s",
            (hasher.hash(data.password), u["id"]),
        )
        c.execute(
            "DELETE FROM sessions WHERE user_id=%s AND digest<>%s",
            (u["id"], digest(request.cookies[COOKIE])),
        )
        audit(c, u["username"], "password.changed", u["id"])
    return {}


@router.post("/users")
def create(data: NewUser, u=Depends(admin)):
    with pool.connection() as c:
        row = one(
            c,
            f"INSERT INTO users(username,password_hash,role) VALUES(%s,%s,%s) RETURNING {USER}",
            data.username.lower(),
            hasher.hash(data.password),
            data.role,
        )
        audit(c, u["username"], "user.created." + data.role, row["username"])
        return row


@router.patch("/users/{uid}")
def edit(uid: int, data: EditUser, u=Depends(admin)):
    if uid == u["id"]:
        raise HTTPException(409, "Cannot change your own role or access")
    with pool.connection() as c:
        before = one(c, "SELECT role,enabled FROM users WHERE id=%s FOR UPDATE", uid)
        row = one(
            c,
            f"UPDATE users SET role=%s,enabled=%s WHERE id=%s RETURNING {USER}",
            data.role,
            data.enabled,
            uid,
        )
        c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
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
