"""Private operator commands. Run inside the control plane, never via HTTP."""

import argparse
import time
from pathlib import Path

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import pool
from server.workspaces.service import protect_admins, reconcile


def disable(c, issuer, subject):
    c.execute("SELECT pg_advisory_xact_lock(481233)")
    user = c.execute(
        """UPDATE users SET enabled=false WHERE sso AND sso_issuer=%s AND sso_subject=%s
           RETURNING id,username""",
        (issuer, subject),
    ).fetchone()
    if not user:
        raise SystemExit("Unknown OIDC identity")
    c.execute("DELETE FROM sessions WHERE user_id=%s", (user["id"],))
    protect_admins(c)
    reconcile(c, "system")
    audit(c, "system", "user.offboarded", user["username"], user_id=user["id"])


def metrics(c):
    values = c.execute("""SELECT
        (SELECT count(*) FROM agents WHERE enabled AND NOT deleted AND NOT connected) AS offline_agents,
        (SELECT count(*) FROM power WHERE phase IN ('failed','timeout')) AS power_attention,
        (SELECT count(*) FROM schedules s JOIN workflows w ON w.id=s.workflow_id
         WHERE w.enabled AND s.next_at<now()-interval '1 minute') AS overdue_schedules,
        (SELECT count(*) FROM workspaces w WHERE monthly_budget IS NOT NULL AND
           (SELECT coalesce(sum((details#>>'{estimated_cost_usd,input}')::numeric+
                   (details#>>'{estimated_cost_usd,output}')::numeric),0) FROM audit
            WHERE workspace_id=w.id AND created_at>=date_trunc('month',now(),'UTC')) >= monthly_budget*0.8)
           AS budget_warning,
        count(*) FILTER (WHERE status='queued') AS queued,
        coalesce(max(extract(epoch FROM now()-created_at)) FILTER (WHERE status='queued'),0)::bigint AS oldest_seconds,
        count(*) FILTER (WHERE status='running') AS running,
        count(*) FILTER (WHERE status='awaiting_approval' AND approval_until<now()+interval '5 minutes') AS approvals_due,
        count(*) FILTER (WHERE status='uncertain' AND finished_at>now()-interval '15 minutes') AS uncertain_15m
        FROM runs WHERE status IN ('queued','running','awaiting_approval','uncertain')""").fetchone()
    values["reviews_due"] = c.execute(
        """SELECT count(*) AS n FROM identity_grants
        LEFT JOIN grant_reviews USING(grant_key)
        WHERE reviewed IS NULL OR reviewed<=now()-%s*interval '1 day'""",
        (controls.review_days,),
    ).fetchone()["n"]
    values["emergency_unavailable"] = c.execute(
        """SELECT count(*) AS n FROM unnest(%s::text[]) names(name)
        WHERE NOT EXISTS(SELECT FROM users WHERE username=name AND enabled AND NOT sso
        AND role='admin' AND totp IS NOT NULL AND (SELECT enabled FROM mfa_settings))""",
        (controls.emergency_admins,),
    ).fetchone()["n"]
    values["directory_errors_15m"] = c.execute("""SELECT count(*) AS n FROM audit
        WHERE target='/api/identity/directory' AND outcome='failed'
        AND created_at>now()-interval '15 minutes'""").fetchone()["n"]
    for action in (
        "emergency.login",
        "emergency.failed",
        "emergency.changed",
        "schedule.skipped",
        "email.skipped",
        "mail.failed",
        "run.model_failed",
    ):
        values[action.replace(".", "_") + "_15m"] = c.execute(
            "SELECT count(*) AS n FROM audit WHERE action=%s AND created_at>now()-interval '15 minutes'",
            (action,),
        ).fetchone()["n"]
    for task in ("cleanup", "expire", "dispatch_schedules", "poll_mail"):
        try:
            age = int(time.time() - Path("/tmp/relaydesk-" + task).stat().st_mtime)
        except FileNotFoundError:
            age = -1
        values[task + "_age_seconds"] = age
    return values


def redact(c, days, apply):
    if days < 1:
        raise SystemExit("Specify a positive retention period")
    rows = c.execute(
        """SELECT id FROM runs WHERE finished_at < now()-%s*interval '1 day'
           AND status IN ('approved','rejected','succeeded','failed','cancelled')
           AND (input<>'' OR result<>'' OR error<>'' OR approval IS NOT NULL)
           ORDER BY id LIMIT 500 FOR UPDATE SKIP LOCKED""",
        (days,),
    ).fetchall()
    if apply:
        for row in rows:
            c.execute(
                """UPDATE runs SET input='',result='',error='',approval=NULL,history='[]',
                       preparation_hash=NULL WHERE id=%s""",
                (row["id"],),
            )
            audit(c, "system", "run.redacted", row["id"], days=days)
    return len(rows)


def export_snapshot():
    # Commit access before the first byte leaves the process. A broken pipe
    # rolls back the cursor transaction but must not erase the access record.
    with pool.connection() as c:
        audit(c, "system", "audit.export", "snapshot", outcome="requested")
    with pool.connection() as c, c.cursor(name="export") as cursor:
        cursor.execute("SELECT row_to_json(a)::text AS line FROM audit a ORDER BY id")
        for row in cursor:
            print(row["line"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("metrics")
    commands.add_parser("export")
    identity = commands.add_parser("disable")
    identity.add_argument("issuer")
    identity.add_argument("subject")
    retention = commands.add_parser("redact")
    retention.add_argument("days", type=int)
    retention.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with pool:
        if args.command == "export":
            return export_snapshot()
        with pool.connection() as c:
            if args.command == "disable":
                disable(c, args.issuer, args.subject)
            elif args.command == "redact":
                print(redact(c, args.days, args.apply))
            else:  # The remaining required subcommand is metrics.
                for key, value in metrics(c).items():
                    print(f"relaydesk_{key} {value}")


if __name__ == "__main__":
    main()
