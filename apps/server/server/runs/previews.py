"""Short-lived approval images. Never put pixels in history, logs or backups."""

import base64
from collections import OrderedDict
from threading import Lock

from fastapi import HTTPException, Response

from server.core.audit import audit
from server.core.database import one, pool
from server.integrations.openai.errors import ModelError
from server.integrations.openai.validation import _dimensions

from .approvals import identities, rights

# A restart, another API process or eviction can make the preview unavailable.
# No image is ever used to grant permission or select a desktop.
_images = OrderedDict()
_lock = Lock()
_MAX_BYTES = 48 * 1024 * 1024


def decode(encoded):
    try:
        _dimensions(encoded)
    except ModelError:
        raise HTTPException(422, "Invalid approval image") from None
    return base64.b64decode(encoded, validate=True)


def remember(rid, fingerprint, image):
    with _lock:
        _images[rid, fingerprint] = image
        while len(_images) > 64 or sum(map(len, _images.values())) > _MAX_BYTES:
            _images.popitem(last=False)


def discard_closed(c):
    with _lock:
        keys = set(_images)
    if not keys:
        return
    active = c.execute(
        """SELECT id,approval->>'fingerprint' AS fingerprint FROM runs
           WHERE id=ANY(%s) AND status='awaiting_approval' AND expires>clock_timestamp()
           AND NOT (approval ? 'approved_by')""",
        ([rid for rid, _ in keys],),
    )
    closed = keys - {(row["id"], row["fingerprint"]) for row in active}
    with _lock:
        for key in closed:
            _images.pop(key, None)


def read(rid, user):
    with pool.connection() as c:
        row = one(c, """SELECT approval FROM runs WHERE id=%s AND status='awaiting_approval'
            AND approval_until>clock_timestamp() AND expires>clock_timestamp()
            AND NOT (approval ? 'approved_by') FOR SHARE""", rid)
        gate = row["approval"]
        keys = identities(c, user["workspace_id"], user["id"])
        if gate["requester"] != user["id"] and not rights(gate, keys):
            raise HTTPException(403, "Approval access required")
        with _lock:
            image = _images.get((rid, gate["fingerprint"]))
        if image is None:
            raise HTTPException(404, "Preview no longer available")
        audit(c, user["username"], "run.approval_preview", rid, stage=gate["stage"])
    return Response(image, media_type="image/png", headers={"Cache-Control": "private, no-store"})
