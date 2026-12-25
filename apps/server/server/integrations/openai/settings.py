"""Deployment-wide defaults. Only the control plane can decrypt credentials."""

import os
import re

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr

from server.auth import organization
from server.core.audit import audit
from server.core.database import one, pool

router = APIRouter()
MODELS = ("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna", "gpt-6.3-astra")


def cipher():
    return Fernet(os.environ["OPENAI_STORAGE_KEY"])


def initialize(c):
    # The migration job alone receives legacy environment values.
    if not os.getenv("OPENAI_STORAGE_KEY"):
        raise RuntimeError(
            "Run scripts/init.py or restore runtime.env before upgrading."
        )
    box = cipher()
    existing = c.execute("SELECT encrypted_key FROM openai_settings").fetchone()
    if existing:
        if existing[0]:
            try:
                box.decrypt(existing[0])
            except InvalidToken:
                raise RuntimeError("Restore the original OpenAI storage key.") from None
        return
    key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL") or MODELS[0]
    if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,200}", model):
        raise RuntimeError("Invalid legacy OpenAI model")
    c.execute(
        "INSERT INTO openai_settings(model,encrypted_key) VALUES(%s,%s)",
        (model, box.encrypt(key.encode()) if key else None),
    )
    c.execute(
        """UPDATE runs SET openai_model=%s WHERE status IN ('queued','running')
           AND openai_model IS NULL""",
        (model,),
    )


def credentials(c):
    row = one(c, "SELECT model,encrypted_key,revision FROM openai_settings")
    try:
        encrypted = row["encrypted_key"]
        key = cipher().decrypt(encrypted).decode() if encrypted else ""
    except InvalidToken:
        raise HTTPException(503, "Restore the original OpenAI storage key.") from None
    return row["model"], key, row["revision"]


def summary(c, privileged):
    model, key, revision = credentials(c)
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
def update(data: Settings, u=Depends(organization)):
    with pool.connection() as c:
        current, key, revision = credentials(c)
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
        if not c.execute(
            """UPDATE openai_settings SET model=%s, encrypted_key=coalesce(%s,encrypted_key),
               revision=revision+1 WHERE revision=%s""",
            (
                data.model,
                cipher().encrypt(key.encode()) if replacement else None,
                revision,
            ),
        ).rowcount:
            raise conflict
        audit(
            c,
            u["username"],
            "settings.openai",
            "deployment",
            previous_model=current,
            model=data.model,
            key_changed=replacement,
        )
        return summary(c, True)
