"""Uses the real API, queue and session DB, with only external providers mocked."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from server import mail, sso, triggers
from server.db import pool
from server.main import app

HEADERS = {"X-Relaydesk": "1"}


def query(sql):
    with pool.connection() as c:
        return c.execute(sql).fetchall()


class ExternalFlows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("TEST_PROJECT", "").startswith("relaydesk-test-"):
            raise RuntimeError("Only run in a disposable integration stack")
        pool.open(wait=True)
        cls.addClassCleanup(pool.close)

    def setUp(self):
        self.admin = TestClient(app, headers=HEADERS)
        self.addCleanup(self.admin.close)
        self.assertEqual(
            self.admin.post(
                "/api/login",
                json={
                    "username": "admin",
                    "password": os.environ["BOOTSTRAP_PASSWORD"],
                },
            ).status_code,
            200,
        )

    def test_sso(self):
        issuer = "https://issuer.example"
        config = {
            "SSO_ISSUER": issuer,
            "SSO_CLIENT_ID": "client",
            "SSO_CLIENT_SECRET": "example-only",
            "SSO_REDIRECT_URI": "http://localhost:8787/api/sso/callback",
        }
        browser = TestClient(
            app,
            base_url="http://localhost:8787",
            follow_redirects=False,
            headers=HEADERS,
        )
        self.addCleanup(browser.close)

        def start():
            response = browser.get("/api/sso/start")
            self.assertEqual(response.status_code, 303)
            params = parse_qs(urlsplit(response.headers["location"]).query)
            self.assertEqual(params["code_challenge_method"], ["S256"])
            return "/api/sso/callback?code=example&state=" + params["state"][0]

        with (
            patch.dict(os.environ, config),
            patch.object(
                sso,
                "_discover",
                return_value={"authorization_endpoint": issuer + "/authorize"},
            ),
            patch.object(
                sso,
                "_redeem",
                return_value={
                    "iss": issuer,
                    "sub": "42",
                    "preferred_username": "admin",
                },
            ),
        ):
            self.assertTrue(browser.get("/api/sso/config").json()["enabled"])
            callback = start()
            self.assertIn(
                "sso_error",
                self.admin.get(callback, follow_redirects=False).headers["location"],
            )
            self.assertEqual(browser.get(callback).headers["location"], "/")
            me = browser.get("/api/me").json()
            self.assertTrue(me["sso"])
            self.assertEqual(me["role"], "viewer")
            self.assertNotEqual(me["username"], "admin")
            self.assertIn("sso_error", browser.get(callback).headers["location"])
            self.assertEqual(
                browser.post(
                    "/api/password",
                    json={"current": "x", "password": "testing-password"},
                ).status_code,
                403,
            )
            self.assertEqual(
                browser.post(
                    "/api/workflows/1/schedule", json={"enabled": False}
                ).status_code,
                403,
            )
            self.assertEqual(
                browser.post(
                    "/api/workflows/1/email", json={"enabled": False}
                ).status_code,
                403,
            )
            for enabled in (True, False):
                self.assertEqual(
                    self.admin.patch(
                        "/api/users/" + str(me["id"]),
                        json={"enabled": enabled, "role": "operator"},
                    ).status_code,
                    200,
                )
                self.assertEqual(browser.get("/api/me").status_code, 401)
                result = browser.get(start())
                if enabled:
                    self.assertEqual(browser.get("/api/me").json()["role"], "operator")
                else:
                    self.assertIn("sso_error", result.headers["location"])
                    self.assertEqual(browser.get("/api/me").status_code, 401)

    def test_inbox(self):
        flow = "/api/workflows/1"
        self.assertEqual(
            self.admin.patch(flow, json={"enabled": True}).status_code, 200
        )
        config = {
            "MAIL_PROVIDER": "imap",
            "MAIL_IMAP_HOST": "imap.example",
            "MAIL_IMAP_USERNAME": "demo",
            "MAIL_IMAP_PASSWORD": "secret",
        }
        rule = dict(
            enabled=True,
            sender="Allowed@example.com",
            subject="invoice",
            input_mode="subject",
            input="",
        )
        self.assertEqual(self.admin.post(flow + "/email", json=rule).status_code, 409)

        def due():
            query("UPDATE mail_feed SET next_at=now() RETURNING mailbox")

        with patch.dict(os.environ, config), patch.object(mail, "fetch") as fetch:
            fetch.return_value = ([], {"next": 1})
            triggers.poll_mail()
            fetch.assert_called_once_with(None)
            self.assertEqual(
                self.admin.post(flow + "/email", json=rule).status_code, 200
            )
            now = datetime.now(timezone.utc)
            message = dict(
                id="id1",
                received=now,
                sender="allowed@example.com",
                subject="INVOICE 42",
            )
            fetch.return_value = (
                [
                    message,
                    message,
                    dict(message, id="id2", received=now - timedelta(hours=1)),
                    dict(message, id="id3", sender="other@example.com"),
                    dict(message, id="id4", subject="Other"),
                ],
                {"next": 2},
            )
            due()
            with ThreadPoolExecutor(4) as threads:
                list(threads.map(lambda _: triggers.poll_mail(), range(4)))
            self.assertEqual(fetch.call_count, 2)
            due()
            triggers.poll_mail()
            self.assertEqual(
                query("SELECT input FROM runs WHERE source='email'"),
                [{"input": "INVOICE 42"}],
            )
            due()
            fetch.side_effect = mail.MailError("Provider unavailable")
            triggers.poll_mail()
            self.assertEqual(
                self.admin.get("/api/state").json()["mail_error"],
                "Provider unavailable",
            )
            self.assertEqual(
                query("SELECT cursor FROM mail_feed")[0]["cursor"], {"next": 2}
            )
            fetch.side_effect = None
            fixed = dict(rule, input_mode="fixed", input="approved query")
            self.assertEqual(
                self.admin.post(flow + "/email", json=fixed).status_code, 200
            )
            fetch.return_value = (
                [dict(message, id="id5", received=datetime.now(timezone.utc))],
                {"next": 3},
            )
            due()
            triggers.poll_mail()
            self.assertEqual(
                query("SELECT input FROM runs WHERE source='email' ORDER BY id DESC")[
                    0
                ]["input"],
                "approved query",
            )
            self.assertIsNone(self.admin.get("/api/state").json()["mail_error"])
            self.enterContext(patch.dict(os.environ, {}))
            os.environ["MAIL_ACCOUNTS"] = (
                '[{"PROVIDER":"imap","IMAP_HOST":"imap.example",'
                '"IMAP_USERNAME":"second","IMAP_PASSWORD":"private-value"}]'
            )
            fetch.return_value = ([], {"next": 10})
            triggers.poll_mail()
            state = self.admin.get("/api/state").json()
            self.assertNotIn("private-value", str(state))
            first, second = state["mailboxes"]
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(
                self.admin.post(
                    flow + "/email", json=dict(rule, mailbox="unknown")
                ).status_code,
                409,
            )
            saved = self.admin.post(
                flow + "/email", json=dict(rule, mailbox=second["id"])
            )
            self.assertEqual(saved.json()["mailbox"], second["id"])
            due()
            fetch.side_effect = lambda cursor: (
                [
                    dict(
                        message,
                        id="same",
                        subject=f"invoice {cursor['next']}",
                        received=datetime.now(timezone.utc),
                    )
                ],
                {"next": cursor["next"] + 1},
            )
            triggers.poll_mail()
            self.assertEqual(
                query("SELECT input FROM runs WHERE input LIKE 'invoice %'"),
                [{"input": "invoice 10"}],
            )
            self.assertEqual(len(query("SELECT DISTINCT cursor FROM mail_feed")), 2)
            self.assertEqual(
                self.admin.post(flow + "/email", json={"enabled": False}).status_code,
                200,
            )

            # Remove a workflow with real history and all three automatic triggers.
            self.admin.patch(flow, json={"enabled": False}).raise_for_status()
            self.admin.post(flow + "/email", json=rule).raise_for_status()
            self.admin.post(
                flow + "/schedule",
                json=dict(
                    enabled=True, cron="0 9 * * *", timezone="UTC", input="daily"
                ),
            ).raise_for_status()
            self.admin.post(
                flow + "/webhook", json={"enabled": True}
            ).raise_for_status()
            previous = query("SELECT id FROM runs WHERE workflow_id=1 ORDER BY id")
            self.admin.request("DELETE", flow, json={}).raise_for_status()
            self.assertTrue(previous)
            self.assertEqual(
                previous, query("SELECT id FROM runs WHERE workflow_id=1 ORDER BY id")
            )
            self.assertFalse(
                query("SELECT 1 FROM workflows WHERE id=1 AND salt IS NOT NULL")
            )
            for table in ("pool", "schedules", "email_rules"):
                self.assertFalse(query(f"SELECT 1 FROM {table} WHERE workflow_id=1"))
