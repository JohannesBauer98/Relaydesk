"""Admission checks and idempotent enqueue in the caller's transaction."""

from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, StringConstraints

from . import openai_settings
from .db import RUN, audit, one


class Run(BaseModel):
    input: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


def enqueue(c, wid, data, actor, request_id=None, *, source="manual"):
    flow = one(
        c,
        """SELECT enabled,kind FROM workflows w JOIN skills s ON w.skill_id=s.id
                  WHERE w.id=%s FOR SHARE OF w,s""",
        wid,
    )
    if not flow["enabled"]:
        raise HTTPException(409, "Workflow disabled")
    model = None
    if flow["kind"] == "computer":
        settings = openai_settings.summary(c, False)
        if not settings["openai_configured"]:
            raise HTTPException(409, "Configure OpenAI in Settings")
        model = settings["model"]
    if flow["kind"] == "google" and len(data.input) > 300:
        raise HTTPException(422, "Search queries must be 300 characters or fewer")
    row = c.execute(
        f"""INSERT INTO runs(workflow_id,input,source,actor,request_id,openai_model)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(workflow_id,request_id) DO NOTHING RETURNING {RUN}""",
        (wid, data.input, source, actor, request_id, model),
    ).fetchone()
    if row:
        audit(c, actor, "run.queued", row["id"], workflow_id=wid, source=source)
    else:
        row = one(
            c,
            f"SELECT {RUN} FROM runs WHERE workflow_id=%s AND request_id=%s",
            wid,
            request_id,
        )
        if row["input"] != data.input:
            raise HTTPException(
                409, "Idempotency key already used for a different input"
            )
        audit(c, actor, "run.duplicate", row["id"], outcome="skipped")
    return row
