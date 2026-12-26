"""Failure and restart boundaries with synthetic records only."""

import csv
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from fastapi import HTTPException

from server import events, migrate, operations
from server.agents.validation import validate_paths
from server.core import factors
from server.power import scheduler
from server.runs import limits
from server.skills import export
from server.triggers import inbox, schedules
from server.webhooks import service


class RecoveryTests(unittest.TestCase):
    def test_partial_migration_never_reports_success(self):
        env = dict(
            HOOK_MASTER="h" * 32,
            POSTGRES_PASSWORD="sample",
            APP_DB_PASSWORD="d" * 32,
            BOOTSTRAP_PASSWORD="sample-value",
        )
        for key in ["HOOK_MASTER", "APP_DB_PASSWORD", "BOOTSTRAP_PASSWORD"]:
            with (
                self.subTest(key=key),
                patch.dict(os.environ, {**env, key: "short"}),
                patch.object(migrate.psycopg, "connect") as connect,
                patch.object(migrate, "audit") as audit,
            ):
                db = connect.return_value
                db.__enter__.return_value.execute.return_value.fetchone.return_value = (
                    None
                )
                with self.assertRaises(RuntimeError):
                    migrate.migrate()
                audit.assert_not_called()
                if key == "HOOK_MASTER":
                    connect.assert_not_called()
                else:
                    self.assertIs(db.__exit__.call_args.args[0], RuntimeError)

    def test_invalid_retention_and_missing_identity(self):
        c = Mock()
        with self.assertRaises(SystemExit):
            operations.redact(c, 0, True)
        c.execute.assert_not_called()
        c.execute.return_value.fetchone.return_value = None
        with patch.object(operations, "audit") as audit, self.assertRaises(SystemExit):
            operations.disable(c, "example", "missing")
        audit.assert_not_called()
        self.assertEqual(c.execute.call_count, 2)

    def test_export_access_committed_before_broken_pipe(self):
        access, export_db = MagicMock(), MagicMock()
        cursor = (
            export_db.__enter__.return_value.cursor.return_value.__enter__.return_value
        )
        cursor.__iter__.return_value = [dict(line="{}")]
        with (
            patch.object(
                operations.pool, "connection", side_effect=[access, export_db]
            ),
            patch.object(operations, "audit") as audit,
            patch("builtins.print", side_effect=BrokenPipeError),
            self.assertRaises(BrokenPipeError),
        ):
            operations.export_snapshot()
        audit.assert_called_once_with(
            access.__enter__.return_value,
            "system",
            "audit.export",
            "snapshot",
            outcome="requested",
        )
        access.__exit__.assert_called_once_with(None, None, None)
        self.assertIs(export_db.__exit__.call_args.args[0], BrokenPipeError)

    def test_skill_rebuild_preserves_previous_file_until_replacement(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(export, "ROOT", Path(temp)),
        ):
            row = dict(id=1, name="Example", description="", instructions="old")
            export.write_skill(row)
            export.write_skill(dict(row, id=2))
            folder = Path(temp) / "skill-1"
            keep = Path(temp) / "skill-2" / "notes"
            keep.write_text("local")
            row["instructions"] = "new"
            with (
                patch.object(Path, "replace", side_effect=OSError),
                self.assertRaises(OSError),
            ):
                export.write_skill(row)
            self.assertEqual(list(folder.iterdir()), [folder / "SKILL.md"])
            self.assertTrue((folder / "SKILL.md").read_text().endswith("old\n"))
            c = Mock()
            c.execute.return_value.fetchall.return_value = [row]
            export.rebuild(c)
            self.assertTrue((folder / "SKILL.md").read_text().endswith("new\n"))
            self.assertEqual(list(keep.parent.iterdir()), [keep])

    def test_csv_quotes_formula_prefixes_after_whitespace(self):
        fields = [" =1", "\t+2", "-3", "@sample", "München,\nBerlin"]
        data = events.csv_export([dict(enumerate(fields))])
        header, row = csv.reader(io.StringIO(data))
        self.assertEqual(len(header), len(fields))
        self.assertEqual(row, ["'" + f for f in fields[:-1]] + fields[-1:])

    def test_approved_paths_must_match_each_platform(self):
        paths = {
            "windows": [r"C:\Tools\Desk.exe"],
            "linux": ["/bin/tool"],
            "macos": ["/Applications/Desk.app"],
        }
        validate_paths(paths, set(paths))
        validate_paths(None, {"linux"})
        for platform, entries in [
            ("windows", [r"C:\Tools\Desk.exe", r"c:\tools\DESK.EXE"]),
            ("windows", [r"C:\Tools.\Desk.exe"]),
            ("linux", ["/bin/../tool"]),
            ("macos", ["/Applications/Desk"]),
            ("linux", ["/bin//tool"]),
            ("linux", ["relative"]),
            ("linux", ["/bin/ tool"]),
        ]:
            with (
                self.subTest(entries=entries),
                self.assertRaises(HTTPException) as error,
            ):
                validate_paths({platform: entries}, {platform})
            self.assertEqual(error.exception.status_code, 422)
        with self.assertRaises(HTTPException):
            validate_paths(paths, {"linux"})

    def test_authenticator_rejects_reuse_and_consumes_newer_counter(self):
        c = Mock()
        row = dict(id=5, totp=b"fixture", last_counter=7, recovery_codes=[])
        with patch.object(factors, "counter", side_effect=[None, 6, 7, 8]):
            for _ in range(3):
                self.assertFalse(factors.consume(c, row, "000000"))
            c.execute.assert_not_called()
            self.assertTrue(factors.consume(c, row, "000000"))
            self.assertEqual(c.execute.call_args.args[1], (8, 5))

    def test_queue_retry_and_budget_boundary(self):
        c = Mock()
        fetch = c.execute.return_value.fetchone
        with patch.object(limits.controls, "queue_limit", 1):
            fetch.side_effect = [dict(id=3), None, dict(n=1), dict(n=0)]
            limits.admit(c, 1, 2, "duplicate")
            with self.assertRaises(HTTPException) as error:
                limits.admit(c, 1, 2, "new")
            self.assertEqual(error.exception.status_code, 429)
            limits.admit(c, 1, 2, None)
        with (
            patch.object(limits.controls, "decision_cents", 10),
            patch.object(limits, "audit") as audit,
        ):
            fetch.side_effect = [dict(budget=100, spent=90), dict(budget=100, spent=91)]
            self.assertTrue(limits.reserve(c, 4, 2))
            self.assertFalse(limits.reserve(c, 5, 2))
            audit.assert_called_once_with(c, "system", "run.reserved", 4, cents=10)

    def test_lost_power_ownership(self):
        row = dict(
            phase="waiting",
            fingerprint="known",
            owned_since=9,
            run_id=7,
            command="c",
            enabled=True,
            expired=False,
            queued=True,
            status="running",
            agent_id=3,
        )
        target = SimpleNamespace(status="off", fingerprint="known")
        c = Mock()
        with patch.object(scheduler, "event") as event:
            for changes, device, expected in [
                (dict(enabled=False), target, (None, "off", None, None, None, 3)),
                ({}, None, ("failed", "unknown", None, None, None, 3)),
                ({}, target, ("waiting", "off", 7, "c", None, 3)),
            ]:
                scheduler.reconcile(c, dict(row, **changes), device, {})
                self.assertEqual(c.execute.call_args.args[1], expected)
            event.assert_called_once_with(c, row, "target_unavailable", "failed")

    def test_expired_webhook_does_not_open_database(self):
        headers = {"Idempotency-Key": "example", "X-Relaydesk-Signature": "a" * 64}
        with (
            patch.object(service.time, "time", return_value=1700000000),
            patch.object(service.pool, "connection") as connect,
        ):
            for stamp in ("1699999699", "1700000301", "invalid"):
                headers["X-Relaydesk-Timestamp"] = stamp
                with self.assertRaises(HTTPException) as error:
                    service.inbound(1, SimpleNamespace(headers=headers))
                self.assertEqual(error.exception.status_code, 401)
            connect.assert_not_called()

    def test_schedule_rechecks_after_lock_and_advances_on_refusal(self):
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        with (
            patch.object(schedules.pool, "connection") as connection,
            patch.object(
                schedules, "enqueue", side_effect=HTTPException(429, "full")
            ) as submit,
            patch.object(schedules, "audit") as audit,
        ):
            c = connection.return_value.__enter__.return_value
            c.execute.return_value.fetchall.return_value = [
                dict(workflow_id=i, instant=now) for i in [1, 2]
            ]
            c.execute.return_value.fetchone.side_effect = [
                None,
                dict(
                    next_at=now - timedelta(hours=2),
                    cron="* * * * *",
                    timezone="UTC",
                    input="sample",
                ),
            ]
            schedules.dispatch_schedules()
            submit.assert_called_once()
            audit.assert_called_once_with(
                c, "system", "schedule.skipped", 2, reason="full"
            )
            self.assertEqual(
                c.execute.call_args.args[1], (now + timedelta(minutes=1), "full", 2)
            )

    def test_inbox_skips_oversize_and_recovers_after_refusal(self):
        c = Mock()
        c.execute.return_value.fetchall.return_value = [
            dict(
                workflow_id=7,
                sender="a@example.test",
                subject="",
                input_mode="subject",
                armed_at=5,
            )
        ]
        messages = [
            dict(sender=" A@example.test ", received=5, subject=value, id=str(i))
            for i, value in enumerate(["x" * 2001, "busy", " new\x00  item "])
        ]
        with (
            patch.object(inbox, "audit") as audit,
            patch.object(inbox, "enqueue") as submit,
        ):
            submit.side_effect = [HTTPException(409, "paused"), None]
            inbox.deliver(c, "box", messages)
            self.assertEqual(audit.call_count, 2)
            self.assertEqual(submit.call_count, 2)
            self.assertEqual(submit.call_args.args[2].input, "new item")
            self.assertEqual(c.execute.call_args.args[1], (None, 7))

    def test_restore_refuses_current_retired_and_incompatible_definitions(self):
        from server.workflows import versions

        request = SimpleNamespace(expected_version=3, reason="Review")
        c = MagicMock()
        with (
            patch.object(versions, "latest", return_value=3),
            patch.object(versions, "one") as lookup,
        ):
            for version, kind, message in [
                (3, "computer", "earlier"),
                (2, "retired", "Retired"),
                (1, "computer", "compatibility"),
            ]:
                lookup.return_value = dict(definition=dict(kind=kind))
                with self.assertRaises(HTTPException) as error:
                    versions.restore_data(c, 9, version, request)
                self.assertEqual(error.exception.status_code, 409)
                self.assertIn(message, error.exception.detail)
            self.assertEqual(lookup.call_count, 2)

    def test_mail_rule_requires_default_workspace_ready_mailbox_and_exact_sender(self):
        from server.triggers import routes

        user = dict(workspace_id=1, username="admin")
        data = routes.Email(enabled=True, sender="a@example.test", input_mode="fixed")
        with (
            patch.object(routes.pool, "connection") as connect,
            patch.object(routes, "locked_workflow"),
            patch.object(routes.mail_settings, "load") as settings,
            patch.object(routes.mail_settings, "workflow_connection", return_value=(None, None)),
            patch.object(routes, "audit") as audit,
        ):
            with self.assertRaises(HTTPException) as denied:
                routes.email(9, data, dict(user, workspace_id=2))
            self.assertEqual(denied.exception.status_code, 403)
            connect.assert_not_called()
            settings.side_effect = routes.mail.MailError("unavailable")
            with self.assertRaises(HTTPException) as failure:
                routes.email(9, data, user)
            self.assertEqual(failure.exception.status_code, 409)
            settings.side_effect = None
            settings.return_value = (1, "box", {"box": {}})
            result = connect.return_value.__enter__.return_value.execute.return_value
            result.fetchone.return_value = None
            with self.assertRaises(HTTPException) as pending:
                routes.email(9, data, user)
            self.assertEqual(pending.exception.status_code, 409)
            result.fetchone.return_value = {"ready": True}
            for sender in ("a@example.test,b@example.test", "a@example.test"):
                with self.assertRaises(HTTPException) as invalid:
                    routes.email(9, data.model_copy(update={"sender": sender}), user)
                self.assertEqual(invalid.exception.status_code, 422)
            audit.assert_not_called()
