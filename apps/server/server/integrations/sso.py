"""One trusted OIDC issuer. Local roles survive sign-ins and IdP profile changes."""

import base64
import hashlib
import os
import re
import secrets
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from server.auth import SECURE, issue_session
from server.core.audit import audit
from server.core.database import digest, one, pool, token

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


def settings() -> Settings | None:
    issuer = os.getenv("SSO_ISSUER", "").strip()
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
            os.getenv("SSO_CLIENT_ID", "").strip(),
            os.getenv("SSO_CLIENT_SECRET", ""),
            os.getenv("SSO_REDIRECT_URI", "").strip(),
            tenant,
            os.getenv("SSO_REQUIRED_CLAIM", "roles").strip(),
            os.getenv("SSO_REQUIRED_VALUE", "Relaydesk.User").strip(),
            os.getenv("SSO_ALLOW_ALL", "").lower() == "true",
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


def enabled() -> bool:
    return settings() is not None


@router.get("/config")
def config():
    return {
        "enabled": enabled(),
        "label": os.getenv("SSO_LABEL") or "Microsoft Entra ID",
    }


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
    cfg = settings()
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


def _sign_in(claims):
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
    cfg = settings()
    params = request.query_params
    state = params.get("state", "")
    browser = request.cookies.get(FLOW_COOKIE, "")
    if not cfg or not state or not browser:
        return _redirect(False)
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
    return _sign_in(claims)
