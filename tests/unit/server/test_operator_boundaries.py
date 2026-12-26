"""Operator recovery paths using fake transactions and no external network."""

import os
import runpy
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from server import maintenance, migrate, operations
from server.webhooks import service


class OperatorBoundaries(unittest.TestCase):
    def test_expired_session_is_audited_for_its_owner(self):
        with (
            patch.object(maintenance.pool, "connection") as connection,
            patch.object(maintenance, "interrupt"),
            patch.object(maintenance, "expire"),
            patch("server.workspaces.service.reconcile"),
            patch.object(maintenance, "audit") as audit,
        ):
            c = connection.return_value.__enter__.return_value
            c.execute.side_effect = lambda sql, *args: (
                [dict(user_id=8)] if "DELETE FROM sessions" in sql else []
            )
            maintenance.cleanup()
            audit.assert_called_once_with(c, "system", "session.expired", 8)

    def test_migration_must_read_saved_connections_before_success(self):
        with (
            patch.dict(
                os.environ,
                HOOK_MASTER="m" * 32,
                POSTGRES_PASSWORD="sample",
                APP_DB_PASSWORD="d" * 32,
            ),
            patch.object(migrate.psycopg, "connect") as connect,
            patch.object(migrate, "initialize"),
            patch.object(migrate, "cipher") as box,
            patch.object(migrate, "audit") as audit,
        ):
            c = connect.return_value.__enter__.return_value
            c.execute.return_value.fetchall.return_value = []
            box.return_value.decrypt.side_effect = ValueError("old key")
            for connections, feeds in [
                ((b"existing", None), []),
                ((None, b"existing"), []),
                ((None, None), [(b"existing",)]),
            ]:
                box.return_value.decrypt.reset_mock()
                c.execute.return_value.fetchone.side_effect = [(1,), (1,), connections]
                c.execute.return_value.__iter__.return_value = feeds
                with self.assertRaisesRegex(ValueError, "old key"):
                    migrate.migrate()
                box.return_value.decrypt.assert_called_once_with(b"existing")
                audit.assert_not_called()

    def test_migration_entrypoint_redacts_database_error(self):
        with (
            patch.dict(sys.modules),
            patch.dict(os.environ, HOOK_MASTER="m" * 32, POSTGRES_PASSWORD="fixture"),
            patch.object(migrate.psycopg, "connect", side_effect=OSError("private")),
            patch("relaydesk_diagnostics.start"),
            patch("relaydesk_diagnostics.event") as log,
            self.assertRaises(SystemExit) as caught,
        ):
            sys.modules.pop("server.migrate", None)
            runpy.run_module("server.migrate", run_name="__main__")
        self.assertNotIn("private", str(caught.exception))
        self.assertEqual(log.call_args.args, ("MIGRATION_FAILED", "FATAL"))

    def test_operator_dispatch_and_redaction_preview(self):
        with (
            patch.object(operations, "pool") as pool,
            patch.object(operations, "disable") as disable,
            patch.object(operations, "redact", return_value=3) as redact,
            patch.object(operations, "metrics", return_value={"queued": 2}),
            patch("builtins.print") as output,
        ):
            c = pool.connection.return_value.__enter__.return_value
            for args in [
                ["disable", "example", "subject"],
                ["redact", "7"],
                ["redact", "7", "--apply"],
                ["metrics"],
            ]:
                with patch("sys.argv", ["operations", *args]):
                    operations.main()
            disable.assert_called_once_with(c, "example", "subject")
            redact.assert_any_call(c, 7, False)
            redact.assert_any_call(c, 7, True)
            output.assert_called_with("relaydesk_queued 2")

    def test_webhook_key_and_signed_invalid_payload(self):
        import hmac

        body = b'{"input":" "}'
        request = SimpleNamespace(headers={}, state=SimpleNamespace(raw=body))
        with (
            patch.object(service.pool, "connection") as connect,
            patch.object(service, "enqueue") as enqueue,
        ):
            with self.assertRaises(HTTPException) as missing:
                service.inbound(2, request)
            self.assertEqual(missing.exception.status_code, 400)
            connect.assert_not_called()
            stamp = "1700000000"
            request.headers = {
                "Idempotency-Key": "sample",
                "X-Relaydesk-Timestamp": stamp,
                "X-Relaydesk-Signature": hmac.digest(
                    b"fixture", b"1700000000.sample." + body, "sha256"
                ).hex(),
            }
            with (
                patch.object(
                    service, "one", return_value=dict(salt="salt", workspace_id=1)
                ),
                patch.object(service, "signing_secret", return_value="fixture"),
                patch.object(service.time, "time", return_value=int(stamp)),
                self.assertRaises(HTTPException) as invalid,
            ):
                service.inbound(2, request)
            self.assertEqual(invalid.exception.status_code, 422)
            enqueue.assert_not_called()
