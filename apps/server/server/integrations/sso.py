"""One trusted OIDC issuer. Local roles survive sign-ins and IdP profile changes."""

import base64
import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
import jwt
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, SecretStr

from server.auth import SECURE, issue_session, organization
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest, one, pool, token
from server.core.storage import cipher

router = APIRouter(prefix="/sso")
FLOW_COOKIE = "__Host-rd_oidc" if SECURE else "rd_oidc"
CALLBACK = "/api/sso/callback"
# Provider errors, including untrusted token data, must not reach logs or the UI.
PROVIDER_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    httpx.HTTPError,
    jwt.PyJWTError,
)


@dataclass(frozen=True)
class Settings:
    issuer: str
    client_id: str
    secret: str = field(repr=False)
    redirect: str
    tenant: str | None
    claim: str
    required: str
    allow_all: bool


def _url(value, callback=False):
    parsed = urlsplit(value)
    local = callback and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        parsed.scheme not in ({"http", "https"} if local else {"https"})
        or not parsed.hostname
        or parsed.username is not None
        or parsed.fragment
        or parsed.query
        or (callback and parsed.path != CALLBACK)
        or (callback and not local and not SECURE)
    ):
        raise ValueError("Invalid provider or redirect URL")
    return parsed


def parse(values) -> Settings | None:
    issuer = values.get("SSO_ISSUER", "").strip()
    if not issuer:
        return None
    try:
        provider = _url(issuer)
        tenant = None
        if provider.hostname == "login.microsoftonline.com":
            tenant = str(UUID(provider.path.split("/")[1]))
            if provider.path != f"/{tenant}/v2.0":
                return None
        cfg = Settings(
            issuer,
            values.get("SSO_CLIENT_ID", "").strip(),
            values.get("SSO_CLIENT_SECRET", ""),
            values.get("SSO_REDIRECT_URI", "").strip(),
            tenant,
            values.get("SSO_REQUIRED_CLAIM", "roles").strip(),
            values.get("SSO_REQUIRED_VALUE", "Relaydesk.User").strip(),
            values.get("SSO_ALLOW_ALL", "").lower() == "true",
        )
        _url(cfg.redirect, callback=True)
    except (ValueError, IndexError):
        return None
    if (
        not cfg.client_id
        or not cfg.secret
        or not (cfg.allow_all or (cfg.claim and cfg.required))
    ):
        return None
    return cfg


def read_settings(c):
    row = one(c, "SELECT mode,revision,encrypted FROM sso_settings")
    values = {}
    if row["mode"] == "environment":
        values = os.environ
    elif row["mode"] == "custom":
        try:
            values = json.loads(cipher().decrypt(row["encrypted"]))
        except InvalidToken:
            raise HTTPException(503, "Restore the original storage key.") from None
    return row, values


def settings(c=None) -> Settings | None:
    return parse(read_settings(c)[1] if c is not None else os.environ)


def enabled(c=None) -> bool:
    return settings(c) is not None


def current_provider():
    with pool.connection() as c:
        row, values = read_settings(c)
        return (
            parse(values),
            row["revision"],
            values.get("SSO_LABEL") or "Microsoft Entra ID",
        )


@router.get("/config")
def config():
    cfg, _, label = current_provider()
    return {"enabled": cfg is not None, "label": label, "required": controls.sso_only}


class ProviderUpdate(BaseModel, extra="forbid"):
    mode: Literal["environment", "disabled", "custom"]
    revision: int = Field(ge=0)
    label: str = Field(default="Microsoft Entra ID", max_length=80)
    issuer: str = Field(default="", max_length=512)
    client_id: str = Field(default="", max_length=256)
    secret: SecretStr | None = Field(default=None, max_length=4096)
    redirect: str = Field(default="", max_length=512)
    claim: str = Field(default="roles", max_length=128)
    required: str = Field(default="Relaydesk.User", max_length=256)


@router.get("/settings")
def provider_settings(u=Depends(organization)):
    with pool.connection() as c:
        row, values = read_settings(c)
        audit(c, u["username"], "access.sso_settings", "provider", revision=row["revision"])
        return dict(
            revision=row["revision"],
            mode=row["mode"],
            locked=controls.sso_only,
            label=values.get("SSO_LABEL") or "Microsoft Entra ID",
            issuer=values.get("SSO_ISSUER", ""),
            client_id=values.get("SSO_CLIENT_ID", ""),
            redirect=values.get("SSO_REDIRECT_URI", ""),
            claim=values.get("SSO_REQUIRED_CLAIM", "roles"),
            required=values.get("SSO_REQUIRED_VALUE", "Relaydesk.User"),
        )


def prepare_provider(data, row, previous):
    issuer = data.issuer.strip()
    client = data.client_id.strip()
    secret = data.secret.get_secret_value() if data.secret else ""
    if (
        not secret
        and row["mode"] == "custom"
        and (issuer == previous["SSO_ISSUER"] and client == previous["SSO_CLIENT_ID"])
    ):
        secret = previous["SSO_CLIENT_SECRET"]
    if not secret.strip():
        raise HTTPException(422, "Enter a client secret for this issuer and client.")
    values = dict(
        SSO_ISSUER=issuer,
        SSO_CLIENT_ID=client,
        SSO_CLIENT_SECRET=secret,
        SSO_REDIRECT_URI=data.redirect.strip(),
        SSO_LABEL=data.label.strip(),
        SSO_REQUIRED_CLAIM=data.claim.strip(),
        SSO_REQUIRED_VALUE=data.required.strip(),
    )
    cfg = parse(values)
    if not cfg or not values["SSO_LABEL"]:
        raise HTTPException(
            422, "Check the issuer, callback URL, secure cookies and assignment."
        )
    # Only tenant-specific Entra endpoints and explicitly trusted OIDC issuers.
    trusted = os.getenv("SSO_TRUSTED_ISSUERS", "").split()
    if (
        issuer not in trusted
        and issuer != os.getenv("SSO_ISSUER", "").strip()
        and (
            not cfg.tenant
            or issuer != f"https://login.microsoftonline.com/{cfg.tenant}/v2.0"
        )
    ):
        raise HTTPException(
            422,
            "Ask the deployment operator to trust this issuer in SSO_TRUSTED_ISSUERS.",
        )
    try:
        _discover(cfg)
    except PROVIDER_ERRORS:
        raise HTTPException(
            422, "Provider discovery failed. Check the issuer URL."
        ) from None
    return cipher().encrypt(json.dumps(values).encode())


@router.put("/settings")
def save_provider(data: ProviderUpdate, u=Depends(organization)):
    if controls.sso_only:
        raise HTTPException(409, "SSO is enforced by deployment configuration.")
    with pool.connection() as c:
        row, previous = read_settings(c)
    if row["revision"] != data.revision:
        raise HTTPException(409, "Settings changed. Reopen the form.")
    encrypted = prepare_provider(data, row, previous) if data.mode == "custom" else None
    with pool.connection() as c:
        if not c.execute(
            "SELECT 1 FROM users WHERE enabled AND NOT sso AND role='admin'"
        ).fetchone():
            raise HTTPException(
                409, "Keep an enabled local organization administrator for recovery."
            )
        updated = one(
            c,
            """UPDATE sso_settings SET mode=%s,encrypted=%s,revision=revision+1
                     WHERE revision=%s RETURNING revision""",
            data.mode,
            encrypted,
            data.revision,
            code=409,
            detail="Settings changed. Reopen the form.",
        )
        c.execute("DELETE FROM sso_logins")
        c.execute(
            "DELETE FROM sessions USING users WHERE sessions.user_id=users.id AND users.sso"
        )
        c.execute("DELETE FROM identity_group_memberships")
        from server.workspaces.service import reconcile

        reconcile(c, u["username"])
        audit(
            c,
            u["username"],
            "sso.settings_updated",
            "organization",
            mode=data.mode,
            **updated,
        )
        return updated


def _discover(cfg):
    discovery = cfg.issuer.rstrip("/") + "/.well-known/openid-configuration"
    metadata = httpx.get(discovery, timeout=8).raise_for_status().json()
    if metadata["issuer"] != cfg.issuer:
        raise ValueError("Unexpected provider")
    for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        _url(metadata[name])
    return metadata


def _validate(cfg, encoded, keys, nonce):
    header = jwt.get_unverified_header(encoded)
    kid = header.get("kid")
    if header["alg"] != "RS256" or not isinstance(kid, str) or not kid:
        raise ValueError("Unsupported signing key")
    trusted = [
        key
        for key in keys
        if key.get("kid") == kid
        and key.get("use", "sig") == "sig"
        and key.get("alg", "RS256") == "RS256"
        and key.get("kty") == "RSA"
    ]
    if len(trusted) != 1:
        raise ValueError("No matching provider key")
    key = trusted[0]
    if cfg.tenant and "issuer" in key:
        if key["issuer"].replace("{tenantid}", cfg.tenant) != cfg.issuer:
            raise ValueError("Unexpected key issuer")
    claims = jwt.decode(
        encoded,
        jwt.PyJWK.from_dict(key, algorithm="RS256").key,
        algorithms=["RS256"],
        issuer=cfg.issuer,
        audience=cfg.client_id,
        options={
            "require": ["iss", "aud", "iat", "exp", "sub", "nonce"],
            "strict_aud": True,
        },
    )
    if (
        not secrets.compare_digest(claims["nonce"], nonce)
        or not 1 <= len(claims["sub"]) <= 255
    ):
        raise ValueError("Invalid nonce or subject")
    if claims.get("azp", cfg.client_id) != cfg.client_id:
        raise ValueError("Unexpected authorized party")
    if cfg.tenant and claims.get("tid") != cfg.tenant:
        raise ValueError("Unexpected tenant")
    values = claims.get(cfg.claim)
    if not cfg.allow_all and cfg.required not in (
        values if isinstance(values, list) else [values]
    ):
        raise ValueError("Required assignment missing")
    return claims


def _redeem(cfg, metadata, code, flow):
    data = {
        "grant_type": "authorization_code",
        "client_id": cfg.client_id,
        "code": code,
        "code_verifier": flow["verifier"],
        "redirect_uri": cfg.redirect,
    }
    methods = metadata.get(
        "token_endpoint_auth_methods_supported", ["client_secret_basic"]
    )
    auth = None
    if "client_secret_post" in methods:
        data["client_secret"] = cfg.secret
    elif "client_secret_basic" in methods:
        auth = (cfg.client_id, cfg.secret)
    else:
        raise ValueError("Unsupported client authentication")
    result = (
        httpx.post(metadata["token_endpoint"], data=data, auth=auth, timeout=12)
        .raise_for_status()
        .json()
    )
    keys = httpx.get(metadata["jwks_uri"], timeout=8).raise_for_status().json()["keys"]
    return _validate(cfg, result["id_token"], keys, flow["nonce"])


def _redirect(success):
    response = RedirectResponse("/" if success else "/?sso_error=1", status_code=303)
    response.delete_cookie(FLOW_COOKIE, secure=SECURE, httponly=True, samesite="lax")
    return response


def _failure(reason):
    with pool.connection() as c:
        audit(c, "anonymous", "sso.failed", reason)
    return _redirect(False)


@router.get("/start")
def start():
    cfg, revision, _ = current_provider()
    if not cfg:
        raise HTTPException(404, "SSO is disabled or misconfigured")
    try:
        endpoint = _discover(cfg)["authorization_endpoint"]
    except PROVIDER_ERRORS:
        return _failure("discovery")
    state, browser, nonce, verifier = token(), token(), token(), token()
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    query = urlencode(
        {
            "response_type": "code",
            "response_mode": "query",
            "client_id": cfg.client_id,
            "redirect_uri": cfg.redirect,
            "scope": "openid profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    with pool.connection() as c:
        if (
            one(c, "SELECT revision FROM sso_settings FOR SHARE")["revision"]
            != revision
        ):
            return _redirect(False)
        c.execute(
            """INSERT INTO sso_logins(state_digest,browser_digest,issuer,nonce,verifier)
               VALUES(%s,%s,%s,%s,%s)""",
            (digest(state), digest(browser), cfg.issuer, nonce, verifier),
        )
    response = RedirectResponse(endpoint + "?" + query, status_code=303)
    response.set_cookie(
        FLOW_COOKIE, browser, max_age=300, httponly=True, secure=SECURE, samesite="lax"
    )
    return response


def _sign_in(claims, revision=None):
    # A human-readable label is never an identity key. ':' is reserved for SSO.
    identity = claims["iss"], claims["sub"]
    label = claims.get("preferred_username") or claims.get("name")
    slug = (
        re.sub(r"[^a-z0-9._-]+", "-", label.lower())[:36]
        if isinstance(label, str)
        else "user"
    )
    username = "sso:" + slug + ":" + digest("\n".join(identity))[:16]
    with pool.connection() as c:
        c.execute("SELECT pg_advisory_xact_lock(481233)")
        if (
            revision is not None
            and one(c, "SELECT revision FROM sso_settings FOR SHARE")["revision"]
            != revision
        ):
            audit(c, "anonymous", "sso.failed", "configuration changed")
            return _redirect(False)
        created = c.execute(
            """INSERT INTO users(username,password_hash,role,sso,sso_issuer,sso_subject)
               VALUES(%s,'!','viewer',true,%s,%s)
               ON CONFLICT(sso_issuer,sso_subject) DO NOTHING RETURNING id""",
            (username, *identity),
        ).fetchone()
        user = one(
            c,
            """SELECT username,id,enabled FROM users WHERE sso
                     AND sso_issuer=%s AND sso_subject=%s FOR UPDATE""",
            *identity,
        )
        if created:
            audit(c, "system", "user.created.sso.viewer", user["username"])
        if not user["enabled"]:
            audit(c, user["username"], "sso.failed", "disabled")
            return _redirect(False)
        c.execute(
            "DELETE FROM identity_group_memberships WHERE user_id=%s", (user["id"],)
        )
        groups = claims.get("groups")
        if (
            isinstance(claims.get("tid"), str)
            and isinstance(groups, list)
            and not claims.get("hasgroups")
            and not claims.get("_claim_names")
        ):
            for gid in groups:
                try:
                    external = UUID(str(gid))
                except ValueError:
                    continue
                c.execute(
                    """INSERT INTO identity_group_memberships VALUES(%s,%s,%s,%s,
                    least(now()+interval '15 minutes',to_timestamp(%s))) ON CONFLICT DO NOTHING""",
                    (user["id"], identity[0], claims["tid"], external, claims["exp"]),
                )
        from server.workspaces.service import reconcile

        reconcile(c, "system")
        response = _redirect(True)
        issue_session(c, response, user["id"])
        audit(c, user["username"], "sso.login", "session")
        return response


@router.get("/callback")
def callback(request: Request):
    cfg, revision, _ = current_provider()
    params = request.query_params
    state = params.get("state", "")
    browser = request.cookies.get(FLOW_COOKIE, "")
    if not cfg or not state or not browser:
        return _failure("state")
    # Consume the transaction exactly once, before making external requests.
    with pool.connection() as c:
        flow = c.execute(
            """DELETE FROM sso_logins WHERE state_digest=%s AND browser_digest=%s
               AND issuer=%s AND expires>now() RETURNING nonce,verifier""",
            (digest(state), digest(browser), cfg.issuer),
        ).fetchone()
    if not flow:
        return _failure("state")
    code = params.get("code")
    if not code or "error" in params or params.get("iss", cfg.issuer) != cfg.issuer:
        return _failure("authorization")
    try:
        claims = _redeem(cfg, _discover(cfg), code, flow)
    except PROVIDER_ERRORS:
        return _failure("identity or assignment")
    return _sign_in(claims, revision)
