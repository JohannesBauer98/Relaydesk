from .core.audit import audit
from .runs.approvals import expire
from .core.database import pool
from .runs.lifecycle import interrupt


def cleanup():
    with pool.connection() as c:
        interrupt(
            c,
            "status='running' AND (expires<=now() OR deadline<=now())",
            (),
            "Lease expired. Check the target before rerunning.",
        )
        from .workspaces.service import reconcile

        reconcile(c, "system")
        expire(c)
        c.execute("DELETE FROM sso_logins WHERE expires<now()")
        for row in c.execute(
            "DELETE FROM sessions WHERE expires<now() RETURNING user_id"
        ):
            audit(c, "system", "session.expired", row["user_id"])
        for row in c.execute("""UPDATE agents SET connected=false WHERE connected AND
            (last_seen IS NULL OR last_seen <= now()-interval '30 seconds') RETURNING id"""):
            audit(c, "system", "agent.disconnected", row["id"])
        c.execute("DELETE FROM login_limits WHERE since<now()-interval '5 minutes'")
