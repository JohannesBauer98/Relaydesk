import hmac
import os
import re
import time

from fastapi import HTTPException
from pydantic import ValidationError

from server.core.audit import audit
from server.core.database import one, pool, token
from server.runs.queueing import Run, enqueue


def signing_secret(salt):
    return hmac.digest(
        os.environ["HOOK_MASTER"].encode(), salt.encode(), "sha256"
    ).hex()


def webhook(wid, data, u):
    salt = token() if data.enabled else None
    with pool.connection() as c:
        one(
            c,
            "UPDATE workflows SET salt=%s WHERE id=%s AND deleted_at IS NULL RETURNING id",
            salt,
            wid,
        )
        audit(c, u["username"], "webhook.rotated" if salt else "webhook.disabled", wid)
    return dict(secret=signing_secret(salt) if salt else None)


def inbound(wid, request):
    stamp = request.headers.get("X-Relaydesk-Timestamp", "")
    sig = request.headers.get("X-Relaydesk-Signature", "")
    key = request.headers.get("Idempotency-Key", "")
    if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,120}", key):
        raise HTTPException(400, "Invalid or missing Idempotency-Key")
    if (
        not re.fullmatch("[0-9]{10}", stamp)
        or abs(time.time() - int(stamp)) > 300
        or not re.fullmatch("[a-f0-9]{64}", sig)
    ):
        raise HTTPException(401, "Invalid or expired signature")
    body = request.state.raw
    with pool.connection() as c:
        workflow = one(
            c,
            "SELECT salt,workspace_id FROM workflows WHERE id=%s AND salt IS NOT NULL FOR SHARE",
            wid,
        )
        salt = workflow["salt"]
        message = f"{stamp}.{key}.".encode() + body
        if not hmac.compare_digest(
            sig, hmac.digest(signing_secret(salt).encode(), message, "sha256").hex()
        ):
            raise HTTPException(401, "Invalid signature")
        request.state.actor = f"hook:{wid}"
        request.state.workspace = workflow["workspace_id"]
        try:
            data = Run.model_validate_json(body)
        except ValidationError:
            raise HTTPException(
                422, "Expected a JSON object with a non-empty input string"
            ) from None
        run = enqueue(c, wid, data, f"hook:{wid}", key, source="webhook")
        # Webhook credentials authorize submission, not reading run content.
        return {"id": run["id"], "status": run["status"]}
