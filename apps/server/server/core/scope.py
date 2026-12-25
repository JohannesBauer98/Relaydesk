"""Revalidate the same principal and grant set in each console transaction."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from fastapi import HTTPException
from psycopg_pool import ConnectionPool

from server.core.audit import committed_run_events
from server.core.controls import controls

current = ContextVar("console_scope", default=None)


def set_workspace(c, wid, org=False):
    c.execute(
        "SELECT set_config('relaydesk.workspace',%s,true),set_config('relaydesk.org',%s,true)",
        (str(wid), "yes" if org else "no"),
    )


@dataclass
class Scope:
    session: str
    workspace: int | None
    exclusive: bool = False
    actor: str | None = None
    user: dict | None = None

    def apply(self, c):
        # Access mutations take the exclusive lock before reading current grants.
        if self.exclusive:
            c.execute("SELECT pg_advisory_xact_lock(481233)")
        else:
            c.execute("SELECT pg_advisory_xact_lock_shared(481233)")
        row = c.execute(
            """SELECT u.id,u.username,u.role,u.enabled,u.sso,u.role='admin' AS org_admin
               FROM users u JOIN sessions s ON s.user_id=u.id
               WHERE u.enabled AND s.digest=%s AND s.expires>now()
                 AND (%s=0 OR s.last_active>now()-%s*interval '1 minute')""",
            (self.session, controls.idle_minutes, controls.idle_minutes),
        ).fetchone()
        if not row or (controls.sso_only and not row["sso"]):
            raise HTTPException(401, "Sign in required")
        self.actor = row["username"]
        if self.workspace is not None:
            set_workspace(c, self.workspace, row["org_admin"])
            access = c.execute(
                "SELECT permissions FROM workspace_access WHERE workspace_id=%s AND user_id=%s",
                (self.workspace, row["id"]),
            ).fetchone()
            if not access:
                raise HTTPException(403, "Workspace access required")
            rights = access["permissions"]
            role = next(
                (
                    name
                    for key, name in (
                        ("admin", "admin"),
                        ("run", "operator"),
                        ("review", "reviewer"),
                        ("audit", "auditor"),
                    )
                    if key in rights
                ),
                "viewer",
            )
            row.update(workspace_id=self.workspace, role=role, permissions=rights)
        if self.user is not None and row != self.user:
            raise HTTPException(403, "Access changed. Refresh the console.")
        self.user = row


class ScopedPool(ConnectionPool):
    @contextmanager
    def connection(self, *args, history=False, **kwargs):
        with committed_run_events(), super().connection(*args, **kwargs) as c:
            scope = current.get()
            if history:
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            # Match migrate.py's exclusive lock before touching any schema objects.
            c.execute("SELECT pg_advisory_xact_lock_shared(481231)")
            if scope:
                scope.apply(c)
            yield c
