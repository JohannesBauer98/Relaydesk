from fastapi import APIRouter, Depends, Request

from server import power, triggers
from server.agents import downloads
from server.auth import COOKIE, member
from server.core.audit import audit
from server.core.database import AGENT, FLOW, RUN, USER, digest, pool
from server.integrations import sso
from server.integrations.openai import settings as openai_settings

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
    return digest(f"{user['id']}:{user['role']}:{row['skills']}:{row['runs']}")


@router.get("/state")
def state(
    request: Request,
    include_audit: bool = True,
    since: str | None = None,
    u=Depends(member),
):
    with pool.connection() as c:
        privileged = u["role"] == "admin"
        # Console refreshes every five seconds. Record one access per session window.
        if c.execute(
            """UPDATE sessions SET state_read=now() WHERE digest=%s
               AND (state_read IS NULL OR state_read < now()-interval '15 minutes')""",
            (digest(request.cookies.get(COOKIE, "")),),
        ).rowcount:
            audit(c, u["username"], "access.state", "console", role=u["role"])
        app_fields = (
            ",apps_reported_at,approved_apps,desktop_readiness" if privileged else ""
        )
        history = {}
        if since is not None:
            history.update(me=u, revision=history_revision(c, u))
        if since is None or since != history["revision"]:
            history.update(
                skills=c.execute("SELECT * FROM skills ORDER BY id").fetchall(),
                runs=c.execute(
                    f"""SELECT {RUN},latest.last_event,latest.last_event_id FROM runs
                    LEFT JOIN LATERAL (SELECT action AS last_event,id AS last_event_id
                      FROM audit WHERE run_id=runs.id ORDER BY id DESC LIMIT 1) latest ON true
                    ORDER BY runs.id DESC LIMIT 100"""
                ).fetchall(),
            )
        return dict(
            **history,
            agent_packages=downloads.available() if privileged else [],
            users=c.execute(f"SELECT {USER} FROM users ORDER BY id").fetchall()
            if privileged
            else [],
            agents=c.execute(
                f"SELECT {AGENT}{app_fields} FROM agents WHERE NOT deleted ORDER BY id"
            ).fetchall(),
            workflows=c.execute(
                f"SELECT {FLOW} FROM workflows WHERE deleted_at IS NULL ORDER BY id"
            ).fetchall(),
            pending=c.execute(
                f"SELECT {RUN} FROM runs WHERE status='pending' ORDER BY id LIMIT 100"
            ).fetchall(),
            audit=c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100").fetchall()
            if privileged and include_audit
            else [],
            **openai_settings.summary(c, privileged),
            sso_enabled=sso.enabled(),
            **power.state(c, privileged),
            **triggers.mail_status(c),
        )
