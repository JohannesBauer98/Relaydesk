"""Lease protocol. Never keep a database transaction open during inference."""

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb

from server.agents.release import compatible
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import one, pool, token
from server.integrations.openai import model
from server.integrations.openai.settings import credentials
from server.runs import cleanup
from server.runs.approvals import continuation_text, current_context
from server.runs.lifecycle import ACTIVE, RUN_PHASE, active, interrupt
from server.runs.limits import reserve

from .leases import authenticate
from .schemas import Step


# Workflow edits are locked out while a run is queued, active or awaiting approval.
STEP_LIMIT = "(SELECT max_steps FROM workflows WHERE id=runs.workflow_id)"


def permitted(agent, data, wid):
    return (
        (not controls.exact_version or compatible(agent["agent_version"]))
        and not controls.simulation_only
        and (not controls.managed_only or (not data.full_desktop and agent["poll_mode"] == "managed"))
        and (controls.workflows is None or wid in controls.workflows)
    )


def decide(data: Step, request: Request):
    marker = token()
    with pool.connection() as c:
        agent = authenticate(c, request)
        aid = agent["id"]
        job = c.execute(
            f"""UPDATE runs SET step_token=%s,steps=steps+1
             WHERE {ACTIVE} AND step_token IS NULL AND steps<{STEP_LIMIT}
             RETURNING workspace_id,input,history,workflow_id,steps,openai_model,approval,
                       {RUN_PHASE} AS phase""",
            (marker, *active(data, aid)),
        ).fetchone()
        if job is None:
            closing = c.execute(
                f"""SELECT id,workflow_id,workspace_id,source,approval,history FROM runs
                    WHERE {ACTIVE} AND step_token=%s AND steps<{STEP_LIMIT} FOR UPDATE""",
                (*active(data, aid), cleanup.TOKEN),
            ).fetchone()
            if closing:
                allowed = permitted(agent, data, closing["workflow_id"]) and current_context(c, closing)
                decision = cleanup.step(c, closing, data, aid, allowed)
                if decision:
                    return decision
            # The worker stops on 409. Commit the interruption before replying,
            # without disturbing another lease or a decision still in flight.
            interrupt(
                c,
                f"{ACTIVE} AND step_token IS NULL AND steps>={STEP_LIMIT}",
                active(data, aid),
                "Decision budget exhausted. Check the target before rerunning.",
                failure_code="STEP_LIMIT_REACHED",
            )
        elif not permitted(agent, data, job["workflow_id"]) or not reserve(c, data.id, job["workspace_id"]):
            interrupt(
                c,
                ACTIVE,
                active(data, aid),
                "Deployment policy or decision budget stopped inference",
            )
            job = None
        else:
            _, api_key, _ = credentials(c, job["workspace_id"])
            spec = one(
                c,
                """SELECT instructions, w.app_paths,
                   (w.approval->>'close_on_rejection'='true' OR w.approval->>'close_on_timeout'='true')
                       AS cleanup_enabled
                   FROM skills s JOIN workflows w ON w.skill_id=s.id
                   WHERE w.id=%s AND kind='computer'""",
                job["workflow_id"],
                code=403,
                detail="Not a computer skill",
            )

            if data.full_desktop and (
                data.multi_app
                or spec["app_paths"] is not None
                or agent["poll_mode"] == "managed"
            ):
                raise HTTPException(
                    422, "Full desktop is incompatible with app restrictions"
                )

    if job is None:
        raise HTTPException(
            409, "Lease inactive, decision pending or step limit reached"
        )

    def trace(status, metadata):
        # Commit independently so a late response survives cancellation.
        with pool.connection() as c:
            audit(
                c,
                "system",
                "openai." + status,
                data.id,
                step=job["steps"],
                agent_id=aid,
                **metadata,
            )

    try:
        decision, history = model.step(
            api_key=api_key,
            model=job["openai_model"],
            instructions=continuation_text(job["approval"]["rule"])
            if job["approval"]
            else spec["instructions"],
            user_input=job["input"],
            preparing=job["phase"] == "preparation",
            preparation=job["approval"]["proposal"] if job["approval"] else None,
            image=data.image,
            feedback=data.feedback,
            multi_app=data.multi_app,
            desktop_platform=agent["platform"] if data.full_desktop else None,
            shortcut_modifier=data.shortcut_modifier or data.browser_modifier,
            window_owned=data.window_owned if data.shortcut_modifier else None,
            can_close_window=job["phase"] != "preparation" and (
                data.can_close_window if data.shortcut_modifier else data.can_close_browser
            ),
            history=job["history"],
            trace=trace,
        )
        if job["phase"] == "preparation" and decision["result"] is not None:
            # Preserve validated, redacted actions. The terminal observation is
            # one decision without a pending tool call or any replayable action.
            boundary = {"actions": []}
            if spec["cleanup_enabled"] and data.window_owned and (guard := cleanup.observation(data)):
                boundary["close_guard"] = guard
            history = [*job["history"], boundary]
    except model.ModelError as exc:
        with pool.connection() as c:
            if c.execute(
                """UPDATE runs SET status='failed',finished_at=now(),error=%s,lease=NULL,
                         history='[]',step_token=NULL WHERE id=%s AND step_token=%s""",
                (str(exc), data.id, marker),
            ).rowcount:
                audit(
                    c, f"agent:{aid}", "run.model_failed", data.id,
                    failure_code=exc.code, step=job["steps"], phase=job["phase"],
                )
        raise HTTPException(502, str(exc)) from None
    with pool.connection() as c:
        authenticate(c, request)
        one(
            c,
            f"UPDATE runs SET history=%s,step_token=NULL,action_cursor=0 WHERE {ACTIVE} AND step_token=%s RETURNING id",
            Jsonb(history),
            *active(data, aid),
            marker,
            code=409,
            detail="Lease inactive",
        )
        audit(
            c,
            f"agent:{aid}",
            "run.step",
            data.id,
            step=job["steps"],
            actions=[a["type"] for a in decision["actions"]],
        )
    if (
        data.browser_modifier
        and not data.shortcut_modifier
        and decision.get("close_window")
    ):
        decision["close_browser"] = decision.pop("close_window")
    return decision
