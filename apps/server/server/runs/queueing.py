"""Admission checks and idempotent enqueue in the caller's transaction."""

from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, StringConstraints

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import RUN, one
from server.integrations.openai import settings as openai_settings

from .approvals import can_route
from .limits import admit


class Run(BaseModel):
    input: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


def enqueue(c, wid, data, actor, request_id=None, *, source="manual", retry=None):
    flow = one(
        c,
        """SELECT enabled,kind,w.workspace_id,w.approval FROM workflows w JOIN skills s ON w.skill_id=s.id
                  WHERE w.id=%s FOR SHARE OF w,s""",
        wid,
    )
    if not flow["enabled"]:
        raise HTTPException(409, "Workflow disabled")
    if flow["kind"] != "computer":
        raise HTTPException(409, "Retired skill")
    if controls.simulation_only:
        raise HTTPException(403, "Deployment policy blocks live workflows")
    # Check after acquiring the workflow and skill locks, in a fresh statement
    # snapshot. Workers execute the live definition, never a historical copy.
    if retry is not None:
        # Webhook keys cannot use the reserved @ prefix. One child per failure.
        request_id = f"@retry:{retry['id']}"
        if not c.execute(
            """SELECT 1 FROM workflow_versions v JOIN workflow_definitions d
           ON d.workflow_id=v.workflow_id AND d.definition=v.definition
           WHERE v.workflow_id=%s AND v.version=%s AND v.version=(
             SELECT max(version) FROM workflow_versions WHERE workflow_id=%s)""",
            (wid, retry["workflow_version"], wid),
        ).fetchone():
            raise HTTPException(409, "Workflow changed. Review it before starting a new run.")
    admit(c, wid, flow["workspace_id"], request_id)
    if flow["approval"] and flow["approval"].get("mode") != "continue":
        raise HTTPException(409, "Review and replace the old approval before starting a run.")
    if flow["approval"] and not can_route(c, flow["workspace_id"], flow["approval"]):
        # A replay returns the prior run even if its recipients have since lost access.
        if not request_id or not c.execute(
            "SELECT FROM runs WHERE workflow_id=%s AND request_id=%s", (wid, request_id)
        ).fetchone():
            raise HTTPException(409, "No eligible reviewer. Update the approval assignments before starting a run.")
    settings = openai_settings.summary(c, flow["workspace_id"], False)
    if not settings["openai_configured"]:
        raise HTTPException(409, "Configure OpenAI in Settings")
    model = settings["model"]
    row = c.execute(
        f"""INSERT INTO runs(workspace_id,workflow_id,input,source,actor,request_id,openai_model,workflow_version)
            VALUES(%s,%s,%s,%s,%s,%s,%s,(SELECT max(version) FROM workflow_versions
               WHERE workflow_id=%s)) ON CONFLICT(workflow_id,request_id) DO NOTHING RETURNING {RUN}""",
        (flow["workspace_id"], wid, data.input, source, actor, request_id, model, wid),
    ).fetchone()
    if row:
        details = dict(workflow_id=wid, source=source, workflow_version=row["workflow_version"])
        if retry is not None:
            details["retry_of"] = retry["id"]
        audit(c, actor, "run.queued", row["id"], **details)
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
