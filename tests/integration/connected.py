"""Uses the real API, queue and session DB, with only external providers mocked."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from server import triggers
from server.core.database import pool
from server.integrations import mail, sso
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

    def test_run_history(self):
        guest = TestClient(app)
        self.addCleanup(guest.close)
        self.assertEqual(guest.get("/api/runs").status_code, 401)
        ids = query("""
            INSERT INTO runs(workflow_id,actor,source,input,status,created_at)
            SELECT (SELECT min(id) FROM workflows),'History%Tester','manual','private',
                   'failed','2026-02-01T10:00:00Z' FROM generate_series(1,111)
            RETURNING id
        """)
        params = dict(q="history%test", source="manual", status="failed",
                      since="2026-02-01T11:00:00+01:00", page=12)
        def history(**filters):
            response = self.admin.get("/api/runs", params=filters)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        result = history(**params)
        self.assertEqual(result["total"], 111)
        self.assertEqual([r["id"] for r in result["rows"]], [ids[0]["id"]])
        self.assertNotIn("input", result["rows"][0])
        self.assertEqual(history(q="#" + str(ids[0]["id"]))["total"], 1)
        self.assertEqual(history(**params, until="2026-02-01T10:00:00Z")["total"], 0)
        self.assertEqual(history(q="History%Tester", source="email")["total"], 0)
        self.assertEqual(history(q="History%Tester", size=250, sort="id",
                                 direction="asc")["rows"][-1]["id"], ids[-1]["id"])
        for invalid in ("page=0", "size=251", "sort=input", "since=2026-01-01"):
            self.assertEqual(self.admin.get("/api/runs?" + invalid).status_code, 422)

    def test_retired_skill_upgrade(self):
        from psycopg.rows import tuple_row

        from server.migrate import retire_skills

        with pool.connection() as conn, conn.transaction(force_rollback=True):
            with conn.cursor(row_factory=tuple_row) as c:
                c.execute("""
                    INSERT INTO skills(name,kind,instructions)
                    VALUES ('Legacy','google','Old task') RETURNING id
                """)
                sid, = c.fetchone()
                c.execute("""
                    INSERT INTO workflows(name,skill_id,require_approval,timeout)
                    VALUES ('Legacy',%s,true,60) RETURNING id
                """, (sid,))
                wid, = c.fetchone()
                c.execute("""
                    INSERT INTO runs(workflow_id,actor,source,input)
                    VALUES (%s,'admin','manual','example') RETURNING id
                """, (wid,))
                rid, = c.fetchone()
                retire_skills(c)
                retire_skills(c)
                c.execute("SELECT enabled,skill_id FROM workflows WHERE id=%s", (wid,))
                self.assertEqual(c.fetchone(), (False, sid))
                c.execute("SELECT status FROM runs WHERE id=%s", (rid,))
                self.assertEqual(c.fetchone(), ("cancelled",))
                c.execute("SELECT count(*) FROM audit WHERE run_id=%s AND action='run.cancelled'", (rid,))
                self.assertEqual(c.fetchone(), (1,))

    def configure(self, model="gpt-6.2-sol", key="sample-secret-1234"):
        state = self.admin.get("/api/state").json()
        body = dict(model=model, revision=state["openai_revision"], api_key=key)
        with patch("server.integrations.openai.settings.httpx.get") as get:
            get.return_value.json.return_value = {"id": model}
            response = self.admin.put("/api/settings/openai", json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn("sample-secret", response.text)
            return response.json()

    def test_openai_settings(self):
        from server.integrations.openai.settings import cipher

        saved = self.configure()
        self.assertEqual(saved["openai_key_suffix"], "1234")
        encrypted = query("SELECT encrypted_key FROM openai_settings")[0]["encrypted_key"]
        self.assertNotIn(b"sample-secret", encrypted)
        self.assertEqual(cipher().decrypt(encrypted), b"sample-secret-1234")
        data = dict(model="gpt-6-luna", revision=saved["openai_revision"])
        path = "/api/settings/openai"
        with patch("server.integrations.openai.settings.httpx.get") as get:
            get.return_value.status_code = 401
            rejected = self.admin.put(path, json=dict(data, api_key="sample-secret-5678"))
            self.assertEqual(rejected.status_code, 422)
            self.assertNotIn("sample-secret", rejected.text)
            get.side_effect = httpx.ReadTimeout("sample-secret")
            self.assertEqual(self.admin.put(path, json=data).status_code, 502)
            get.side_effect = None
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"id": data["model"]}
            self.assertEqual(self.admin.put(path, json=data).status_code, 200)
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"],
                             "Bearer sample-secret-1234")
            self.assertEqual(self.admin.put(path, json=data).status_code, 409)
        self.assertEqual(query("SELECT encrypted_key FROM openai_settings")[0]["encrypted_key"], encrypted)
        self.assertNotIn("sample-secret", self.admin.get("/api/state").text)
        self.assertNotIn("sample-secret", self.admin.get("/api/audit").text)

    def test_app_paths(self):
        def create(path, **body):
            r = self.admin.post("/api/" + path, json=body)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        paths = {
            "linux": ["/usr/bin/evince"],
            "windows": [r"C:\Program Files\SumatraPDF\SumatraPDF.exe"],
            "macos": ["/System/Applications/Preview.app"],
        }
        machines = [create("agents", name="Apps " + os, platform=os) for os in paths]
        skill = create(
            "skills", name="Read document", kind="computer", instructions="Read"
        )
        config = dict(
            name="Review",
            skill_id=skill["id"],
            timeout=60,
            require_approval=False,
            agent_ids=[a["id"] for a in machines],
        )
        for bad in [
            {},
            dict(paths, linux=[]),
            dict(paths, linux=["../evince"]),
            dict(paths, windows=[r"\\server\app.exe"]),
            dict(paths, macos=["com.apple.Preview"]),
            dict(paths, linux=["/bin/a", "/bin/a"]),
            dict(paths, linux=["/opt/../bin/app"]),
        ]:
            self.assertEqual(
                self.admin.post(
                    "/api/workflows", json=dict(config, app_paths=bad)
                ).status_code,
                422,
            )
        flow = create("workflows", **config, app_paths=paths)
        url = f"/api/workflows/{flow['id']}"
        self.assertEqual(flow["app_paths"], paths)
        self.assertEqual(self.admin.put(url, json=config).status_code, 409)
        with patch("server.runs.queueing.openai_settings.summary", return_value={"openai_configured": False}):
            self.assertEqual(
                self.admin.post(url + "/run", json={"input": "test"}).status_code, 409
            )
        self.configure()
        self.assertEqual(
            self.admin.post(url + "/run", json={"input": "test"}).status_code, 202
        )
        auth = {"Authorization": "Bearer " + machines[0]["token"]}

        def claim(**body):
            return self.admin.post(
                "/api/agent/claim", headers=auth, json=dict(platform="linux", **body)
            ).json()["job"]

        self.assertIsNone(claim(mode="desktop"))
        job = claim(mode="desktop", path_filter=True)
        self.assertEqual(job["app_paths"], paths["linux"])
        config["app_paths"] = None
        self.assertEqual(self.admin.put(url, json=config).status_code, 409)
        self.assertEqual(
            self.admin.post(
                "/api/agent/finish",
                headers=auth,
                json=dict(
                    id=job["id"], lease=job["lease"], result="", error="Missing app"
                ),
            ).status_code,
            200,
        )
        self.assertIsNone(self.admin.put(url, json=config).json()["app_paths"])

    def test_managed_worker(self):
        def create(path, **body):
            response = self.admin.post("/api/" + path, json=body)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        machine = create("agents", name="Combined", platform="macos")
        aid = machine["id"]
        auth = {"Authorization": "Bearer " + machine["token"]}
        skill = create("skills", name="Managed test", kind="computer", instructions="Read")
        calculator = "/System/Applications/Calculator.app"
        selection = {"paths": [calculator]}
        apps = f"/api/agents/{aid}/apps"

        def claim(ready="ready", detected=selection):
            response = self.admin.post("/api/agent/claim", headers=auth, json=dict(
                mode="managed", platform="macos", readiness="ready",
                desktop_apps=detected, desktop_readiness=ready,
            ))
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["job"]

        def finish(job):
            response = self.admin.post("/api/agent/finish", headers=auth, json=dict(
                id=job["id"], lease=job["lease"], result="Done", error="",
            ))
            self.assertEqual(response.status_code, 200)

        def reported():
            agents = self.admin.get("/api/state").json()["agents"]
            return next(a["poll_mode"] for a in agents if a["id"] == aid)

        self.assertIsNone(reported())
        self.assertIsNone(claim())
        self.assertEqual(reported(), "managed")
        self.assertEqual(self.admin.put(apps, json={"paths": ["/Other.app"]}).status_code, 422)
        self.configure()
        for name, paths in [("Native", {"macos": [calculator]}), ("Unrestricted", None)]:
            flow = create("workflows", name=name, skill_id=skill["id"], timeout=60,
                          require_approval=False, agent_ids=[aid], app_paths=paths)
            response = self.admin.post(f"/api/workflows/{flow['id']}/run", json={"input": name})
            self.assertEqual(response.status_code, 202)
        self.assertIsNone(claim("locked"))
        self.assertIsNone(claim())
        self.assertEqual(self.admin.put(apps, json=selection).status_code, 200)
        self.assertIsNone(claim("unavailable"))
        self.assertIsNone(claim(detected={"paths": []}))
        self.assertIsNone(claim())
        self.assertEqual(self.admin.put(apps, json=selection).status_code, 200)
        native = claim()
        self.assertEqual(native["app_paths"], [calculator])
        self.assertIsNone(claim())
        self.assertEqual(self.admin.put(apps, json=selection).status_code, 409)
        finish(native)
        self.assertIsNone(claim())  # No unrestricted jobs on managed workers.
        self.assertEqual(self.admin.post(f"/api/runs/{response.json()['id']}/cancel", json={}).status_code, 200)
        self.assertEqual([r["worker_mode"] for r in query(
            f"SELECT worker_mode FROM runs WHERE agent_id={aid} ORDER BY id"
        )], ["desktop"])
        self.assertEqual(self.admin.put(apps, json={"paths": []}).status_code, 200)

        create("agents/" + str(aid) + "/rotate")
        self.assertIsNone(reported())

    def test_manual_apps(self):
        agent = self.admin.post("/api/agents", json={"name":"Manual Mac", "platform":"macos"}).json()
        url = f"/api/agents/{agent['id']}/apps"
        path = "/Applications/Sample Reader.app"

        def report(checked):
            r = self.admin.post("/api/agent/claim", headers={
                "Authorization": "Bearer " + agent["token"]
            }, json=dict(mode="managed", platform="macos", readiness="ready",
                         desktop_apps={"paths":[]}, desktop_readiness="ready", checked_apps=checked))
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["manual_apps"]

        def update(paths):
            return self.admin.put(url, json=dict(paths=[], manual=paths))

        self.assertEqual(update([path]).status_code, 422)
        self.assertEqual(report({}), [])
        for bad in ["/tmp/Reader.app", "/Applications/../Reader.app", "https://example.org/a.app",
                    "/Applications/Reader.app/Contents/MacOS/Reader"]:
            self.assertEqual(update([bad]).status_code, 422)
        self.assertEqual(update([path]).json()["manual_apps"], {path: "pending"})
        self.assertEqual(report({}), [path])
        self.assertEqual(update([path]).json()["paths"], [])
        self.assertEqual(report({path: True}), [path])
        self.assertEqual(update([path]).json()["paths"], [path])
        skill = self.admin.post("/api/skills", json={
            "name": "Manual reader", "kind": "computer", "instructions": "Read"
        }).json()
        workflow = self.admin.post("/api/workflows", json=dict(
            name="Manual application", skill_id=skill["id"], timeout=60, require_approval=False,
            agent_ids=[agent["id"]], app_paths={"macos": [path]},
        )).json()
        self.configure()
        self.assertEqual(self.admin.post(
            f"/api/workflows/{workflow['id']}/run", json={"input": "test"}
        ).status_code, 202)
        auth = {"Authorization": "Bearer " + agent["token"]}
        poll = dict(mode="managed", platform="macos", readiness="ready",
                    desktop_apps={"paths":[]}, desktop_readiness="ready")
        self.assertIsNone(self.admin.post("/api/agent/claim", headers=auth,
            json=dict(poll, checked_apps={})).json()["job"])
        job = self.admin.post("/api/agent/claim", headers=auth,
            json=dict(poll, checked_apps={path:True})).json()["job"]
        self.assertEqual(job["app_paths"], [path])
        self.assertEqual(self.admin.post("/api/agent/finish", headers=auth, json=dict(
            id=job["id"], lease=job["lease"], result="Done", error="",
        )).status_code, 200)
        self.assertEqual(report({path: False}), [])
        self.assertEqual(update([path]).json()["paths"], [])
        self.assertEqual(update([]).json()["manual_apps"], {})
        self.assertEqual(report({path: True}), [])
        self.assertEqual(update([]).json()["paths"], [])

    def test_trace(self):
        from server.integrations.openai import client
        from tests.unit.server.test_model import call, png, response

        def create(path, **body):
            r = self.admin.post("/api/" + path, json=body)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        agent = create("agents", name="Trace agent", platform="linux", mode="desktop")
        skill = create(
            "skills", name="Trace skill", instructions="secret-task", kind="computer"
        )
        flow = create(
            "workflows",
            name="Trace flow",
            skill_id=skill["id"],
            agent_ids=[agent["id"]],
            require_approval=False,
            timeout=60,
        )

        def post(path, **body):
            return self.admin.post(
                "/api/agent/" + path,
                headers={"Authorization": "Bearer " + agent["token"]},
                json=body,
            )

        self.configure()
        with patch.object(client.httpx, "post") as send:
            run = self.admin.post(
                f"/api/workflows/{flow['id']}/run", json={"input": "private-input"}
            ).json()
            rid = run["id"]
            self.configure("gpt-6-luna", "sample-secret-5678")
            job = post("claim", platform="linux", mode="desktop").json()["job"]
            auth = dict(id=rid, lease=job["lease"])
            result = response(call({"type": "type", "text": "private-text"}))
            result.headers["x-request-id"] = "req_123"
            send.return_value = result
            step = post("step", **auth, image=png(), feedback="private-feedback")
            self.assertEqual(step.status_code, 200, step.text)
            self.assertEqual(send.call_args.kwargs["json"]["model"], "gpt-6.2-sol")
            self.assertEqual(send.call_args.kwargs["headers"]["Authorization"],
                             "Bearer sample-secret-5678")
            report = dict(**auth, step=1, index=1)
            for phase, status in [
                ("completed", 409),
                ("started", 200),
                ("started", 409),
                ("completed", 200),
            ]:
                self.assertEqual(
                    post("action", **report, phase=phase).status_code, status
                )
            send.return_value = response(code=429)
            self.assertEqual(
                post("step", **auth, image=png(), feedback="").status_code, 502
            )
            self.assertEqual(post("action", **report, phase="started").status_code, 409)
        timeline = self.admin.get(f"/api/runs/{rid}/events")
        events = timeline.json()
        self.assertEqual(
            [e["action"] for e in events],
            [
                "run.queued",
                "run.started",
                "openai.requested",
                "openai.completed",
                "run.step",
                "action.started",
                "action.completed",
                "openai.requested",
                "openai.failed",
                "run.model_failed",
            ],
        )
        self.assertEqual(events[2]["request_id"], step.headers["x-request-id"])
        self.assertEqual(events[3]["details"]["openai_request_id"], "req_123")
        self.assertEqual(events[-2]["details"]["http_status"], 429)
        url = f"/api/audit?run_id={rid}&action=openai.&workflow_id={flow['id']}&agent_id={agent['id']}"
        self.assertEqual(len(self.admin.get(url).json()), 4)
        self.assertEqual(len(self.admin.get(url + "&q=req_123&export=json").json()), 1)
        csv = self.admin.get(url + "&export=csv")
        self.assertIn("openai.failed", csv.text)
        for value in [
            "secret-task",
            "private-input",
            "private-text",
            "private-feedback",
            png(),
            agent["token"],
            job["lease"],
        ]:
            self.assertNotIn(value, timeline.text + csv.text)

        # A late response remains attributable but cannot release a decision.
        self.configure()
        with patch.object(client.httpx, "post") as send:
            late = self.admin.post(
                f"/api/workflows/{flow['id']}/run", json={"input": "cancel"}
            ).json()["id"]
            job = post("claim", platform="linux", mode="desktop").json()["job"]

            def cancel(*args, **kwargs):
                self.assertEqual(
                    self.admin.post(f"/api/runs/{late}/cancel", json={}).status_code,
                    200,
                )
                return result

            send.side_effect = cancel
            self.assertEqual(
                post(
                    "step", id=late, lease=job["lease"], image=png(), feedback=""
                ).status_code,
                409,
            )
            events = self.admin.get(f"/api/runs/{late}/events").json()
            self.assertEqual(
                [e["action"] for e in events][-3:],
                ["openai.requested", "run.cancelled", "openai.completed"],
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
