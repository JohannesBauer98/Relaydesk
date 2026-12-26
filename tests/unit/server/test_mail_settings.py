import json
import os
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException

from server.integrations import mail, mail_settings
from server.triggers import mail_status
from tests.unit.server.test_mail import GRAPH, IMAP


class MailSettings(unittest.TestCase):
    def test_workspace_mail_status_isolates_unreadable_feed_and_hides_credentials(self):
        key = Fernet.generate_key()
        settings = dict(IMAP, LABEL="Reports")
        saved = Fernet(key).encrypt(json.dumps(settings).encode())
        c = Mock()
        c.execute.return_value = [
            dict(mailbox="broken", workflow_id=3, encrypted_connection=b"invalid"),
            dict(mailbox="reports", workflow_id=4, encrypted_connection=saved),
        ]
        with (
            patch.dict(os.environ, OPENAI_STORAGE_KEY=key.decode()),
            patch.object(mail_settings, "load", return_value=(1, "", {})),
        ):
            status = mail_status(c, org=False, visible=True)
        self.assertEqual(status["mail_error"], "Restore the original storage key.")
        self.assertEqual(status["mailboxes"], [
            dict(id="reports", workflow_id=4, label="Reports", provider="imap")
        ])

    def test_workflow_admin_cannot_set_provider_credentials(self):
        c = Mock()
        c.execute.return_value.fetchone.return_value = None
        with self.assertRaises(HTTPException) as denied:
            mail_settings.workflow_connection(c, 9, Mock(), {"org_admin": False})
        self.assertEqual(denied.exception.status_code, 403)

    def test_graph_rotation_and_identity(self):
        with mail.account(GRAPH):
            original = mail.identity()
            settings = GRAPH
            fields = mail_settings.public_fields(settings)
            self.assertNotIn("sample-secret", str(fields))
            fields.update(label="Support", provider="graph")
            data = mail_settings.Graph(**fields, secret="rotated")
            key, saved = mail_settings.prepare(data, settings)
            self.assertEqual(key, original)
            self.assertEqual(saved["GRAPH_CLIENT_SECRET"], "rotated")
            data.graph_client_id = "invalid"
            with self.assertRaises(HTTPException):
                mail_settings.prepare(data, settings)

    def test_environment_is_ignored(self):
        env = {"MAIL_" + k: v for k, v in IMAP.items()}
        env["MAIL_ACCOUNTS"] = "invalid"
        with (
            patch.dict(os.environ, env),
            patch.object(
                mail_settings,
                "one",
                return_value=dict(revision=0, encrypted_accounts=None),
            ),
        ):
            self.assertIsNone(mail.provider())
            self.assertEqual(mail_settings.load(None), (0, "", {}))

    def test_imap_secret_is_bound_to_endpoint(self):
        data = mail_settings.Imap(
            label="Inbox",
            provider="imap",
            imap_host="imap.example.com",
            imap_username="demo",
            secret="fixture",
        )
        key, saved = mail_settings.prepare(data, None)
        data.secret = None
        self.assertEqual(mail_settings.prepare(data, saved), (key, saved))
        data.imap_port = "994"
        with self.assertRaises(HTTPException):
            mail_settings.prepare(data, saved)
