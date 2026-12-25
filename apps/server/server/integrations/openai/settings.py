"""Workspace settings. Only the control plane can decrypt credentials."""

import hmac
import os
import re

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, SecretStr

from server.auth import admin
from server.core.audit import audit
from server.core.database import one, pool

router = APIRouter()
MODELS = ("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna", "gpt-6.3-astra")


def cipher():
    return Fernet(os.environ["OPENAI_STORAGE_KEY"])


def fingerprint(key):
    # Fernet encryption is randomized. A keyed digest enforces uniqueness across rows.
    return hmac.digest(os.environ["OPENAI_STORAGE_KEY"].encode(), key, "sha256")


def initialize(c):
    # The migration job alone receives legacy environment values.
    if not os.getenv("OPENAI_STORAGE_KEY"):
        raise RuntimeError(
            "Run scripts/init.py or restore runtime.env before upgrading."
        )
    box = cipher()
    rows = c.execute(
        "SELECT workspace_id,encrypted_key,key_fingerprint FROM openai_settings"
    ).fetchall()
    for wid, encrypted, stored in rows:
        if encrypted:
            try:
                raw = box.decrypt(encrypted)
            except InvalidToken:
                raise RuntimeError("Restore the original OpenAI storage key.") from None
            if stored is None:
                c.execute(
                    "UPDATE openai_settings SET key_fingerprint=%s WHERE workspace_id=%s",
                    (fingerprint(raw), wid),
                )
    if not rows:
        import_legacy(c, box)
    c.execute(
        """INSERT INTO openai_settings(workspace_id,model)
           SELECT id,%s FROM workspaces ON CONFLICT(workspace_id) DO NOTHING""",
        (MODELS[0],),
    )


def import_legacy(c, box):
    key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL") or MODELS[0]
    if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,200}", model):
        raise RuntimeError("Invalid legacy OpenAI model")
    c.execute(
        """INSERT INTO openai_settings(workspace_id,model,encrypted_key,key_fingerprint)
           VALUES(1,%s,%s,%s)""",
        (
            model,
            box.encrypt(key.encode()) if key else None,
            fingerprint(key.encode()) if key else None,
        ),
    )
    c.execute(
        """UPDATE runs SET openai_model=%s WHERE workspace_id=1 AND status IN ('queued','running')
           AND openai_model IS NULL""",
        (model,),
    )


def credentials(c, workspace_id):
    row = one(
        c,
        "SELECT model,encrypted_key,revision FROM openai_settings WHERE workspace_id=%s",
        workspace_id,
    )
    try:
        encrypted = row["encrypted_key"]
        key = cipher().decrypt(encrypted).decode() if encrypted else ""
    except InvalidToken:
        raise HTTPException(503, "Restore the original OpenAI storage key.") from None
    return row["model"], key, row["revision"]


def summary(c, workspace_id, privileged):
    model, key, revision = credentials(c, workspace_id)
    result = dict(model=model, openai_configured=bool(key))
    if privileged:
        result.update(
            openai_models=list(dict.fromkeys((*MODELS, model))),
            openai_revision=revision,
            openai_key_suffix=key[-4:] if len(key) >= 12 else None,
        )
    return result


class Settings(BaseModel, extra="forbid"):
    model: str
    revision: int = Field(ge=1)
    api_key: SecretStr | None = None


def verify(model, key):
    try:
        response = httpx.get(
            f"https://api.openai.com/v1/models/{model}",
            headers={"Authorization": f"Bearer {key}"},
            timeout=8,
            follow_redirects=False,
        )
        if response.status_code in (401, 403, 404):
            raise HTTPException(
                422, "Check the API key and project access to this model."
            )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and data.get("id") == model:
            return
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(502, "Could not verify access with OpenAI. Try again later.")


@router.put("/settings/openai")
def update(data: Settings, u=Depends(admin)):
    workspace_id = u["workspace_id"]
    with pool.connection() as c:
        current, key, revision = credentials(c, workspace_id)
    conflict = HTTPException(409, "Settings changed. Close this dialog and refresh.")
    if data.revision != revision:
        raise conflict
    if data.model not in MODELS and data.model != current:
        raise HTTPException(422, "Choose an available model.")
    replacement = data.api_key is not None
    if replacement:
        key = data.api_key.get_secret_value().strip()
    if not re.fullmatch(r"[!-~]{12,512}", key):
        raise HTTPException(422, "Enter a valid OpenAI API key.")
    # Keep network I/O outside the transaction. Reject stale edits atomically.
    verify(data.model, key)
    with pool.connection() as c:
        try:
            changed = c.execute(
                """UPDATE openai_settings SET model=%s, encrypted_key=coalesce(%s,encrypted_key),
                   key_fingerprint=%s, revision=revision+1 WHERE workspace_id=%s AND revision=%s""",
                (
                    data.model,
                    cipher().encrypt(key.encode()) if replacement else None,
                    fingerprint(key.encode()),
                    workspace_id,
                    revision,
                ),
            ).rowcount
        except UniqueViolation:
            raise HTTPException(409, "Use a separate API key for each workspace.") from None
        if not changed:
            raise conflict
        audit(
            c,
            u["username"],
            "settings.openai",
            workspace_id,
            previous_model=current,
            model=data.model,
            key_changed=replacement,
        )
        return summary(c, workspace_id, True)
