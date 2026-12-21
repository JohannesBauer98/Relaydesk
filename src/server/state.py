from fastapi import APIRouter, Depends, Request

from server import power, triggers
from server.auth import COOKIE, member
from server.core.audit import audit
from server.core.database import AGENT, FLOW, RUN, USER, digest, pool
from server.integrations import sso
from server.integrations.openai import settings as openai_settings

router = APIRouter()


@router.get("/state")
def state(request: Request, include_audit: bool = True, u=Depends(member)):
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
            ",desktop_apps,approved_apps,desktop_readiness,manual_apps"
            if privileged
            else ""
        )
        return dict(
            users=c.execute(f"SELECT {USER} FROM users ORDER BY id").fetchall()
            if privileged
            else [],
            agents=c.execute(
                f"SELECT {AGENT}{app_fields} FROM agents WHERE NOT deleted ORDER BY id"
            ).fetchall(),
            skills=c.execute("SELECT * FROM skills ORDER BY id").fetchall(),
            workflows=c.execute(
                f"SELECT {FLOW} FROM workflows WHERE deleted_at IS NULL ORDER BY id"
            ).fetchall(),
            runs=c.execute(
                f"""SELECT {RUN},latest.last_event,latest.last_event_id FROM runs
                LEFT JOIN LATERAL (SELECT action AS last_event,id AS last_event_id
                  FROM audit WHERE run_id=runs.id ORDER BY id DESC LIMIT 1) latest ON true
                ORDER BY runs.id DESC LIMIT 100"""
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
