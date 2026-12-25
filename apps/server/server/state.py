from fastapi import APIRouter, Depends, Request

from server import power, triggers
from server.agents import downloads
from server.agents.release import VERSION, compatible
from server.auth import COOKIE, member
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import AGENT, FLOW, RUN, USER, digest, pool
from server.integrations import sso
from server.integrations.openai import settings as openai_settings
from server.runs import approvals
from server.workspaces import service as workspaces

router = APIRouter()


def history_revision(c, user):
    # Compare row versions without reading large inputs, results or plans.
    # An event can arrive without a run update (including after cancellation).
    row = c.execute("""
        SELECT
          (SELECT string_agg(id || ':' || xmin::text, ',' ORDER BY id) FROM skills) AS skills,
          (SELECT string_agg(r.id || ':' || r.version || ':' ||
             coalesce((SELECT max(id) FROM audit WHERE run_id=r.id),0), ',' ORDER BY r.id)
           FROM (SELECT id,xmin::text AS version FROM runs ORDER BY id DESC LIMIT 100) r) AS runs
    """).fetchone()
    return digest(
        f"{user['workspace_id']}:{user['id']}:{user['permissions']}:{row['skills']}:{row['runs']}"
    )


@router.get("/state")
def state(
    request: Request,
    include_audit: bool = True,
    since: str | None = None,
    u=Depends(member),
):
    with pool.connection() as c:
        privileged = u["role"] == "admin"
        org = u["org_admin"]
        content = "content" in u["permissions"]
        fields = (
            RUN
            if content
            else "id,workflow_id,workflow_version,agent_id,source,status,created_at,started_at,finished_at"
        )
        skills = "*" if privileged else "id,name,kind,xmin::text AS version"
        flows = (
            FLOW
            if privileged
            else """id,name,enabled,skill_id,require_approval,timeout,max_steps,loop_detection,
            ARRAY(SELECT agent_id FROM pool WHERE workflow_id=workflows.id) AS agent_ids,
            (SELECT max(created_at) FROM runs WHERE workflow_id=workflows.id) AS last_run"""
        )
        # Only return IDs for blocked assignments. Members need no app paths.
        flows += """, CASE WHEN workflows.app_paths IS NULL THEN ARRAY[]::integer[]
            ELSE ARRAY(
                SELECT a.id FROM pool p JOIN agents a ON a.id=p.agent_id
                WHERE p.workflow_id=workflows.id AND NOT coalesce(
                    workflows.app_paths ? a.platform AND (
                        (a.poll_mode='desktop' AND a.path_filter) OR
                        (a.poll_mode='managed' AND
                         (workflows.app_paths -> a.platform) <@ a.approved_apps)
                    ), false)
                ORDER BY a.id
            ) END AS restricted_agent_ids"""
        # Console refreshes every five seconds. Record one access per session window.
        if c.execute(
            """UPDATE sessions SET state_read=now() WHERE digest=%s
               AND (state_read IS NULL OR state_read < now()-interval '15 minutes')""",
            (digest(request.cookies.get(COOKIE, "")),),
        ).rowcount:
            audit(c, u["username"], "access.state", "console", role=u["role"])
        # Only expose an aggregate availability label outside the admin role.
        availability = """CASE
            WHEN poll_mode='managed' AND approved_apps='[]' THEN 'no_apps'
            WHEN readiness IN ('locked','unavailable','app_missing') THEN readiness
            WHEN poll_mode='managed' THEN desktop_readiness
            WHEN readiness IS NULL AND EXISTS (
                SELECT FROM power WHERE power.agent_id=agents.id
            ) THEN 'unavailable'
            ELSE readiness END AS availability"""
        app_fields = (
            ",apps_reported_at,approved_apps,desktop_readiness,path_filter" if privileged else ""
        )
        history = {}
        if since is not None:
            history.update(me=u, revision=history_revision(c, u))
        if since is None or since != history["revision"]:
            history.update(
                skills=c.execute(f"SELECT {skills} FROM skills ORDER BY id").fetchall(),
                runs=c.execute(
                    f"""SELECT {fields},latest.last_event,latest.last_event_id FROM runs
                    LEFT JOIN LATERAL (SELECT action AS last_event,id AS last_event_id
                      FROM audit WHERE run_id=runs.id ORDER BY id DESC LIMIT 1) latest ON true
                    ORDER BY runs.id DESC LIMIT 100"""
                ).fetchall(),
            )
        return dict(
            **history,
            **approvals.inbox(c, u),
            approval_directory=approvals.directory(c, u["workspace_id"])
            if privileged
            else [],
            workspaces=workspaces.directory(c, u),
            access=workspaces.overview(c, u["workspace_id"]) if privileged else None,
            agent_packages=downloads.available() if privileged else [],
            idle_minutes=controls.idle_minutes,
            users=c.execute(f"""SELECT {USER},totp IS NOT NULL AS mfa,directory_blocked,
                username=ANY(%s::text[]) AND NOT sso AS emergency FROM users ORDER BY id""",
                (controls.emergency_admins,)).fetchall()
            if org
            else [],
            server_version=VERSION,
            agents=[
                dict(row, compatible=compatible(row["agent_version"]))
                for row in c.execute(
                    f"SELECT {AGENT}{app_fields},agent_version,{availability} FROM agents WHERE NOT deleted ORDER BY id"
                ).fetchall()
            ],
            workflows=c.execute(
                f"SELECT {flows} FROM workflows WHERE deleted_at IS NULL ORDER BY id"
            ).fetchall(),
            pending=c.execute(
                f"SELECT {fields} FROM runs WHERE status='pending' ORDER BY id LIMIT 100"
            ).fetchall(),
            audit=c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100").fetchall()
            if privileged and include_audit
            else [],
            **openai_settings.summary(c, u["workspace_id"], privileged),
            sso_enabled=sso.enabled(c),
            **power.state(c, privileged),
            **(
                triggers.mail_status(c, org)
                if privileged and u["workspace_id"] == 1
                else {
                    "mailboxes": [],
                    "mail_provider": None,
                    "mail_error": None,
                    "mail_checked_at": None,
                }
            ),
        )
