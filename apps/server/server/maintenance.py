from server.core.controls import controls

from .core.audit import audit
from .core.database import pool
from .runs.approvals import expire
from .runs.previews import discard_closed
from .runs.lifecycle import interrupt


def cleanup():
    with pool.connection() as c:
        interrupt(
            c,
            "status='running' AND (expires<=now() OR deadline<=now())",
            (),
            "Lease expired. Check the target before rerunning.",
        )
        interrupt(
            c,
            "status='awaiting_approval' AND (lease IS NULL OR expires IS NULL OR expires<=now())",
            (),
            "Desktop disconnected while awaiting approval. Start a new run.",
            status="cancelled",
        )
        if controls.queue_seconds:
            interrupt(
                c,
                "status='queued' AND approval IS NULL AND created_at<=now()-%s*interval '1 second'",
                (controls.queue_seconds,),
                "Queue deadline exceeded",
                status="cancelled",
            )
        from .workspaces.service import reconcile

        reconcile(c, "system")
        expire(c)
        discard_closed(c)
        c.execute("DELETE FROM sso_logins WHERE expires<now()")
        for row in c.execute(
            """UPDATE sessions SET enrollment=NULL,enroll_until=NULL WHERE enroll_until<=now()
               RETURNING user_id"""
        ):
            audit(c, "system", "mfa.enrollment_expired", row["user_id"])
        for row in c.execute(
            """UPDATE users SET reset_digest=NULL,reset_until=NULL WHERE reset_until<=now()
               RETURNING id"""
        ):
            audit(c, "system", "password.reset_expired", row["id"])
        for row in c.execute(
            """DELETE FROM sessions WHERE expires<=now() OR
            (%s>0 AND last_active<=now()-%s*interval '1 minute') RETURNING user_id""",
            (controls.idle_minutes, controls.idle_minutes),
        ):
            audit(c, "system", "session.expired", row["user_id"])
        for row in c.execute("""UPDATE agents SET connected=false WHERE connected AND
            (last_seen IS NULL OR last_seen <= now()-interval '30 seconds') RETURNING id"""):
            audit(c, "system", "agent.disconnected", row["id"])
        c.execute("DELETE FROM login_limits WHERE since<now()-interval '5 minutes'")
