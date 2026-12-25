"""Run with schema-owner credentials in the short-lived Compose migration job."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from server.core.audit import audit
from server.core.database import hasher
from server.core.storage import cipher
from server.integrations.openai.settings import initialize


def retire_skills(c):
    # Preserve old skills for history without changing what their triggers run.
    for (wid,) in c.execute("""
        UPDATE workflows w SET enabled=false FROM skills s
        WHERE w.skill_id=s.id AND s.kind<>'computer' AND w.enabled RETURNING w.id
    """).fetchall():
        audit(c, "system", "workflow.disabled", wid, reason="Retired skill")
    for (rid,) in c.execute("""
        UPDATE runs r SET status='cancelled',finished_at=now(),error='Retired skill'
        FROM workflows w JOIN skills s ON w.skill_id=s.id
        WHERE r.workflow_id=w.id AND s.kind<>'computer' AND r.status='queued'
        RETURNING r.id
    """).fetchall():
        audit(c, "system", "run.cancelled", rid, reason="Retired skill")


MIGRATIONS = Path(__file__).with_name("migrations")


def migrate():
    if len(os.environ["HOOK_MASTER"]) < 32:
        raise RuntimeError("Missing webhook master secret")
    with psycopg.connect(
        host="db",
        user="relaydesk",
        dbname="relaydesk",
        password=os.environ["POSTGRES_PASSWORD"],
    ) as c:
        c.execute("SELECT pg_advisory_xact_lock(481231)")
        c.execute((MIGRATIONS / "001_schema.sql").read_text())
        retire_skills(c)
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname='rd_app'").fetchone():
            c.execute("CREATE ROLE rd_app LOGIN")
        password = os.environ["APP_DB_PASSWORD"]
        if len(password) < 32:
            raise RuntimeError("Missing runtime database password")
        c.execute(
            sql.SQL("ALTER ROLE rd_app PASSWORD {}").format(sql.Literal(password))
        )
        c.execute("""
            GRANT SELECT, UPDATE ON openai_settings TO rd_app;
            GRANT USAGE ON SCHEMA public TO rd_app;
            GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO rd_app;
            GRANT SELECT, INSERT ON audit,pool TO rd_app;
            GRANT DELETE ON pool TO rd_app;
            GRANT SELECT, INSERT, UPDATE ON users,agents,workflows,runs TO rd_app;
            GRANT SELECT, INSERT, UPDATE, DELETE ON sessions,login_limits,skills TO rd_app;
        """)
        for name in ("002_sso.sql", "003_triggers.sql", "004_power.sql"):
            c.execute((MIGRATIONS / name).read_text())
        if not c.execute("SELECT id FROM users LIMIT 1").fetchone():
            password = os.environ["BOOTSTRAP_PASSWORD"]
            if len(password) < 12:
                raise RuntimeError("Missing bootstrap password")
            c.execute(
                "INSERT INTO users(username,password_hash,role) VALUES('admin',%s,'admin')",
                (hasher.hash(password),),
            )
            audit(c, "system", "bootstrap", "admin")
        c.execute((MIGRATIONS / "005_workspaces.sql").read_text())
        c.execute((MIGRATIONS / "006_approvals.sql").read_text())
        c.execute((MIGRATIONS / "007_agent_version.sql").read_text())
        c.execute((MIGRATIONS / "008_workflow_limits.sql").read_text())
        c.execute((MIGRATIONS / "009_workspace_openai.sql").read_text())
        initialize(c)
        c.execute((MIGRATIONS / "010_mail_settings.sql").read_text())
        encrypted = c.execute(
            "SELECT encrypted_accounts FROM mail_settings"
        ).fetchone()[0]
        if encrypted:
            cipher().decrypt(encrypted)
        c.execute((MIGRATIONS / "011_sso_settings.sql").read_text())
        c.execute((MIGRATIONS / "012_identity.sql").read_text())
        c.execute((MIGRATIONS / "013_workflow_versions.sql").read_text())
        c.execute((MIGRATIONS / "014_access_windows.sql").read_text())
        audit(c, "system", "schema.applied", "database")


if __name__ == "__main__":
    from relaydesk_diagnostics import event, start

    start("migrate", "migration")
    try:
        migrate()
    except Exception as exc:
        event("MIGRATION_FAILED", "FATAL", exc=exc)
        raise SystemExit("Migration failed. Check local diagnostics.") from None
    event("MIGRATED")
