"""Simulate provider failures and concurrent settings changes offline."""

import os
import unittest
from unittest.mock import Mock, patch

import httpx
from cryptography.fernet import InvalidToken
from fastapi import HTTPException

from server.integrations import mail, mail_settings, sso
from server.integrations.openai import actions, client, settings, validation
from server.integrations.openai.errors import ModelError
from server.triggers import inbox


class ProviderFailures(unittest.TestCase):
    def test_storage_key_loss(self):
        for module, row, read, exception in [
            (
                mail_settings,
                dict(encrypted_accounts=b"sample"),
                lambda: mail_settings.load(Mock()),
                mail.MailError,
            ),
            (
                sso,
                dict(mode="custom", encrypted=b"sample"),
                lambda: sso.read_settings(Mock()),
                HTTPException,
            ),
            (
                settings,
                dict(encrypted_key=b"sample"),
                lambda: settings.credentials(Mock(), 1),
                HTTPException,
            ),
        ]:
            with (
                self.subTest(module=module),
                patch.object(module, "one", return_value=row),
                patch.object(module, "cipher") as box,
            ):
                box.return_value.decrypt.side_effect = InvalidToken()
                with self.assertRaises(exception) as error:
                    read()
                if exception is HTTPException:
                    self.assertEqual(error.exception.status_code, 503)

    def test_invalid_legacy_settings_stop_before_writes(self):
        c = Mock()
        with patch.dict(os.environ, OPENAI_STORAGE_KEY="", OPENAI_MODEL="bad name"):
            with self.assertRaisesRegex(RuntimeError, "runtime.env"):
                settings.initialize(c)
            with self.assertRaisesRegex(RuntimeError, "legacy"):
                settings.import_legacy(c, Mock())
        c.execute.assert_not_called()

    @patch.object(settings.httpx, "get")
    def test_models_stop_at_duplicate_or_tenth_cursor(self, get):
        with self.assertRaises(HTTPException) as error:
            settings.list_models(settings.ModelLookup(api_key="short"))
        self.assertEqual(error.exception.status_code, 422)
        get.assert_not_called()
        for cursors in [["same", "same"], list(map(str, range(10)))]:
            get.reset_mock()
            get.return_value.json.side_effect = [
                dict(data=[], has_more=True, last_id=item) for item in cursors
            ]
            with self.assertRaises(HTTPException) as error:
                settings.list_models(settings.ModelLookup(api_key="example-only-key"))
            self.assertEqual(error.exception.status_code, 502)
            self.assertEqual(get.call_count, len(cursors))

    @patch.object(settings.httpx, "get")
    def test_model_identity_and_revision_are_rechecked(self, get):
        get.return_value.json.return_value = {"id": "other"}
        with self.assertRaises(HTTPException) as error:
            settings.verify("example", "sample")
        self.assertEqual(error.exception.status_code, 502)
        get.return_value.json.return_value = {"id": "example"}
        with (
            patch.object(settings.pool, "connection") as connection,
            patch.object(
                settings, "credentials", return_value=("old", "example-only-key", 2)
            ),
            patch.object(settings, "fingerprint"),
            patch.object(settings, "audit") as audit,
        ):
            connection.return_value.__enter__.return_value.execute.return_value.rowcount = 0
            with self.assertRaises(HTTPException) as conflict:
                settings.update(
                    settings.Settings(model="example", revision=2), dict(workspace_id=1)
                )
            self.assertEqual(conflict.exception.status_code, 409)
            audit.assert_not_called()

    @patch.object(client.httpx, "post")
    def test_provider_errors_and_nonstandard_tier(self, post):
        request = httpx.Request("POST", "https://example.test")
        post.side_effect = [
            httpx.Response(503, text="private", request=request),
            httpx.Response(200, text="private", request=request),
            httpx.Response(200, json=[], request=request),
            httpx.Response(
                200,
                json=dict(service_tier="priority", usage=dict(input_tokens=2)),
                request=request,
            ),
        ]
        for _ in range(2):
            with self.assertRaises(ModelError) as error:
                client._send("fixture", {}, {})
            self.assertNotIn("private", str(error.exception))
        self.assertEqual(client._send("fixture", {}, {}), [])
        with patch.object(client, "_estimate_cost") as estimate:
            metadata = {}
            client._send("fixture", {}, metadata)
            self.assertEqual(metadata["input_tokens"], 2)
            estimate.assert_not_called()

    def test_decision_shape_and_history_identifiers(self):
        self.assertFalse(actions._allowed(dict(type="scroll", x=0, y=0), 2, 2))
        with self.assertRaises(ModelError):
            validation._dimensions(None)
        with self.assertRaises(ModelError):
            validation._decision(dict(status="completed", output=[None]), 2, 2)
        item = dict(
            type="computer_call",
            status="completed",
            actions=[dict(type="wait")],
            id="record",
        )
        body = dict(status="completed", output=[item])
        with self.assertRaisesRegex(ModelError, "identifier"):
            validation._validate(body, 2, 2, [], False)
        item["call_id"] = "call"
        _, history = validation._validate(body, 2, 2, [], False)
        self.assertEqual((history[0]["id"], history[0]["call_id"]), ("record", "call"))

    def test_invalid_provider_and_cursor_fields(self):
        identifier = "12345678-9abc-4def-8123-456789abcdef"
        graph = dict(
            PROVIDER="graph", GRAPH_CLIENT_ID=identifier, GRAPH_TENANT_ID=identifier
        )
        for config in [
            graph,
            dict(graph, GRAPH_CLIENT_ID="{" + identifier + "}"),
            dict(PROVIDER="imap", IMAP_HOST="host"),
        ]:
            with mail.account(config):
                self.assertIsNone(mail.provider())
                self.assertEqual(mail.identity(), "")
        for value in [None, "line\nbreak", "ü"]:
            with self.assertRaises(mail.MailError):
                mail._checked_link(value)
        with self.assertRaises(mail.MailError):
            mail._timestamp("2026-01-03T00:00:00")

    @patch.object(mail.imaplib, "IMAP4_SSL")
    def test_imap_refusals_and_malformed_results(self, connect):
        imap = connect.return_value.__enter__.return_value
        cursor = dict(validity=1, next=2)
        imap.select.return_value = ("NO", [])
        with self.assertRaisesRegex(mail.MailError, "read-only"):
            mail._imap(cursor)
        imap.select.return_value = ("OK", [])
        imap.response.return_value = ("UIDVALIDITY", [None])
        with self.assertRaisesRegex(mail.MailError, "UIDVALIDITY"):
            mail._imap(cursor)
        imap.response.side_effect = [("UIDVALIDITY", [b"1"]), ("UIDNEXT", [b"3"])] * 3
        imap.uid.return_value = ("NO", [])
        with self.assertRaisesRegex(mail.MailError, "fetch failed"):
            mail._imap(cursor)
        stamp = b' INTERNALDATE "01-Jan-2026 12:00:00 +0000"'
        imap.uid.return_value = ("OK", [(b"UID 3" + stamp, b"")])
        with self.assertRaisesRegex(mail.MailError, "Unexpected IMAP UID"):
            mail._imap(cursor)
        imap.uid.return_value = ("OK", [(b"UID 2" + stamp, b"")])
        with patch.object(mail, "BytesHeaderParser") as parser:
            parser.return_value.parsebytes.return_value.get_all.side_effect = (
                ValueError()
            )
            messages, page = mail._imap(cursor)
            self.assertEqual(messages, [])
            self.assertEqual(page["next"], 3)

    def test_mail_configuration_and_public_summary(self):
        bad = mail_settings.Imap(
            label=" ", provider="imap", imap_host="host", imap_username="reader"
        )
        with self.assertRaises(HTTPException):
            mail_settings.prepare(bad, None)
        change = mail_settings.MailChange(revision=1, connection=None)
        with (
            patch.object(mail_settings.pool, "connection"),
            patch.object(mail_settings, "load") as load,
        ):
            load.side_effect = mail.MailError("unavailable")
            self.assertEqual(inbox.mail_status(Mock(), visible=True)["mail_error"], "unavailable")
            with self.assertRaises(HTTPException) as error:
                mail_settings.update_mail(change)
            self.assertEqual(error.exception.status_code, 409)
            load.side_effect = None
            load.return_value = (1, "", {})
            with self.assertRaises(HTTPException) as error:
                mail_settings.update_mail(change)
            self.assertEqual(error.exception.status_code, 422)
            box = dict(
                PROVIDER="imap",
                IMAP_HOST="host",
                IMAP_USERNAME="reader",
                IMAP_PASSWORD="fixture",
            )
            load.return_value = (2, "inbox", {"new": box, "inbox": box})
            c = Mock()
            c.execute.return_value = [dict(mailbox="inbox", workflow_id=None, checked_at="today", error="offline")]
            public = inbox.mail_status(c, visible=True)
            c.execute.assert_called_once()
            self.assertEqual(public["mail_checked_at"], "today")
            self.assertEqual(public["mail_error"], "offline")
            self.assertEqual([b["id"] for b in public["mailboxes"]], ["new", "inbox"])
            self.assertIsNone(public["mailboxes"][0]["checked_at"])
            self.assertNotIn("mail_revision", public)
            self.assertNotIn("connection", public["mailboxes"][0])
            self.assertNotIn("fixture", repr(public))
            load.reset_mock()
            c.reset_mock()
            hidden = inbox.mail_status(c, org=True, visible=False)
            load.assert_not_called()
            self.assertEqual(hidden["mailboxes"], [])
            self.assertNotIn("mail_revision", hidden)
            c.execute.assert_not_called()
            c.execute.return_value = []
            load.return_value = (3, "", {})
            self.assertEqual(inbox.mail_status(c, org=True, visible=True)["mail_revision"], 3)
            c.execute.assert_called_once()

    def test_stale_mail_revision_and_repeated_failure(self):
        with (
            patch.object(inbox.pool, "connection") as connection,
            patch.object(mail, "fetch", side_effect=OSError),
            patch.object(inbox, "audit") as audit,
        ):
            result = connection.return_value.__enter__.return_value.execute.return_value
            result.fetchone.side_effect = [
                dict(revision=2),
                dict(revision=2),
                dict(cursor=None, error="offline"),
            ]
            result.rowcount = 1
            inbox.poll_inbox("example", 1)
            mail.fetch.assert_not_called()
            with self.assertLogs(inbox.logger, level="WARNING"):
                inbox.poll_inbox("example", 2)
            mail.fetch.assert_called_once_with(None)
            audit.assert_not_called()
