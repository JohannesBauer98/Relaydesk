"""Organization identity and self-service account operations."""

import os
import secrets
from typing import Literal

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, StrictBool

from server.auth import Password, check, identity, organization
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest, hasher, one, pool, token
from server.core.factors import consume, counter
from server.core.scope import current
from server.core.storage import cipher
from server.integrations import sso
from server.workspaces.service import protect_admins, reconcile

router = APIRouter(prefix="/identity")


@router.get("/sessions")
def sessions(all_users: bool = False, u=Depends(identity)):
    if all_users and not u["org_admin"]:
        raise HTTPException(403, "Organization administrator required")
    with pool.connection() as c:
        rows = c.execute(
            """SELECT s.session_id AS id,u.username,s.started_at,s.last_active,s.expires,
            s.digest=%s AS current FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE (s.user_id=%s OR %s) AND u.enabled AND s.expires>now()
            AND (%s=0 OR s.last_active>now()-%s*interval '1 minute')
            AND (NOT %s OR u.sso) ORDER BY s.last_active DESC""",
            (
                current.get().session,
                u["id"],
                all_users,
                controls.idle_minutes,
                controls.idle_minutes,
                controls.sso_only,
            ),
        ).fetchall()
        if all_users:
            audit(c, u["username"], "access.sessions", "organization")
        return {"sessions": rows, "idle_minutes": controls.idle_minutes}


@router.delete("/sessions/{sid}")
def revoke(sid: int, u=Depends(identity)):
    with pool.connection() as c:
        row = one(
            c,
            """DELETE FROM sessions WHERE session_id=%s AND (user_id=%s OR %s)
            RETURNING user_id""",
            sid,
            u["id"],
            u["org_admin"],
        )
        audit(c, u["username"], "session.revoked", sid, user_id=row["user_id"])
    return {}


@router.post("/activity")
def activity(u=Depends(identity)):
    with pool.connection() as c:
        c.execute(
            "UPDATE sessions SET last_active=now() WHERE digest=%s",
            (current.get().session,),
        )
    return {}


class FactorCredentials(BaseModel, extra="forbid"):
    password: SecretStr = Field(default=SecretStr(""), max_length=128)
    code: SecretStr = Field(default=SecretStr(""), max_length=80)


class Factor(FactorCredentials):
    action: Literal["begin", "confirm", "disable"]


class FactorSettings(FactorCredentials):
    enabled: StrictBool
    revision: int = Field(strict=True, ge=0, le=2**63 - 1)


def factor_user(c, uid):
    attempts = one(
        c,
        """INSERT INTO login_limits VALUES(%s,1,now()) ON CONFLICT(username)
           DO UPDATE SET attempts=login_limits.attempts+1 RETURNING attempts""",
        f"factor:{uid}",
    )["attempts"]
    if attempts > 10:
        raise HTTPException(429, "Try again in five minutes.")
    return one(
        c,
        """SELECT id,totp,last_counter,recovery_codes,password_hash,
                  (SELECT enabled FROM mfa_settings) AS available
           FROM users WHERE id=%s FOR UPDATE""",
        uid,
    )


def apply_factor_settings(c, data, actor):
    updated = one(
        c,
        """UPDATE mfa_settings SET enabled=%s,revision=revision+1
           WHERE revision=%s AND enabled<>%s RETURNING enabled,revision""",
        data.enabled, data.revision, data.enabled,
        code=409, detail="Settings changed. Refresh and try again.",
    )
    revoked = cancelled = 0
    sign_in_required = False
    if data.enabled:
        result = one(
            c,
            """WITH revoked AS (
                   DELETE FROM sessions WHERE mfa_skipped RETURNING digest
               ) SELECT count(*) AS total,coalesce(bool_or(digest=%s),false) AS own
                 FROM revoked""",
            current.get().session,
        )
        revoked, sign_in_required = result["total"], result["own"]
    else:
        cancelled = c.execute(
            """UPDATE sessions SET enrollment=NULL,enroll_until=NULL
               WHERE enrollment IS NOT NULL"""
        ).rowcount
    audit(
        c, actor, "mfa.settings_updated", "organization",
        sessions_revoked=revoked, setups_cancelled=cancelled, **updated,
    )
    return {**updated, "sign_in_required": sign_in_required}


@router.put("/mfa/settings")
def update_factor_settings(data: FactorSettings, u=Depends(organization)):
    # Identity writes hold the exclusive access lock, including enrollment
    # and concurrent changes made by another organization administrator.
    with pool.connection() as c:
        if u["sso"]:
            return apply_factor_settings(c, data, u["username"])
        row = factor_user(c, u["id"])
        if check(row["password_hash"], data.password.get_secret_value()) and (
            data.enabled or consume(c, row, data.code.get_secret_value().strip())
        ):
            updated = apply_factor_settings(c, data, u["username"])
            c.execute("DELETE FROM login_limits WHERE username=%s", (f"factor:{u['id']}",))
            return updated
        # Commit the failed verification attempt before returning a denial.
        audit(c, u["username"], "mfa.settings_failed", "organization", outcome="failed")
    raise HTTPException(403, "Check your credentials or use a fresh code.")


@router.get("/mfa")
def status(u=Depends(identity)):
    with pool.connection() as c:
        result = one(
            c,
            """SELECT totp IS NOT NULL AS enabled,cardinality(recovery_codes) AS remaining,
                      m.enabled AS available
               FROM users u CROSS JOIN mfa_settings m WHERE u.id=%s""",
            u["id"],
        )
        audit(c, u["username"], "access.mfa", u["id"])
        return result


@router.post("/mfa")
def factor(data: Factor, u=Depends(identity)):
    if u["sso"]:
        raise HTTPException(403, "Use your identity provider for MFA.")
    uid = u["id"]
    key = f"factor:{uid}"
    sid = current.get().session
    code = data.code.get_secret_value().strip()
    with pool.connection() as c:
        row = factor_user(c, uid)
        if not row["available"]:
            raise HTTPException(403, "Your organization has paused two-factor authentication.")
        if data.action == "confirm":
            pending = one(
                c,
                """SELECT enrollment FROM sessions WHERE digest=%s
                        AND enroll_until>now() FOR UPDATE""",
                sid,
                code=409,
                detail="Restart setup.",
            )
            value = counter(pending["enrollment"], code)
            if value is not None and not row["totp"]:
                codes = [secrets.token_hex(10) for _ in range(8)]
                c.execute(
                    """UPDATE users SET totp=%s,last_counter=%s,recovery_codes=%s
                        WHERE id=%s""",
                    (pending["enrollment"], value, [digest(v) for v in codes], uid),
                )
                c.execute(
                    "DELETE FROM sessions WHERE user_id=%s AND digest<>%s", (uid, sid)
                )
                c.execute(
                    "UPDATE sessions SET enrollment=NULL,enroll_until=NULL WHERE digest=%s",
                    (sid,),
                )
                c.execute("DELETE FROM login_limits WHERE username=%s", (key,))
                audit(c, u["username"], "mfa.enabled", uid)
                return {"codes": codes}
        elif check(row["password_hash"], data.password.get_secret_value()):
            if data.action == "begin" and not row["totp"]:
                seed = pyotp.random_base32()
                c.execute(
                    """UPDATE sessions SET enrollment=%s,enroll_until=now()+interval '10 minutes'
                           WHERE digest=%s""",
                    (cipher().encrypt(seed.encode()), sid),
                )
                audit(c, u["username"], "mfa.started", uid)
                return {"seed": seed}
            if data.action == "disable" and row["totp"] and consume(c, row, code):
                c.execute(
                    "UPDATE users SET totp=NULL,last_counter=NULL,recovery_codes='{}' WHERE id=%s",
                    (uid,),
                )
                c.execute(
                    "DELETE FROM sessions WHERE user_id=%s AND digest<>%s", (uid, sid)
                )
                c.execute("DELETE FROM login_limits WHERE username=%s", (key,))
                if u["username"] in controls.emergency_admins:
                    audit(c, u["username"], "emergency.changed", uid)
                audit(c, u["username"], "mfa.disabled", uid)
                return {}
        audit(c, u["username"], "mfa.failed", uid)
    raise HTTPException(403, "Check your credentials or use a fresh code.")


@router.post("/reset/{uid}")
def issue_reset(uid: int, u=Depends(organization)):
    if uid == u["id"] or controls.sso_only:
        raise HTTPException(403, "Use the account password form or your provider.")
    value = token()
    with pool.connection() as c:
        one(
            c,
            """UPDATE users SET password_hash=%s,reset_digest=%s,reset_until=now()+interval '15 minutes'
               WHERE id=%s AND enabled AND NOT sso RETURNING id""",
            hasher.hash(token()),
            digest(value),
            uid,
            code=409,
            detail="Select an enabled local account.",
        )
        c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
        if (
            one(c, "SELECT username FROM users WHERE id=%s", uid)["username"]
            in controls.emergency_admins
        ):
            audit(c, u["username"], "emergency.changed", uid)
        audit(c, u["username"], "password.reset_issued", uid)
    return {"token": value}


class Reset(BaseModel, extra="forbid"):
    token: SecretStr = Field(min_length=32, max_length=128)
    password: Password


@router.post("/reset")
def redeem(data: Reset):
    if controls.sso_only:
        raise HTTPException(403, "Single sign-on required")
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock(481233)")
        user = one(
            c,
            """SELECT id,username FROM users WHERE enabled AND NOT sso
             AND reset_digest=%s AND reset_until>now() FOR UPDATE""",
            digest(data.token.get_secret_value()),
            code=400,
            detail="Invalid or expired reset code.",
        )
        c.execute(
            "UPDATE users SET password_hash=%s,reset_digest=NULL,reset_until=NULL WHERE id=%s",
            (hasher.hash(data.password), user["id"]),
        )
        c.execute("DELETE FROM sessions WHERE user_id=%s", (user["id"],))
        audit(c, user["username"], "password.reset_completed", user["id"])
    return {}


class DirectoryEvent(BaseModel, extra="forbid"):
    issuer: str = Field(min_length=1, max_length=512)
    subject: str = Field(min_length=1, max_length=255)
    version: int = Field(strict=True, ge=1, le=2**63 - 1)
    active: StrictBool


@router.put("/directory")
def sync_directory(data: DirectoryEvent, request: Request):
    key = os.getenv("RELAYDESK_DIRECTORY_TOKEN", "")
    if len(key) < 32 or not secrets.compare_digest(
        request.headers.get("authorization", "").encode(), ("Bearer " + key).encode()
    ):
        raise HTTPException(401, "Directory authorization required")
    request.state.actor = "directory"
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock(481233)")
        cfg = sso.settings(c)
        if not cfg or cfg.issuer != data.issuer:
            raise HTTPException(403, "Directory issuer mismatch")
        pair = data.issuer, data.subject
        username = "sso:directory:" + digest("\n".join(pair))[:24]
        created = c.execute(
            """INSERT INTO users(username,password_hash,role,sso,sso_issuer,sso_subject,enabled)
                      VALUES(%s,'!','viewer',true,%s,%s,%s)
                      ON CONFLICT(sso_issuer,sso_subject) DO NOTHING RETURNING id""",
            (username, *pair, data.active),
        ).fetchone()
        user = one(
            c,
            """SELECT id,directory_version,directory_blocked FROM users
                     WHERE sso AND sso_issuer=%s AND sso_subject=%s FOR UPDATE""",
            *pair,
        )
        previous = user["directory_version"] or 0
        if data.version < previous or (
            data.version == previous and user["directory_blocked"] == data.active
        ):
            raise HTTPException(409, "Outdated or conflicting directory event")
        if data.version == previous:
            return {"result": "duplicate"}
        uid = user["id"]
        c.execute(
            """UPDATE users SET directory_version=%s,directory_blocked=%s,
                     enabled=enabled AND %s WHERE id=%s""",
            (data.version, not data.active, data.active, uid),
        )
        action = "provisioned" if created else "synced"
        if not data.active:
            c.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))
            c.execute("DELETE FROM identity_group_memberships WHERE user_id=%s", (uid,))
            protect_admins(c)
            reconcile(c, "directory")
            action = "offboarded"
        audit(c, "directory", "directory." + action, uid, version=data.version)
        return {"result": action}


@router.get("/reviews")
def reviews(u=Depends(organization)):
    with pool.connection() as c:
        grants = c.execute(
            """SELECT g.grant_key,g.kind,g.scope,g.principal,g.role,g.permissions,g.group_id,
               r.reviewed,reviewer.username AS reviewer,
               (r.reviewed IS NULL OR r.reviewed<=now()-%s*interval '1 day') AS due,
               g.subject IS DISTINCT FROM %s AND NOT EXISTS (
                 SELECT FROM identity_group_memberships i WHERE i.user_id=%s AND i.issuer=g.issuer
                 AND i.tenant=g.tenant AND i.external_id=g.group_id AND i.expires_at>now()
               ) AS independent
               FROM identity_grants g LEFT JOIN grant_reviews r USING(grant_key)
               LEFT JOIN users reviewer ON reviewer.id=r.reviewer
               ORDER BY due DESC,g.scope,g.principal""",
            (controls.review_days, u["id"], u["id"]),
        ).fetchall()
        audit(c, u["username"], "access.reviews", "organization")
        return {"days": controls.review_days, "grants": grants}


@router.post("/reviews/{key}")
def attest(key: str, u=Depends(organization)):
    with pool.connection() as c:
        grant = one(
            c,
            "SELECT * FROM identity_grants WHERE grant_key=%s",
            key,
            code=409,
            detail="Grant changed. Reopen reviews.",
        )
        if (
            grant["subject"] == u["id"]
            or c.execute(
                """SELECT FROM identity_group_memberships WHERE user_id=%s AND issuer=%s
               AND tenant=%s AND external_id=%s AND expires_at>now()""",
                (u["id"], grant["issuer"], grant["tenant"], grant["group_id"]),
            ).fetchone()
        ):
            raise HTTPException(
                403, "A different administrator must review your access."
            )
        c.execute(
            """INSERT INTO grant_reviews VALUES(%s,%s,now()) ON CONFLICT(grant_key)
                    DO UPDATE SET reviewer=excluded.reviewer,reviewed=excluded.reviewed""",
            (key, u["id"]),
        )
        audit(
            c,
            u["username"],
            "access.certified",
            key,
            principal=grant["principal"],
            scope=grant["scope"],
            role=grant["role"],
            permissions=grant["permissions"],
        )
    return {}
