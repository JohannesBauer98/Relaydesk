"""Offline inbox adapter contract and failure tests."""

import os
import ssl
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import httpx

from server.integrations import mail

GRAPH = {
    "MAIL_PROVIDER": "graph",
    "MAIL_GRAPH_CLIENT_ID": "12345678-0000-0000-0000-123456789012",
    "MAIL_GRAPH_TENANT_ID": "12345678-4321-0000-0000-123456789012",
    "MAIL_GRAPH_CLIENT_SECRET": "sample-secret",
    "MAIL_GRAPH_MAILBOX": "test@example.com",
}
IMAP = {
    "MAIL_PROVIDER": "imap",
    "MAIL_IMAP_HOST": "imap.example.com",
    "MAIL_IMAP_USERNAME": "demo",
    "MAIL_IMAP_PASSWORD": "sample-password",
}
TOKEN = {"access_token": "sample-token", "expires_in": 3600}
DELTA = "https://graph.microsoft.com/v1.0/users/test%40example.com/mailFolders('ABC')/messages/delta?$deltatoken=opaque%3D"
NEXT = DELTA.replace("$deltatoken", "$skiptoken")
CURSOR = {"since": "2026-01-01T10:00:00Z", "link": NEXT}
MESSAGE = {
    "id": "XYZ",
    "receivedDateTime": "2026-01-01T13:00:00+02:00",
    "from": {"emailAddress": {"address": "Sales@EXAMPLE.org"}},
    "subject": "Hello",
}


class MailAdapters(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(mail, "_access", ("", 0.0, "")))

    def graph(self):
        os.environ.update(GRAPH)
        client = self.enterContext(
            patch.object(mail.httpx, "Client")
        ).return_value.__enter__.return_value
        client.post.return_value = httpx.Response(200, json=TOKEN)
        return client

    def imap(self):
        os.environ.update(IMAP)
        mock = self.enterContext(patch.object(mail.imaplib, "IMAP4_SSL"))
        connection = mock.return_value.__enter__.return_value
        connection.select.return_value = ("OK", [b"0"])
        connection.response.side_effect = lambda name: (
            name,
            [b"100" if name == "UIDVALIDITY" else b"250"],
        )
        return mock, connection

    def test_configuration_and_identity(self):
        self.assertIsNone(mail.provider())
        with self.assertRaises(mail.MailError):
            mail.fetch(None)
        os.environ.update(GRAPH)
        source = mail.identity()
        self.assertTrue(source)
        os.environ["MAIL_GRAPH_CLIENT_SECRET"] = "changed"
        self.assertEqual(source, mail.identity())
        os.environ["MAIL_GRAPH_MAILBOX"] = "other@example.org"
        self.assertNotEqual(source, mail.identity())
        os.environ["MAIL_GRAPH_TENANT_ID"] = "../path"
        self.assertIsNone(mail.provider())
        os.environ.update(IMAP)
        self.assertEqual(mail.provider(), "imap")
        os.environ["MAIL_IMAP_PORT"] = "99999"
        self.assertIsNone(mail.provider())

    def test_graph_baseline_empty_continuation_and_token_cache(self):
        client = self.graph()
        before = datetime.now(UTC)
        client.get.side_effect = [
            httpx.Response(
                200,
                json={
                    "@odata.nextLink": NEXT,
                    "value": [dict(MESSAGE, receivedDateTime="2000-01-01T00:00:00Z")],
                },
            ),
            httpx.Response(200, json={"@odata.deltaLink": DELTA, "value": []}),
        ]
        rows, page = mail.fetch(None)
        self.assertFalse(rows)
        self.assertGreaterEqual(datetime.fromisoformat(page["since"]), before)
        self.assertTrue(page["more"])
        url = client.get.call_args.args[0]
        self.assertEqual(url.params["changeType"], "created")
        self.assertEqual(url.params["$select"], "id,from,subject,receivedDateTime")
        self.assertTrue(url.params["$filter"].startswith("receivedDateTime ge "))
        self.assertEqual(url.params["$top"], str(mail.PAGE_SIZE))
        self.assertIn("ImmutableId", client.get.call_args.kwargs["headers"]["Prefer"])
        self.assertEqual(
            client.post.call_args.kwargs["data"]["scope"],
            "https://graph.microsoft.com/.default",
        )
        rows, more = mail.fetch(page)
        self.assertFalse(more["more"])
        self.assertEqual(more["link"], DELTA)
        self.assertEqual(client.get.call_args.args[0], NEXT)
        client.post.assert_called_once()

    def test_graph_message_order_and_tombstones(self):
        client = self.graph()
        client.get.return_value = httpx.Response(
            200,
            json={
                "@odata.deltaLink": DELTA,
                "value": [
                    MESSAGE,
                    {"@removed": {"reason": "deleted"}, "id": "Y"},
                    {"id": "X", "isRead": True},
                    dict(MESSAGE, id="prior", receivedDateTime="2026-01-01T09:00:00Z"),
                    dict(MESSAGE, id="first", receivedDateTime="2026-01-01T10:15:00Z"),
                ],
            },
        )
        rows, _ = mail.fetch(CURSOR)
        self.assertEqual([m["id"] for m in rows], ["first", "XYZ"])
        self.assertEqual(rows[1]["sender"], "sales@example.org")
        self.assertEqual(rows[1]["received"], datetime(2026, 1, 1, 11, tzinfo=UTC))

    def test_graph_refuses_foreign_continuations_and_redacts_errors(self):
        client = self.graph()
        for unsafe in (
            "http://graph.microsoft.com",
            "https://graph.microsoft.com@other.example.org",
            "https://graph.microsoft.com.example.org",
            "https://graph.microsoft.com:444",
        ):
            with self.assertRaises(mail.MailError):
                mail.fetch(dict(CURSOR, link=NEXT.replace(mail.GRAPH, unsafe)))
        client.get.assert_not_called()
        client.get.return_value = httpx.Response(
            200, json={"value": [], "@odata.nextLink": "https://other.example.org"}
        )
        with self.assertRaises(mail.MailError):
            mail.fetch(CURSOR)
        for code in (302, 400, 401, 403, 410, 429, 503):
            client.get.return_value = httpx.Response(
                code, text="sensitive", headers={"Retry-After": "120"}
            )
            with self.assertRaises(mail.MailError) as raised:
                mail.fetch(CURSOR)
            self.assertNotIn("sensitive", str(raised.exception))
            self.assertEqual(
                raised.exception.retry_after, 120 if code in (429, 503) else 60
            )

    def test_imap_baseline_then_bounded_peek(self):
        mock, c = self.imap()
        rows, page = mail.fetch(None)
        self.assertEqual(rows, [])
        c.uid.assert_not_called()
        self.assertEqual(page, {"validity": 100, "next": 250, "more": False})
        c.select.assert_called_once_with("INBOX", readonly=True)
        ctx = mock.call_args.kwargs["ssl_context"]
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        c.uid.return_value = (
            "OK",
            [
                (
                    b'1 (UID 16 INTERNALDATE " 1-Feb-2026 10:00:00 +0100" BODY[HEADER.FIELDS (FROM SUBJECT)] {70}',
                    b"From: Sender <Test@example.org>\r\nSubject: =?utf-8?b?R3LDvMOfZQ==?=\r\n\r\n",
                ),
                b")",
                (
                    b"2 (BODY[HEADER.FIELDS (FROM SUBJECT)] {58}",
                    b"From: a@example.org, b@example.org\r\nSubject: Several\r\n\r\n",
                ),
                b' UID 18 INTERNALDATE " 1-Feb-2026 11:00:00 +0100")',
            ],
        )
        rows, page = mail.fetch({"validity": 100, "next": 15})
        c.uid.assert_called_once_with(
            "FETCH",
            "15:114",
            "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])",
        )
        self.assertEqual(page, {"validity": 100, "next": 115, "more": True})
        self.assertEqual(
            rows[0],
            {
                "id": "100:16",
                "sender": "test@example.org",
                "subject": "Grüße",
                "received": datetime(2026, 2, 1, 9, tzinfo=UTC),
            },
        )
        self.assertFalse(rows[1]["sender"])

    def test_imap_rejects_resets_and_protocol_errors(self):
        _, c = self.imap()
        with self.assertRaises(mail.MailError):
            mail.fetch({"validity": 101, "next": 2})
        c.uid.assert_not_called()
        c.login.side_effect = mail.imaplib.IMAP4.error("private information")
        with self.assertRaises(mail.MailError) as raised:
            mail.fetch(None)
        self.assertNotIn("private information", str(raised.exception))
