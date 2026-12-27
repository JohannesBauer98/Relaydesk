"""One approval per prepared run. Every transition owns the run row lock."""

import json
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StrictBool, model_validator

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import digest, one, pool
from server.core.schemas import Label
from . import cleanup

Minutes = Annotated[int, Field(strict=True, ge=1, le=1440)]
Principal = Annotated[
    str, Field(pattern=r"^(user:[1-9][0-9]{0,9}|group:[0-9a-f]{64})$")
]


class NextStep(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: Label
    instructions: str = Field(min_length=1, max_length=4000)


class Approval(BaseModel, extra="forbid", str_strip_whitespace=True):
    action: Label
    mode: Literal["continue"]
    steps: list[NextStep] = Field(default_factory=list, max_length=99)
    instructions: str = Field(min_length=1, max_length=4000)
    reviewers: list[Principal] = Field(min_length=1, max_length=50)
    minutes: Minutes
    on_timeout: Literal["stop", "escalate"]
    recipients: list[Principal] = Field(default_factory=list, max_length=50)
    escalators: list[Principal] = Field(default_factory=list, max_length=50)
    final_minutes: Minutes = 15
    notify: bool = True
    close_on_rejection: StrictBool = Field(default=False, exclude_if=lambda value: not value)
    close_on_timeout: StrictBool = Field(default=False, exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def consistent(self):
        if len(continuation_text(self.model_dump())) > 4000:
            raise ValueError("Limit approved instructions to 4000 characters")
        if self.on_timeout == "escalate":
            if not self.recipients or set(self.recipients).intersection(self.reviewers):
                raise ValueError("Choose distinct escalation recipients")
        elif self.recipients or self.escalators:
            raise ValueError("Unexpected escalation settings")
        return self


def continuation_text(rule):
    return "\n\n".join([rule["instructions"], *(s["instructions"] for s in rule.get("steps", []))])


class Decision(BaseModel, extra="forbid", str_strip_whitespace=True):
    decision: Literal["approve", "reject", "escalate"]
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    stage: Literal[1, 2]
    reason: str = Field(default="", max_length=500)


# External IDs are unique only within an issuer and tenant.
GROUP_KEY = """'group:'||encode(sha256(convert_to(
    jsonb_build_array(b.issuer,b.tenant,b.external_id)::text,'UTF8')), 'hex')"""


def directory(c, w):
    # A mapped group is eligible only through its own active reviewer grant.
    return c.execute(
        f"""SELECT 'user:'||u.id AS key,u.username AS name,true AS available FROM workspace_access a
        JOIN users u ON a.user_id=u.id WHERE a.workspace_id=%s AND a.permissions @> ARRAY['content','review']
        UNION ALL SELECT {GROUP_KEY}, b.label, EXISTS (
          SELECT FROM identity_group_memberships i JOIN workspace_access a
            ON a.user_id=i.user_id AND a.workspace_id=b.workspace_id
          WHERE (i.issuer,i.tenant,i.external_id)=(b.issuer,b.tenant,b.external_id)
            AND i.expires_at>statement_timestamp() AND a.permissions @> ARRAY['content','review']
        ) FROM group_role_bindings b
        JOIN workspace_roles r USING(workspace_id) WHERE b.workspace_id=%s AND r.name=b.role
        AND r.permissions @> ARRAY['content','review'] ORDER BY name""",
        (w, w),
    ).fetchall()


def validate(c, w, rule):
    keys = set(rule.reviewers + rule.recipients + rule.escalators)
    if keys - {p["key"] for p in directory(c, w)}:
        raise HTTPException(422, "Choose eligible workspace reviewers")


def can_route(c, workspace, rule):
    """A later automatic escalation may still reach an active reviewer."""
    assigned = set(rule["reviewers"])
    if rule["on_timeout"] == "escalate":
        assigned.update(rule["recipients"])
    return any(
        p["available"] and p["key"] in assigned for p in directory(c, workspace)
    )


def identities(c, w, uid):
    return {
        row["key"]
        for row in c.execute(
            f"""SELECT 'user:'||user_id AS key FROM workspace_access
       WHERE workspace_id=%s AND user_id=%s AND permissions @> ARRAY['content','review']
       UNION ALL SELECT {GROUP_KEY} FROM group_role_bindings b
       JOIN identity_group_memberships i USING(issuer,tenant,external_id)
       JOIN workspace_roles r ON r.workspace_id=b.workspace_id AND r.name=b.role
       JOIN workspace_access a ON a.workspace_id=b.workspace_id AND a.user_id=i.user_id
       WHERE b.workspace_id=%s AND i.user_id=%s AND i.expires_at>statement_timestamp()
       AND r.permissions @> ARRAY['content','review'] AND a.permissions @> ARRAY['content','review']""",
            (w, uid, w, uid),
        )
    }


def rights(g, keys):
    rule = g["rule"]
    initial = g["stage"] == 1
    actions = []
    if keys.intersection(rule["reviewers" if initial else "recipients"]):
        actions.extend(["approve", "reject"])
    if (
        initial
        and rule["on_timeout"] == "escalate"
        and keys.intersection(rule["escalators"])
    ):
        actions.append("escalate")
    return actions


def context(c, rid):
    return one(
        c,
        """SELECT r.id,r.workspace_id,r.workflow_id,r.input,r.actor,r.source,r.agent_id,
        r.openai_model,r.result,w.approval AS rule,w.skill_id,w.app_paths,w.timeout,w.require_approval,
        s.instructions,a.platform,a.approved_apps,a.poll_mode,
        CASE WHEN r.source='manual' THEN (SELECT id FROM users WHERE username=r.actor)
             WHEN r.source='service' THEN (SELECT owner_id FROM service_accounts WHERE
                 workspace_id=r.workspace_id AND 'service:'||id=r.actor AND digest IS NOT NULL AND expires_at>statement_timestamp())
             ELSE w.approval_owner END AS requester
        FROM runs r JOIN workflows w ON w.id=r.workflow_id JOIN skills s ON w.skill_id=s.id
        JOIN agents a ON a.id=r.agent_id WHERE r.id=%s""",
        rid,
    )


def fingerprint(ctx):
    return digest(json.dumps(ctx, sort_keys=True, separators=(",", ":")))


def event(c, actor, rid, g, name, **extra):
    audit(
        c,
        actor,
        "run.approval_" + name,
        rid,
        stage=g["stage"],
        fingerprint=g["fingerprint"],
        **extra,
    )


def pin(c, rid):
    ctx = context(c, rid)
    ctx.pop("result")
    c.execute(
        "UPDATE runs SET preparation_hash=%s WHERE id=%s", (fingerprint(ctx), rid)
    )


def prepare(c, rid, steps):
    ctx = context(c, rid)
    before = {k: v for k, v in ctx.items() if k != "result"}
    if (
        not ctx["requester"]
        or not c.execute(
            "SELECT 1 FROM runs WHERE id=%s AND preparation_hash=%s",
            (rid, fingerprint(before)),
        ).fetchone()
    ):
        c.execute(
            "UPDATE runs SET status='failed',result='',lease=NULL,history='[]',finished_at=now(),error='Preparation context changed.' WHERE id=%s",
            (rid,),
        )
        audit(
            c, "system", "run.failed", rid, reason="Preparation context changed",
            phase="preparation", step=steps, failure_code="PREPARATION_CHANGED",
        )
        return None
    rule = ctx["rule"]
    budget = one(
        c,
        """SELECT w.max_steps, floor(extract(epoch from r.deadline-clock_timestamp()))::int AS seconds
           FROM runs r JOIN workflows w ON r.workflow_id=w.id WHERE r.id=%s""",
        rid,
    )
    if steps >= budget["max_steps"] or budget["seconds"] < 1:
        exhausted = steps >= budget["max_steps"]
        reason = "Preparation used the entire decision budget." if exhausted else "Preparation used the entire execution time."
        c.execute(
            "UPDATE runs SET status='failed',result='',lease=NULL,history='[]',finished_at=now(),error=%s WHERE id=%s", (reason, rid)
        )
        audit(
            c, "system", "run.failed", rid, reason=reason,
            phase="preparation", step=steps, failure_code="STEP_LIMIT_REACHED" if exhausted else "DEADLINE",
        )
        return None
    g = dict(
        rule=rule,
        requester=ctx["requester"],
        stage=1,
        remaining=budget["seconds"],
        fingerprint=fingerprint(ctx),
        proposal=ctx["result"],
        model=ctx["openai_model"],
        platform=ctx["platform"],
        mode=ctx["poll_mode"],
        apps=ctx["app_paths"].get(ctx["platform"])
        if ctx["app_paths"]
        else ctx["approved_apps"],
    )
    row = one(
        c,
        """UPDATE runs SET status='awaiting_approval',finished_at=NULL,action_cursor=0,
        approval=%s,
        deadline=NULL, approval_until=clock_timestamp()+%s*interval '1 minute'
        WHERE id=%s RETURNING approval_until""",
        Jsonb(g),
        rule["minutes"],
        rid,
    )
    event(
        c,
        "system",
        rid,
        g,
        "requested",
        until=row["approval_until"].isoformat(),
        outcome="requested",
    )
    return g["fingerprint"]


def current_context(c, r):
    ctx = context(c, r["id"])
    g = r["approval"]
    if (
        not ctx["requester"]
        or fingerprint(ctx) != g["fingerprint"]
        or ctx["rule"] != g["rule"]
        or ctx["result"] != g["proposal"]
    ):
        return False
    return bool(
        c.execute(
            """SELECT 1 FROM workspace_access WHERE workspace_id=%s AND user_id=%s
        AND 'run'=ANY(permissions) AND (%s <> 'service' OR admin)""",
            (r["workspace_id"], ctx["requester"], r["source"]),
        ).fetchone()
    )


def stop(c, r, reason, actor="system", status="approval_expired", *, allow_cleanup=False):
    event(
        c,
        actor,
        r["id"],
        r["approval"],
        "rejected" if status == "action_rejected" else "expired",
        reason=reason,
        outcome="rejected" if status == "action_rejected" else "failed",
    )
    if allow_cleanup and cleanup.schedule(c, r, status, reason, actor):
        return
    c.execute(
        """UPDATE runs SET status=%s,error=%s,finished_at=clock_timestamp(),lease=NULL,
        history='[]',approval=%s WHERE id=%s""",
        (status, reason, Jsonb(r["approval"]), r["id"]),
    )


def escalate(c, r, actor, automatic):
    g = r["approval"]
    until = (r["approval_until"] if automatic else r["instant"]) + timedelta(
        minutes=g["rule"]["final_minutes"]
    )
    if until <= r["instant"]:
        stop(c, r, "Both review windows expired.", allow_cleanup=True)
        return
    g["stage"] = 2
    c.execute(
        "UPDATE runs SET approval=%s,approval_until=%s WHERE id=%s",
        (Jsonb(g), until, r["id"]),
    )
    event(
        c,
        actor,
        r["id"],
        g,
        "escalated",
        automatic=automatic,
        until=until.isoformat(),
        outcome="requested",
    )


def expire(c):
    for r in c.execute("""SELECT *,clock_timestamp() AS instant FROM runs
        WHERE status IN ('awaiting_approval','queued') AND approval IS NOT NULL
        AND approval_until<=clock_timestamp() ORDER BY approval_until LIMIT 100 FOR UPDATE SKIP LOCKED""").fetchall():
        g = r["approval"]
        if (
            r["status"] == "awaiting_approval"
            and "approved_by" not in g
            and g["stage"] == 1
            and g["rule"]["on_timeout"] == "escalate"
        ):
            event(c, "system", r["id"], g, "expired", outcome="failed")
            escalate(c, r, "system", True)
        elif r["status"] == "awaiting_approval" and "approved_by" not in g:
            stop(c, r, "Approval expired before dispatch.", allow_cleanup=True)
        else:
            stop(c, r, "Approval expired before dispatch.")


def decide(rid, data, u):
    with pool.connection() as c:
        r = one(c, "SELECT * FROM runs WHERE id=%s FOR UPDATE", rid)
        g = r["approval"]
        if (
            r["status"] != "awaiting_approval"
            or not r["lease"] or "approved_by" in g
            or g["rule"]["mode"] != "continue"
            or g["stage"] != data.stage
            or g["fingerprint"] != data.fingerprint
        ):
            raise HTTPException(409, "This request has changed or closed")
        keys = identities(c, r["workspace_id"], u["id"])
        if data.decision not in rights(g, keys):
            raise HTTPException(403, "Assignment and review access required")
        if not current_context(c, r):
            raise HTTPException(409, "Context changed. Cancel and prepare a new run.")
        r["instant"] = one(c, "SELECT clock_timestamp() AS t")["t"]
        if r["instant"] >= r["approval_until"] or r["instant"] >= r["expires"]:
            raise HTTPException(410, "Review window closed")
        actor = u["username"]
        if data.decision == "escalate":
            escalate(c, r, actor, False)
        elif data.decision == "reject":
            if not data.reason:
                raise HTTPException(422, "Enter a rejection reason")
            stop(c, r, data.reason, actor, "action_rejected", allow_cleanup=True)
        else:
            if g["remaining"] < 1:
                raise HTTPException(409, "Execution budget exhausted")
            g["approved_by"] = u["id"]
            g["approver"] = actor
            event(c, actor, rid, g, "approved", outcome="approved")
            # Keep the desktop reserved until the original lease acknowledges the decision.
            c.execute("UPDATE runs SET approval=%s WHERE id=%s", (Jsonb(g), rid))
        return one(c, "SELECT id,status FROM runs WHERE id=%s", rid)


def resume(c, rid, aid, lease):
    r = c.execute(
        """SELECT *,floor(extract(epoch from deadline-clock_timestamp()))::int AS cleanup_seconds
           FROM runs WHERE id=%s AND agent_id=%s AND lease=%s AND expires>clock_timestamp()
           AND (status='awaiting_approval' OR (status='running' AND step_token=%s
                AND approval#>>'{cleanup,state}'='pending')) FOR UPDATE""",
        (rid, aid, lease, cleanup.TOKEN),
    ).fetchone()
    if not r:
        return {"status": "stopped"}
    if r["status"] == "running":
        return cleanup.resume(c, r, aid, current_context(c, r))
    g = r["approval"]
    if not (uid := g.get("approved_by")):
        return {"status": "waiting"}
    if (
        controls.simulation_only
        or g["rule"]["mode"] != "continue"
        or not current_context(c, r)
        or "approve" not in rights(g, identities(c, r["workspace_id"], uid))
    ):
        stop(c, r, "Approval context or permissions changed.")
        return {"status": "stopped"}
    seconds = g["remaining"]
    if seconds < 1:
        stop(c, r, "Execution budget exhausted before continuation.")
        return {"status": "stopped"}
    if not c.execute(
        """UPDATE runs SET result='',status='running',action_cursor=0,
           deadline=clock_timestamp()+%s*interval '1 second'
           WHERE id=%s AND expires>clock_timestamp() AND approval_until>clock_timestamp()""",
        (seconds, rid),
    ).rowcount:
        stop(c, r, "Approval expired before continuation.")
        return {"status": "stopped"}
    event(c, f"agent:{aid}", rid, g, "consumed")
    return {"status": "running", "timeout": seconds}


_REQUEST = """id,workflow_id,actor,approval_until,approval->'rule'->>'action' AS action,
    (approval->>'stage')::int AS stage,
    approval->'rule'->(CASE WHEN approval->>'stage'='1' THEN 'reviewers' ELSE 'recipients' END) AS reviewers"""


def inbox(c, u):
    if "content" not in u["permissions"]:
        return {}
    keys = identities(c, u["workspace_id"], u["id"])
    rows = (
        c.execute(
            f"""SELECT {_REQUEST}
        FROM runs WHERE status='awaiting_approval' AND approval_until>clock_timestamp()
        AND expires>clock_timestamp() AND NOT (approval ? 'approved_by')
        AND ((approval->'rule'->(CASE WHEN approval->>'stage'='1' THEN 'reviewers' ELSE 'recipients' END)) ?| %s::text[]
         OR (approval->>'stage'='1' AND approval->'rule'->'escalators' ?| %s::text[]))
        ORDER BY approval_until,id LIMIT 100""",
            (list(keys), list(keys)),
        ).fetchall()
        if keys
        else []
    )
    mine = c.execute(
        f"""SELECT {_REQUEST} FROM runs WHERE status='awaiting_approval'
        AND approval_until>clock_timestamp() AND approval->>'requester'=%s
        AND expires>clock_timestamp() AND NOT (approval ? 'approved_by')
        ORDER BY approval_until,id LIMIT 100""",
        (str(u["id"]),),
    ).fetchall()
    recent = c.execute(
        """SELECT id,workflow_id,status,finished_at FROM runs
        WHERE approval IS NOT NULL AND finished_at IS NOT NULL AND approval->>'requester'=%s
        AND (status<>'action_rejected' OR approval->'rule'->>'notify'='true')
        ORDER BY finished_at DESC,id DESC LIMIT 10""",
        (str(u["id"]),),
    ).fetchall()
    notices = c.execute(
        """SELECT id,workflow_id,finished_at FROM runs WHERE status='action_rejected'
      AND approval->'rule'->>'notify'='true' AND approval->>'requester'=%s
      ORDER BY id DESC LIMIT 10""",
        (str(u["id"]),),
    ).fetchall()
    return dict(
        action_requests=rows, my_requests=mine, recent_requests=recent,
        approval_keys=sorted(keys), rejection_notices=notices,
    )
