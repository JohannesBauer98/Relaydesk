"""Run with schema-owner credentials in the short-lived Compose migration job."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from .openai_settings import initialize
from .db import audit, hasher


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
        c.execute(Path(__file__).with_name("schema.sql").read_text())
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
        initialize(c)
        for name in ("sso.sql", "triggers.sql", "power.sql"):
            c.execute(Path(__file__).with_name(name).read_text())
        if not c.execute("SELECT id FROM users LIMIT 1").fetchone():
            password = os.environ["BOOTSTRAP_PASSWORD"]
            if len(password) < 12:
                raise RuntimeError("Missing bootstrap password")
            c.execute(
                "INSERT INTO users(username,password_hash,role) VALUES('admin',%s,'admin')",
                (hasher.hash(password),),
            )
            audit(c, "system", "bootstrap", "admin")
        audit(c, "system", "schema.applied", "database")


if __name__ == "__main__":
    migrate()
