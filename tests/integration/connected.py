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
from server.core.audit import audit
from server.core.database import pool
from server.integrations import mail, sso
from server.integrations.openai.errors import ModelError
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

    @patch("server.workers.inference.model.step", return_value=({"actions": [], "result": "ok"}, [{"phase": "first"}]))
    def test_approval_continues_same_session(self, model_step):
        self.configure()
        operator = TestClient(app, headers=HEADERS)
        self.addCleanup(operator.close)

        def post(path, body, agent=None, client=None):
            headers = {"Authorization": "Bearer " + agent["token"]} if agent else {}
            response = (client or self.admin).post("/api/" + path, headers=headers, json=body)
            response.raise_for_status()
            return response.json()

        credentials = dict(username="invoiceoperator", password=os.environ["BOOTSTRAP_PASSWORD"])
        post("users", dict(**credentials, role="operator"))
        post("login", credentials, client=operator)
        first, other = [
            post("agents", dict(name=f"Approval machine {i}", platform="linux"))
            for i in range(2)
        ]
        flow = post("workflows", dict(
            name="Two tasks", max_steps=32, loop_detection=4, plan={"steps": [{"name": "Read", "instructions": "Prepare only"}]},
            agent_ids=[first["id"], other["id"]], require_approval=False, timeout=60,
            approval=dict(action="Submit", instructions="Submit only", mode="continue",
                          reviewers=["user:1"], minutes=14, on_timeout="stop"),
        ))
        def claim(agent):
            return post("agent/claim", {"platform": "linux", "approval_pause": True}, agent)["job"]

        def step(job):
            return dict(id=job["id"], lease=job["lease"], image="sample", feedback="")

        def finish(job, result):
            return post("agent/finish", dict(
                id=job["id"], lease=job["lease"], result=result, error=""
            ), first)

        headers = {"Authorization": "Bearer " + first["token"]}
        for case in ("success", "model error", "last step", "exhausted"):
            with self.subTest(case=case):
                model_step.reset_mock(side_effect=True)
                rid = post(f"workflows/{flow['id']}/run", {"input": "sample"}, client=operator)["id"]
                path = f"runs/{rid}"
                prep = claim(first)
                self.assertEqual((prep["remaining_steps"], prep["loop_detection"]), (32, 4))
                count = {"last step": 31, "exhausted": 32}.get(case, 1)
                for _ in range(count):
                    post("agent/step", step(prep), first)
                self.assertEqual(model_step.call_args.kwargs["instructions"], "Prepare only")
                self.assertEqual(model_step.call_args_list[0].kwargs["history"], [])
                lease = dict(id=rid, lease=prep["lease"])
                outcome = post("agent/pause", dict(**lease, result="Proposal", image="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="), first)
                self.assertIsNone(claim(first))
                gate = self.admin.get("/api/" + path).json()["approval"]
                if case == "exhausted":
                    self.assertEqual(outcome, {"status": "failed"})
                    details = self.admin.get("/api/" + path + "/events").json()[-1]["details"]
                    self.assertEqual(details["failure_code"], "STEP_LIMIT_REACHED")
                    self.assertEqual((details["phase"], details["step"]), ("preparation", 32))
                    self.assertIsNone(gate)
                    self.assertEqual(self.admin.get("/api/" + path).json()["result"], "")
                    continue
                decision = dict(stage=1, decision="approve", fingerprint=gate["fingerprint"])
                self.assertEqual(operator.post("/api/" + path + "/approval", json=decision).status_code, 403)
                preview = "/api/" + path + "/approval/preview"
                self.assertEqual(self.admin.get(preview).headers["content-type"], "image/png")
                self.assertEqual(operator.get(preview).status_code, 200)
                self.assertEqual(post("agent/continuation", lease, other)["status"], "stopped")
                post(path + "/approval", decision)
                self.assertEqual(self.admin.get(preview).status_code, 404)
                self.assertIsNone(claim(other))
                self.assertIsNone(claim(first))
                self.assertEqual(post("agent/continuation", lease, first)["status"], "running")
                action = prep
                running = self.admin.get("/api/" + path).json()
                self.assertEqual(running["result"], "")
                self.assertEqual(running["approval"]["proposal"], "Proposal")
                if case == "model error":
                    model_step.side_effect = ModelError("Synthetic failure")
                    response = self.admin.post("/api/agent/step", json=step(action), headers=headers)
                    self.assertEqual(response.status_code, 502)
                    failed = self.admin.get("/api/" + path).json()
                    self.assertEqual(failed["status"], "failed")
                    self.assertEqual(failed["result"], "")
                    self.assertEqual(failed["approval"]["proposal"], "Proposal")
                    details = self.admin.get("/api/" + path + "/events").json()[-1]["details"]
                    self.assertEqual((details["phase"], details["step"]), ("approved", 2))
                elif case == "last step":
                    batch = [{"type": "wait"}]
                    model_step.return_value = (dict(actions=batch, result=None), [dict(actions=[])] * count + [dict(actions=batch)])
                    post("agent/step", step(action), first)
                    for phase in ("started", "completed"):
                        post("agent/action", dict(id=rid, lease=action["lease"], step=32,
                                                  index=1, phase=phase), first)
                    response = self.admin.post("/api/agent/step", json=step(action), headers=headers)
                    self.assertEqual(response.status_code, 409)
                    stopped = self.admin.get("/api/" + path).json()
                    self.assertEqual(stopped["status"], "uncertain")
                    details = self.admin.get("/api/" + path + "/events").json()[-1]["details"]
                    self.assertEqual(details["failure_code"], "STEP_LIMIT_REACHED")
                    self.assertIn("budget exhausted", stopped["error"])
                    self.assertEqual(stopped["result"], "")
                    self.assertEqual(query(
                        f"SELECT details->>'step' AS step FROM audit WHERE run_id={rid} AND action='action.completed'"
                    ), [{"step": "32"}])
                else:
                    post("agent/step", step(action), first)
                    finish(action, "Executed")
                    done = self.admin.get("/api/" + path).json()
                    self.assertEqual(done["status"], "succeeded")
                    self.assertEqual(done["result"], "Executed")
                self.assertEqual(model_step.call_args.kwargs["instructions"], "Submit only")
                self.assertEqual(len(model_step.call_args.kwargs["history"]), count)
                self.assertEqual(model_step.call_args.kwargs["preparation"], "Proposal")
                self.assertEqual(model_step.call_count, count + 1)
                self.assertIsNone(claim(first))

    def test_conditional_state(self):
        url = "/api/state?include_audit=false&since="
        guest = TestClient(app)
        self.addCleanup(guest.close)
        snapshot = self.admin.get(url).json()
        self.assertIn("skills", snapshot)
        self.assertEqual(snapshot["me"]["role"], "admin")
        url += snapshot["revision"]
        self.assertEqual(guest.get(url).status_code, 401)
        delta = self.admin.get(url).json()
        self.assertNotIn("skills", delta)
        self.assertNotIn("runs", delta)
        self.assertIn("agents", delta)
        rid = snapshot["runs"][0]["id"]
        query(f"""INSERT INTO audit(actor,action,target)
                  VALUES('sample','run.step','{rid}') RETURNING id""")
        updated = self.admin.get(url).json()
        self.assertNotEqual(snapshot["revision"], updated["revision"])
        self.assertEqual(updated["runs"][0]["last_event"], "run.step")

    def test_sso_failure_redirect(self):
        with patch("server.core.middleware.event") as log:
            response = self.admin.get("/api/sso/callback?code=private-marker", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        rid = response.headers["X-Request-ID"]
        self.assertEqual(log.call_args.args, ("AUTH_DENIED", "WARN"))
        self.assertEqual(log.call_args.kwargs["request_id"], rid)
        self.assertNotIn("private-marker", str(log.call_args_list))
        rows = query(f"SELECT * FROM audit WHERE request_id='{rid}'")
        self.assertEqual([r["action"] for r in rows], ["sso.failed"])
        self.assertNotIn("private-marker", str(rows))

    def test_run_logs_follow_commit(self):
        with patch("server.core.audit.event") as log:
            with self.assertRaises(RuntimeError), pool.connection() as c:
                audit(c, "system", "run.started", 1)
                raise RuntimeError("abort")
            log.assert_not_called()
            with pool.connection() as c:
                audit(c, "system", "run.started", 1)
                log.assert_not_called()
            self.assertEqual(log.call_args.args[0], "STARTED")

            with pool.connection() as c:
                audit(c, "system", "run.step", 1)
                audit(c, "system", "run.succeeded", 1)
            step, finish = log.call_args_list[-2:]
            self.assertEqual(step.args[0], "RUN_EVENT")
            self.assertEqual(step.kwargs["run_event"], "step")
            self.assertEqual(finish.args[0], "SUCCEEDED")

    def test_interrupted_export_keeps_access_record(self):
        from server.operations import export_snapshot

        with patch("server.operations.print", side_effect=BrokenPipeError), self.assertRaises(BrokenPipeError):
            export_snapshot()
        self.assertEqual(query("SELECT outcome FROM audit WHERE action='audit.export' ORDER BY id DESC LIMIT 1"),
                         [{"outcome": "requested"}])

    def test_writer_failure_preserves_audit(self):
        with (
            patch("relaydesk_diagnostics._source", "app"),
            patch("relaydesk_diagnostics._pending") as queue,
            patch("relaydesk_diagnostics._lost", 0),
        ):
            queue.put_nowait.side_effect = OSError("writer unavailable")
            with pool.connection() as c:
                audit(c, "writer-test", "run.started", 1)
            queue.put_nowait.assert_called_once()
        self.assertEqual(len(query("SELECT id FROM audit WHERE actor='writer-test'")), 1)

    def test_audit_failure_rolls_back_registration(self):
        def invalid_actor(c, actor, action, target):
            audit(c, None, action, target)

        with patch("server.agents.service.audit", invalid_actor), patch("server.core.audit.event") as log:
            response = self.admin.post("/api/agents", json=dict(name="Rollback", platform="linux"))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(log.call_args.args[0], "AUDIT_FAILED")
        self.assertFalse(query("SELECT id FROM agents WHERE name='Rollback'"))
        rid = response.headers["X-Request-ID"]
        self.assertEqual(query(f"SELECT action FROM audit WHERE request_id='{rid}'"),
                         [{"action": "request.failed"}])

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

    def configure(self, model="gpt-6.2-sol", key="sample-secret-1234", root="/api"):
        state = self.admin.get(root + "/state").json()
        body = dict(model=model, revision=state["openai_revision"], api_key=key)
        with patch("server.integrations.openai.settings.httpx.get") as get:
            get.return_value.json.return_value = {"id": model}
            response = self.admin.put(root + "/settings/openai", json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn("sample-secret", response.text)
            return response.json()

    def test_versions(self):
        self.configure()

        def create(path, **body):
            response = self.admin.post("/api/" + path, json=body)
            response.raise_for_status()
            return response.json()

        first, second = [create("agents", name="Version " + name, platform="linux")["id"]
                         for name in ("A", "B")]
        original = dict(name="Version test", require_approval=True, timeout=120,
                        max_steps=40, loop_detection=4, agent_ids=[first],
                        plan={"steps": [{"name": "Read", "instructions": "First draft"}]})
        flow = create("workflows", **original)
        self.assertEqual(flow["version"], 1)
        wid = flow["id"]
        root = f"/api/workflows/{wid}"
        path = root + "/versions"
        restore = path + "/1/restore"
        request = dict(expected_version=2, reason="Revert the timeout")
        self.assertEqual(self.admin.put(root, json=original).json()["version"], 1)
        edited = dict(original, timeout=180, expected_version=1, comment="Allow more time",
                      max_steps=45, loop_detection=0, require_approval=False, agent_ids=[second],
                      plan={"steps": [{"name": "Export", "instructions": "Second draft"}]})
        self.assertEqual(self.admin.put(root, json=edited).json()["version"], 2)
        self.assertEqual(self.admin.put(root, json=edited).status_code, 409)
        other = create("workspaces", name="Version isolation")["id"]
        self.assertEqual(self.admin.get(f"/api/workspaces/{other}/workflows/{wid}/versions/1").status_code, 404)
        creds = dict(username="versionviewer", password=os.environ["BOOTSTRAP_PASSWORD"])
        create("users", **creds, role="viewer")
        viewer = TestClient(app, headers=HEADERS)
        self.addCleanup(viewer.close)
        viewer.post("/api/login", json=creds).raise_for_status()
        self.assertEqual(viewer.get(path).status_code, 403)
        self.assertEqual(viewer.get(path + "/1").status_code, 403)
        self.assertEqual(viewer.post(restore, json=request).status_code, 403)
        self.assertEqual(self.admin.post(restore, json=dict(request, reason=" ")).status_code, 422)
        self.assertEqual(self.admin.post(restore, json=dict(request, expected_version=1)).status_code, 409)
        job = create(f"workflows/{wid}/run", input="Version two")
        self.assertEqual(job["workflow_version"], 2)
        self.assertTrue(self.admin.get(path + "/1").json()["busy"])
        self.assertEqual(self.admin.post(restore, json=request).status_code, 409)
        with pool.connection() as c:
            for status in ("running", "awaiting_approval", "queued"):
                c.execute("UPDATE runs SET status=%s WHERE id=%s", (status, job["id"]))
                c.commit()
                self.assertEqual(self.admin.post(restore, json=request).status_code, 409)
        create(f"runs/{job['id']}/cancel")
        self.assertEqual(self.admin.get(path).json()["current"], 2)
        with ThreadPoolExecutor(2) as executor:
            statuses = list(executor.map(lambda _: self.admin.post(restore, json=request).status_code, range(2)))
        self.assertEqual(sorted(statuses), [200, 409])
        result = self.admin.get(path).json()
        self.assertEqual([v["version"] for v in result["versions"]], [3, 2, 1])
        self.assertEqual(result["versions"][0]["restored_from"], 1)
        self.assertEqual(result["versions"][0]["comment"], request["reason"])
        self.assertNotIn("definition", result["versions"][0])
        self.assertEqual(self.admin.get(path + "?before=2").json()["versions"][0]["version"], 1)
        latest = self.admin.get(path + "/3").json()["definition"]
        prior = self.admin.get(path + "/1").json()["definition"]
        self.assertEqual(latest, dict(prior, agent_ids=[second]))
        self.assertEqual(self.admin.get(path + "/2").json()["definition"]["timeout"], 180)
        self.assertEqual(self.admin.get(f"/api/runs/{job['id']}").json()["workflow_version"], 2)
        self.assertEqual(self.admin.post(root + "/run", json={"input": "blocked"}).status_code, 409)
        self.admin.patch(root, json={"enabled": True}).raise_for_status()
        resumed = create(f"workflows/{wid}/run", input="Version three")
        self.assertEqual(resumed["workflow_version"], 3)
        create(f"runs/{resumed['id']}/cancel")
        self.assertEqual(len(query(f"SELECT FROM audit WHERE target='{wid}' AND action='workflow.restored'")), 1)

    def test_versions_shared_skill(self):
        def create(path, **body):
            response = self.admin.post("/api/" + path, json=body)
            response.raise_for_status()
            return response.json()["id"]

        aid = create("agents", name="Shared workstation", platform="linux")
        sid = create("skills", name="Shared draft", instructions="First")
        ids = [create("workflows", name="Shared " + name, skill_id=sid, agent_ids=[aid],
                      timeout=60, require_approval=False) for name in ("A", "B")]
        self.admin.put(f"/api/skills/{sid}", json=dict(name="Shared draft", instructions="Second")).raise_for_status()
        paths = [f"/api/workflows/{wid}/versions" for wid in ids]
        for path in paths:
            self.assertEqual(self.admin.get(path).json()["current"], 2)
        self.admin.post(paths[0] + "/1/restore", json=dict(expected_version=2, reason="Isolate A")).raise_for_status()
        for path, version, text in zip(paths, [3, 2], ["First", "Second"]):
            snapshot = self.admin.get(path + "/" + str(version)).json()
            self.assertEqual(snapshot["definition"]["plan"]["steps"][0]["instructions"], text)

    def test_deployment_controls(self):
        from server.core.controls import controls
        from server.maintenance import cleanup
        from server.operations import disable, redact
        from server.runs.limits import reserve

        self.configure()
        with patch.object(controls, "sso_only", True):
            self.assertEqual(self.admin.get("/api/state").status_code, 401)
            self.assertEqual(self.admin.post("/api/login", json=dict(username="admin", password="example")).status_code, 403)

        def post(path, body, status=200, headers=None):
            response = self.admin.post("/api/" + path, json=body, headers=headers)
            self.assertEqual(response.status_code, status, response.text)
            return response.json()

        machine = post("agents", dict(name="Policy fixture", platform="linux"))
        flow = post("workflows", dict(
            name="Policy test", plan={"steps": [{"name": "Read", "instructions": "Read"}]},
            agent_ids=[machine["id"]], require_approval=False, timeout=60,
        ))
        path = f"workflows/{flow['id']}/run"
        body = {"input": "marker"}
        with patch.object(controls, "simulation_only", True):
            post(path, body, 403)
        with patch.object(controls, "workflows", []):
            post(path, body, 403)
        rid = post(path, body, 202)["id"]
        auth = {"Authorization": "Bearer " + machine["token"]}
        def claim():
            return post("agent/claim", {"platform": "linux"}, headers=auth)

        with patch.object(controls, "queue_limit", 1):
            post(path, body, 429)
        with patch.object(controls, "exact_version", True):
            self.assertTrue(claim()["incompatible"])
        with patch.object(controls, "managed_only", True):
            self.assertIsNone(claim()["job"])
        with patch.object(controls, "workflows", []):
            self.assertIsNone(claim()["job"])
        with pool.connection() as c:
            c.execute("UPDATE runs SET created_at=now()-interval '2 hours' WHERE id=%s", (rid,))
        with patch.object(controls, "queue_seconds", 60):
            self.assertIsNone(claim()["job"])
            cleanup()
        with pool.connection() as c:
            self.assertEqual(c.execute("SELECT status FROM runs WHERE id=%s", (rid,)).fetchone()["status"], "cancelled")
            c.execute("UPDATE runs SET finished_at=now()-interval '2 days' WHERE id=%s", (rid,))
            self.assertGreaterEqual(redact(c, 1, False), 1)
            redact(c, 1, True)
            self.assertEqual(c.execute("SELECT input FROM runs WHERE id=%s", (rid,)).fetchone()["input"], "")
            previous = c.execute("SELECT monthly_budget FROM workspaces WHERE id=1").fetchone()["monthly_budget"]
            c.execute("UPDATE workspaces SET monthly_budget=1 WHERE id=1")
            with patch.object(controls, "decision_cents", 100):
                self.assertTrue(reserve(c, rid, 1))
                self.assertFalse(reserve(c, rid, 1))
            c.execute("UPDATE workspaces SET monthly_budget=%s WHERE id=1", (previous,))
            c.execute("""INSERT INTO users(username,password_hash,role,sso,sso_issuer,sso_subject)
                       VALUES('sso:fixture','!','viewer',true,'test','subject')""")
            disable(c, "test", "subject")
            self.assertFalse(c.execute("SELECT enabled FROM users WHERE username='sso:fixture'").fetchone()["enabled"])

    def test_mail_settings(self):
        path = "/api/settings/mail"
        account = dict(provider="imap", label="Finance", imap_host="localhost",
                       imap_port="1", imap_username="reader", secret="test-mail-secret")
        data = dict(revision=0, connection=account)
        viewer = TestClient(app, headers=HEADERS)
        self.addCleanup(viewer.close)
        login = dict(username="mailviewer", password=os.environ["BOOTSTRAP_PASSWORD"])
        self.admin.post("/api/users", json=dict(**login, role="viewer")).raise_for_status()
        viewer.post("/api/login", json=login).raise_for_status()
        self.assertEqual(viewer.put(path, json=data).status_code, 403)
        self.assertNotIn("mail_revision", viewer.get("/api/state").json())
        saved = self.admin.put(path, json=data)
        self.assertEqual(saved.status_code, 200, saved.text)
        key = saved.json()["id"]
        self.assertEqual(self.admin.put(path, json=data).status_code, 409)
        data["revision"] = 1
        self.assertEqual(self.admin.put(path, json=data).status_code, 409)
        data["id"] = key
        del account["secret"]
        account["imap_host"] = "other.example"
        self.assertEqual(self.admin.put(path, json=data).status_code, 422)
        account.update(imap_host="localhost", label="Reports")
        self.admin.put(path, json=data).raise_for_status()
        state = self.admin.get("/api/state").json()
        self.assertEqual(state["mailboxes"][0]["label"], "Reports")
        self.assertNotIn("test-mail-secret", str(state))
        self.assertNotIn("test-mail-secret", self.admin.get("/api/audit").text)
        encrypted = query("SELECT encrypted_accounts FROM mail_settings")[0]["encrypted_accounts"]
        self.assertNotIn(b"test-mail-secret", encrypted)

        def disconnect(cursor):
            self.assertEqual(mail._raw("IMAP_PASSWORD"), "test-mail-secret")
            self.admin.put(path, json=dict(revision=2, id=key, connection=None)).raise_for_status()
            return [], {"next": 3}

        with pool.connection() as c:
            c.execute("UPDATE mail_feed SET next_at=now() WHERE mailbox=%s", (key,))
        with patch.object(mail, "fetch", side_effect=disconnect) as fetch:
            triggers.poll_mail()
            fetch.assert_called_once_with(None)
        self.assertEqual(self.admin.get("/api/state").json()["mailboxes"], [])
        with pool.connection() as c:
            row = c.execute("SELECT cursor,lease FROM mail_feed WHERE mailbox=%s", (key,)).fetchone()
            self.assertEqual(row, {"cursor": None, "lease": None})
            c.execute("UPDATE mail_settings SET revision=0,encrypted_accounts=NULL")

    def test_openai_settings(self):
        from server.integrations.openai.settings import cipher

        saved = self.configure()
        self.assertEqual(saved["openai_key_suffix"], "1234")
        encrypted = query("SELECT encrypted_key FROM openai_settings WHERE workspace_id=1")[0]["encrypted_key"]
        self.assertNotIn(b"sample-secret", encrypted)
        self.assertEqual(cipher().decrypt(encrypted), b"sample-secret-1234")
        self.assertNotIn("openai_models", saved)
        data = dict(model="new-model", revision=saved["openai_revision"])
        path = "/api/settings/openai"
        with patch("server.integrations.openai.settings.httpx.get") as get:
            lookup = path + "/models"
            get.return_value.status_code = 200
            get.return_value.json.side_effect = [
                {"data": [{"id": "z"}, {"id": "../bad"}], "has_more": True, "last_id": "z"},
                {"data": [{"id": "new-model"}, {"id": "z"}]},
            ]
            self.assertEqual(self.admin.post(lookup, json={}).json(), {"models": ["new-model", "z"]})
            self.assertEqual(get.call_args.args[0], "https://api.openai.com/v1/models")
            self.assertEqual(get.call_args.kwargs["params"], {"after": "z"})
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer sample-secret-1234")
            get.return_value.json.side_effect = None
            get.return_value.json.return_value = {"data": []}
            preview = self.admin.post(lookup, json={"api_key": "sample-secret-5678"})
            self.assertEqual(preview.json(), {"models": []})
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer sample-secret-5678")
            get.return_value.json.return_value = {}
            self.assertEqual(self.admin.post(lookup, json={}).status_code, 502)
            get.reset_mock()
            self.assertEqual(self.admin.put(path, json=dict(data, model="..")).status_code, 422)
            get.assert_not_called()
            get.return_value.status_code = 403
            self.assertEqual(self.admin.post(lookup, json={}).status_code, 422)
            get.return_value.status_code = 401
            rejected = self.admin.put(path, json=dict(data, api_key="sample-secret-5678"))
            self.assertEqual(rejected.status_code, 422)
            self.assertNotIn("sample-secret", rejected.text)
            get.side_effect = httpx.ReadTimeout("sample-secret")
            self.assertEqual(self.admin.post(lookup, json={}).status_code, 502)
            self.assertEqual(self.admin.put(path, json=data).status_code, 502)
            get.side_effect = None
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"id": data["model"]}
            self.assertEqual(self.admin.put(path, json=data).status_code, 200)
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"],
                             "Bearer sample-secret-1234")
            self.assertEqual(self.admin.put(path, json=data).status_code, 409)
        self.assertEqual(query("SELECT encrypted_key FROM openai_settings WHERE workspace_id=1")[0]["encrypted_key"], encrypted)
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
        self.assertEqual(self.admin.post("/api/workflows", json=dict(config, app_paths=paths)).status_code, 422)
        flow = create("workflows", **config)
        self.assertIsNone(flow["app_paths"])
        self.assertEqual((flow["max_steps"], flow["loop_detection"]), (30, 3))
        url = f"/api/workflows/{flow['id']}"
        for invalid in (dict(max_steps=0), dict(max_steps=201), dict(loop_detection=-1),
                        dict(loop_detection=True), dict(loop_detection=1.5)):
            self.assertEqual(self.admin.put(url, json=dict(config, **invalid)).status_code, 422)
        self.admin.put(url, json=dict(config, max_steps=5, loop_detection=0)).raise_for_status()
        legacy = self.admin.put(url, json=config).json()
        self.assertEqual((legacy["max_steps"], legacy["loop_detection"]), (5, 0))
        # Simulate a workflow stored before central access editing was removed.
        from psycopg.types.json import Jsonb
        with pool.connection() as c:
            c.execute("UPDATE workflows SET app_paths=%s WHERE id=%s", (Jsonb(paths), flow["id"]))
        url = f"/api/workflows/{flow['id']}"
        self.assertEqual(self.admin.put(url, json=config).json()["app_paths"], paths)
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

        def restricted():
            flows = self.admin.get("/api/state").json()["workflows"]
            return machines[0]["id"] in next(
                f["restricted_agent_ids"] for f in flows if f["id"] == flow["id"]
            )

        self.assertIsNone(claim(mode="full", path_filter=True))
        self.assertTrue(restricted())
        self.assertIsNone(claim(mode="managed", desktop_readiness="ready",
                                allowed_apps={"paths": ["/usr/bin/other"]}))
        self.assertTrue(restricted())
        self.assertIsNone(claim(mode="desktop"))
        self.assertTrue(restricted())
        job = claim(mode="desktop", path_filter=True)
        self.assertFalse(restricted())
        self.assertEqual(job["app_paths"], paths["linux"])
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
        self.assertEqual(self.admin.put(url, json=dict(config, app_paths=None)).status_code, 422)
        self.assertEqual(self.admin.put(url, json=config).json()["app_paths"], paths)

    @patch("server.workers.inference.model.step", return_value=({"actions": [], "result": "ok"}, []))
    def test_inference_admission(self, model_step):
        # Race this TestClient with the other process in the disposable stack.
        peer = httpx.Client(base_url="http://app:8787", trust_env=False)
        self.addCleanup(peer.close)

        def post(path, body, agent=None):
            headers = {"Authorization": "Bearer " + agent["token"]} if agent else {}
            # Keep all model calls inside the process with the mock.
            client = peer if path == "agent/claim" and agent["id"] % 2 else self.admin
            response = client.post("/api/" + path, headers=headers, json=body)
            response.raise_for_status()
            return response.json()

        self.configure()
        agents = [
            post("agents", dict(name=f"Capacity {i}", platform="linux"))
            for i in range(12)
        ]
        flow = post("workflows", dict(
            name="Capacity", plan={"steps": [{"name": "Read", "instructions": "Read"}]},
            agent_ids=[a["id"] for a in agents], require_approval=False, timeout=60,
        ))
        ids = [
            post(f"workflows/{flow['id']}/run", {"input": "sample"})["id"]
            for _ in agents
        ]

        def claim(agent):
            return post("agent/claim", {"platform": "linux"}, agent)["job"]

        def auth(job):
            return dict(id=job["id"], lease=job["lease"])

        def complete(agent, job):
            result = post("agent/step", dict(**auth(job), image="sample", feedback=""), agent)
            post("agent/finish", dict(**auth(job), result=result["result"], error=""), agent)

        with ThreadPoolExecutor(len(agents)) as workers:
            jobs = list(workers.map(claim, agents))
        active = [(a, j) for a, j in zip(agents, jobs) if j]
        self.assertEqual(len(active), 2)
        idle = agents[jobs.index(None)]
        self.assertIsNone(claim(idle))
        waiting = query(f"""SELECT id FROM runs WHERE workflow_id={flow['id']}
            AND status='queued' AND agent_id IS NULL AND lease IS NULL
            AND started_at IS NULL AND expires IS NULL AND deadline IS NULL ORDER BY id""")
        self.assertEqual(len(waiting), 10)
        first, second = active
        self.assertFalse(post("agent/heartbeat", auth(first[1]), first[0])["cancel"])
        complete(*first)
        resumed = claim(idle)
        self.assertEqual(resumed["id"], waiting[0]["id"])
        post(f"runs/{second[1]['id']}/cancel", {})
        next_job = claim(second[0])
        self.assertEqual(next_job["id"], waiting[1]["id"])
        self.assertIsNone(claim(first[0]))

        for agent, job in ((idle, resumed), (second[0], next_job)):
            while job:
                complete(agent, job)
                job = claim(agent)

        self.assertEqual(model_step.call_count, 11)
        rows = query(f"""SELECT id,status,
            (SELECT count(*) FROM audit WHERE run_id=runs.id AND action='run.started') AS starts
            FROM runs WHERE workflow_id={flow['id']} ORDER BY id""")
        self.assertEqual([row["id"] for row in rows], ids)
        for row in rows:
            self.assertEqual(row["starts"], 1)
            expected = "cancelled" if row["id"] == second[1]["id"] else "succeeded"
            self.assertEqual(row["status"], expected)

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
                allowed_apps=detected, desktop_readiness=ready,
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
        def version():
            return query(f"SELECT xmin::text FROM agents WHERE id={aid}")

        previous = version()
        self.assertIsNone(claim())
        self.assertEqual(previous, version())
        self.assertIsNone(claim("locked"))
        self.assertNotEqual(previous, version())
        query(f"UPDATE agents SET last_seen=now()-interval '10 seconds' WHERE id={aid} RETURNING id")
        previous = version()
        self.assertIsNone(claim("locked"))
        self.assertNotEqual(previous, version())
        self.assertIsNone(claim())
        self.assertEqual(self.admin.put(apps, json={"paths": ["/Other.app"]}).status_code, 405)
        self.configure()
        flow = create("workflows", name="Local access", skill_id=skill["id"], timeout=60,
                      require_approval=False, agent_ids=[aid])
        response = self.admin.post(f"/api/workflows/{flow['id']}/run", json={"input": "Read"})
        self.assertEqual(response.status_code, 202)
        for mode in ("full", "desktop"):
            for ready in ("locked", "unavailable", "app_missing"):
                body = dict(mode=mode, platform="macos", readiness=ready)
                self.assertIsNone(self.admin.post("/api/agent/claim", headers=auth, json=body).json()["job"])
            body = dict(mode=mode, platform="macos", readiness="ready", agent_version="999.0.0")
            self.assertEqual(self.admin.post("/api/agent/claim", headers=auth, json=body).json(),
                             {"job": None, "incompatible": True})
        self.assertIsNone(claim("locked"))
        self.assertIsNone(claim("unavailable"))
        self.assertIsNone(claim(detected={"paths": []}))
        self.assertEqual(self.admin.put(apps, json=selection).status_code, 405)
        legacy = dict(mode="managed", platform="macos", desktop_apps=selection, desktop_readiness="ready")
        self.assertEqual(self.admin.post("/api/agent/claim", headers=auth, json=legacy).status_code, 422)
        granted = [f"/Applications/Reader{i}.app" for i in range(8)]
        native = claim(detected={"paths": granted})
        self.assertEqual(native["app_paths"], granted)
        self.assertIsNone(claim())
        self.assertEqual(self.admin.put(apps, json=selection).status_code, 405)
        finish(native)
        self.assertIsNone(claim())
        self.assertEqual([r["worker_mode"] for r in query(
            f"SELECT worker_mode FROM runs WHERE agent_id={aid} ORDER BY id"
        )], ["desktop"])
        self.assertIsNone(claim(detected={"paths": []}))
        row = next(a for a in self.admin.get("/api/state").json()["agents"] if a["id"] == aid)
        self.assertEqual(row["approved_apps"], [])
        self.assertEqual(row["availability"], "no_apps")
        self.assertTrue(row["apps_reported_at"])
        self.assertNotIn("desktop_apps", row)

        result = self.admin.post("/api/agent/claim", headers=auth,
                                 json=dict(mode="full", platform="macos", readiness="ready"))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(reported(), "full")
        create("agents/" + str(aid) + "/rotate")
        self.assertIsNone(reported())

    @patch("server.workers.routes.LIMIT", 1)
    def test_trace(self):
        from server.integrations.openai import client
        from tests.unit.server.test_model import call, message, png, response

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
        self.assertEqual(events[-2]["details"]["failure_code"], "RATE_LIMIT")
        self.assertEqual(events[-1]["details"], dict(step=2, phase="execution", failure_code="RATE_LIMIT"))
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

        with patch.object(client.httpx, "post") as send:
            for text, code in [("HEADING_NOT_VISIBLE", "HEADING_NOT_VISIBLE"),
                               ("private-screen-text", "MODEL_BLOCKED")]:
                rid = self.admin.post(
                    f"/api/workflows/{flow['id']}/run", json={"input": "sample"}
                ).json()["id"]
                job = post("claim", platform="linux").json()["job"]
                send.return_value = response(message("BLOCKED: " + text))
                failed = post("step", id=rid, lease=job["lease"], image=png(), feedback="")
                self.assertEqual(failed.status_code, 502)
                run = self.admin.get(f"/api/runs/{rid}")
                self.assertEqual(run.json()["status"], "failed")
                history = self.admin.get(f"/api/runs/{rid}/events")
                provider, terminal = history.json()[-2:]
                self.assertEqual(provider["details"]["http_status"], 200)
                self.assertEqual(provider["details"]["failure_code"], code)
                self.assertEqual(terminal["details"], dict(step=1, phase="execution", failure_code=code))
                self.assertEqual(provider["request_id"], terminal["request_id"])
                self.assertNotIn("private-screen-text", history.text + run.text + failed.text)

        viewer = TestClient(app, headers=HEADERS)
        self.addCleanup(viewer.close)
        credentials = dict(username="traceviewer", password=os.environ["BOOTSTRAP_PASSWORD"])
        create("users", **credentials, role="viewer")
        viewer.post("/api/login", json=credentials).raise_for_status()
        restricted = viewer.get(f"/api/runs/{rid}/events").json()
        self.assertEqual(restricted[-1]["action"], "run.model_failed")
        self.assertTrue(all(e["action"].startswith("run.") and not e["details"] for e in restricted))
        self.assertNotIn("error", viewer.get(f"/api/runs/{rid}").json())

        # A failed terminal audit must roll back both the error and the lease release.
        rid = self.admin.post(f"/api/workflows/{flow['id']}/run", json={"input": "sample"}).json()["id"]
        job = post("claim", platform="linux").json()["job"]
        finish = dict(id=rid, lease=job["lease"], result="", error="private-agent-text")
        with patch("server.runs.lifecycle.audit", side_effect=RuntimeError("test rollback")):
            self.assertEqual(post("finish", **finish).status_code, 500)
        self.assertEqual(self.admin.get(f"/api/runs/{rid}").json()["status"], "running")
        self.assertEqual(post("finish", **finish).json(), {"status": "failed"})
        history = self.admin.get(f"/api/runs/{rid}/events")
        self.assertEqual(history.json()[-1]["details"],
                         dict(step=None, phase="execution", failure_code="AGENT_FAILED"))
        self.assertNotIn("private-agent-text", history.text)

        # A late response remains attributable but cannot release a decision.
        self.configure()
        with patch.object(client.httpx, "post") as send:
            late = self.admin.post(
                f"/api/workflows/{flow['id']}/run", json={"input": "cancel"}
            ).json()["id"]
            job = post("claim", platform="linux", mode="desktop").json()["job"]

            waiting = self.admin.post(
                f"/api/workflows/{flow['id']}/run", json={"input": "wait"}
            ).json()["id"]

            def cancel(*args, **kwargs):
                self.assertEqual(
                    self.admin.post(f"/api/runs/{late}/cancel", json={}).status_code,
                    200,
                )
                # The cancelled decision still occupies the only inference thread.
                self.assertIsNone(post("claim", platform="linux").json()["job"])
                return result

            send.side_effect = cancel
            self.assertEqual(
                post(
                    "step", id=late, lease=job["lease"], image=png(), feedback=""
                ).status_code,
                409,
            )
            self.assertEqual(post("claim", platform="linux").json()["job"]["id"], waiting)
            self.admin.post(f"/api/runs/{waiting}/cancel", json={}).raise_for_status()
            events = self.admin.get(f"/api/runs/{late}/events").json()
            self.assertEqual(
                [e["action"] for e in events][-3:],
                ["openai.requested", "run.cancelled", "openai.completed"],
            )

    def test_sso_settings(self):
        from server.core.controls import controls

        path = "/api/sso/settings"
        issuer = "https://login.microsoftonline.com/11111111-2222-3333-4444-555555555555/v2.0"
        original = self.admin.get(path).json()
        self.assertEqual(original["mode"], "environment")
        secret = "sample-private-value"
        data = dict(mode="custom", revision=original["revision"], issuer=issuer,
                    client_id="client", secret=secret, label="Company",
                    redirect="http://localhost:8787/api/sso/callback")
        guest = TestClient(app, headers=HEADERS, follow_redirects=False)
        self.addCleanup(guest.close)
        self.assertEqual(guest.get(path).status_code, 401)
        credentials = dict(username="localtest", password=os.environ["BOOTSTRAP_PASSWORD"])
        self.admin.post("/api/users", json=dict(**credentials, role="viewer")).raise_for_status()
        guest.post("/api/login", json=credentials).raise_for_status()
        self.assertEqual(guest.get(path).status_code, 403)
        self.assertEqual(guest.put(path, json=data).status_code, 403)
        with patch.object(controls, "sso_only", True):
            self.assertEqual(self.admin.put(path, json=data).status_code, 401)
        with patch.object(sso, "_discover") as discover:
            self.assertEqual(self.admin.put(path, json=dict(data, issuer="https://untrusted.example")).status_code, 422)
            discover.assert_not_called()
            discover.side_effect = ValueError()
            self.assertEqual(self.admin.put(path, json=data).status_code, 422)
            self.assertEqual(self.admin.get(path).json(), original)
            discover.side_effect = None
            discover.return_value = {"authorization_endpoint": issuer + "/authorize"}
            saved = self.admin.put(path, json=data)
            saved.raise_for_status()
            self.assertEqual(self.admin.put(path, json=data).status_code, 409)
            public = guest.get("/api/sso/config").json()
            self.assertEqual(public, dict(enabled=True, required=False, label="Company"))
            self.assertEqual(guest.post("/api/login", json=credentials).status_code, 200)
            admin = self.admin.get(path).json()
            self.assertNotIn("secret", admin)
            self.assertNotIn(secret, str(admin))
            self.assertNotIn(secret.encode(), query("SELECT encrypted FROM sso_settings")[0]["encrypted"])
            data.pop("secret")
            data.update(saved.json())
            self.assertEqual(self.admin.put(path, json=dict(data, client_id="other")).status_code, 422)
            result = self.admin.put(path, json=dict(data, label="Company login"))
            result.raise_for_status()
            self.assertEqual(discover.call_args.args[0].secret, secret)
            start = guest.get("/api/sso/start")
            self.assertEqual(start.status_code, 303)
            with patch.object(sso, "_redeem", return_value={"iss": issuer, "sub": "ui-user"}):
                state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
                self.assertEqual(guest.get("/api/sso/callback", params={"state": state, "code": "test"}).headers["location"], "/")
            self.assertTrue(guest.get("/api/me").json()["sso"])
            off = self.admin.put(path, json=dict(mode="disabled", **result.json()))
            off.raise_for_status()
            self.assertEqual(guest.get("/api/me").status_code, 401)
            self.assertFalse(guest.get("/api/sso/config").json()["enabled"])
            self.assertEqual(guest.get("/api/sso/start").status_code, 404)
            self.assertIsNone(query("SELECT encrypted FROM sso_settings")[0]["encrypted"])
            self.admin.put(path, json=dict(mode="environment", **off.json())).raise_for_status()
            self.assertNotIn(secret, str(query("SELECT details FROM audit WHERE action='sso.settings_updated'")))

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
        config = dict(provider="imap", label="Demo", imap_host="localhost",
                      imap_port="1", imap_username="demo", secret="fixture")
        self.addCleanup(query, "UPDATE mail_settings SET revision=0,encrypted_accounts=NULL RETURNING revision")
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

        self.admin.put("/api/settings/mail", json=dict(revision=0, connection=config)).raise_for_status()
        with patch.object(mail, "fetch") as fetch:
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
            other = dict(config, label="Second", imap_username="second", secret="private-value")
            self.admin.put("/api/settings/mail", json=dict(revision=1, connection=other)).raise_for_status()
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
            private = dict(rule, connection=config)
            saved = self.admin.post(flow + "/email", json=private)
            saved.raise_for_status()
            key = saved.json()["mailbox"]
            self.assertNotIn(key, (first["id"], second["id"]))
            boxes = self.admin.get("/api/state").json()["mailboxes"]
            owned = next(box for box in boxes if box.get("workflow_id") == 1)
            self.assertEqual(owned["id"], key)
            self.assertNotIn("secret", owned["connection"])
            self.assertIsNone(owned["checked_at"])
            fetch.side_effect = None
            fetch.return_value = ([], {"next": 1})
            triggers.poll_mail()
            self.assertIsNotNone(query("SELECT checked_at FROM mail_feed WHERE workflow_id=1")[0]["checked_at"])
            # Editing a rule or resubmitting unchanged settings must preserve
            # the saved credentials, connection revision and polling cursor.
            same = dict(rule, mailbox=key, connection_revision=owned["connection_revision"],
                        connection=dict(owned["connection"], provider="imap"))
            for change in (dict(rule, mailbox=key, subject="Revised"), same):
                result = self.admin.post(flow + "/email", json=change)
                result.raise_for_status()
                self.assertEqual(result.json()["mailbox"], key)
                feed = query("SELECT connection_revision,cursor FROM mail_feed WHERE workflow_id=1")
                self.assertEqual(feed, [dict(connection_revision=owned["connection_revision"],
                                             cursor={"next": 1})])
            edit = dict(rule, mailbox=key, connection_revision=owned["connection_revision"],
                        connection=dict(owned["connection"], provider="imap", label="Updated"))
            self.admin.post(flow + "/email", json=edit).raise_for_status()
            self.assertEqual(self.admin.post(flow + "/email", json=edit).status_code, 409)
            self.assertEqual(query("SELECT cursor FROM mail_feed WHERE workflow_id=1")[0]["cursor"], {"next": 1})
            def remove_during_check(cursor):
                self.admin.post(flow + "/email", json={"enabled": False}).raise_for_status()
                return [], {"next": 2}
            fetch.side_effect = remove_during_check
            triggers.poll_mail()
            self.assertFalse(query("SELECT 1 FROM mail_feed WHERE workflow_id=1"))
            self.admin.post(flow + "/email", json=private).raise_for_status()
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
            for table in ("pool", "schedules", "email_rules", "mail_feed"):
                self.assertFalse(query(f"SELECT 1 FROM {table} WHERE workflow_id=1"))

    def test_workflow_mail_isolation(self):
        self.configure()

        def create(path, **body):
            response = self.admin.post("/api/" + path, json=body)
            response.raise_for_status()
            return response.json()

        agent = create("agents", name="Inbox isolation", platform="linux")
        rules = {}
        for address in ("finance", "support"):
            flow = create(
                "workflows", name=address, timeout=120, require_approval=False,
                agent_ids=[agent["id"]],
                plan={"steps": [{"name": "Read", "instructions": "Check the report"}]},
            )
            wid = flow["id"]
            rule = dict(enabled=True, sender="reports@example.org", input_mode="subject")
            box = create(
                f"workflows/{wid}/email", **rule,
                connection=dict(provider="imap", label=address, imap_host="localhost",
                                imap_username=address, secret="inbox-only-fixture"),
            )
            rules[wid] = (address, box["mailbox"])

        def fetch(cursor):
            address = mail._raw("IMAP_USERNAME")
            message = dict(id="same", received=datetime.now(timezone.utc),
                           sender=rule["sender"], subject=address)
            return [message] if cursor else [], {"next": 1}

        with patch.object(mail, "fetch", side_effect=fetch):
            triggers.poll_mail()
            query("UPDATE mail_feed SET next_at=now() WHERE workflow_id IS NOT NULL RETURNING mailbox")
            triggers.poll_mail()
        first, second = rules
        denied = self.admin.post(f"/api/workflows/{second}/email",
                                 json=dict(rule, mailbox=rules[first][1]))
        self.assertEqual(denied.status_code, 409)
        self.assertNotIn("inbox-only-fixture", self.admin.get("/api/state").text)
        self.assertNotIn("inbox-only-fixture", self.admin.get("/api/audit").text)
        for wid, (address, _) in rules.items():
            jobs = query(f"SELECT id,input FROM runs WHERE workflow_id={wid} AND source='email'")
            self.assertEqual([job["input"] for job in jobs], [address])
            create(f"runs/{jobs[0]['id']}/cancel")
            self.admin.request("DELETE", f"/api/workflows/{wid}", json={}).raise_for_status()

    def test_registration_access_reset(self):
        agent = self.admin.post(
            "/api/agents", json=dict(platform="linux", name="Access reset")
        ).json()
        path = f"/api/agents/{agent['id']}"
        headers = {"Authorization": "Bearer " + agent["token"]}
        poll = dict(
            platform="linux", mode="managed", readiness="ready",
            desktop_readiness="ready", allowed_apps=dict(paths=["/bin/editor"]),
        )
        self.assertEqual(self.admin.post("/api/agent/claim", json=poll).status_code, 401)
        self.assertEqual(
            self.admin.post("/api/agent/claim", headers=headers, json=dict(poll, mode="full")).status_code,
            422,
        )
        self.admin.post("/api/agent/claim", headers=headers, json=poll).raise_for_status()
        self.admin.patch(path, json=dict(enabled=False)).raise_for_status()
        self.assertEqual(
            self.admin.post("/api/agent/verify", headers=headers, json=dict(platform="linux")).status_code,
            401,
        )
        self.admin.patch(path, json=dict(enabled=True)).raise_for_status()
        state = self.admin.get("/api/state").json()
        restored = next(a for a in state["agents"] if a["id"] == agent["id"])
        self.assertEqual(restored["approved_apps"], [])
        self.assertIsNone(restored["poll_mode"])
        self.assertFalse(restored["online"])
        self.admin.request("DELETE", path, json={}).raise_for_status()

    def test_workspace_resources_and_revocation(self):
        def post(path, **data):
            response = self.admin.post(path, json=data)
            response.raise_for_status()
            return response.json()["id"]

        source, target = [
            post("/api/workspaces", name=name) for name in ("Design", "Publishing")
        ]
        root = f"/api/workspaces/{source}"
        other = f"/api/workspaces/{target}"
        agent = post(root + "/agents", name="Editor", platform="linux")
        foreign = post(other + "/agents", name="Renderer", platform="linux")
        rejected = self.admin.post(
            root + "/pools", json=dict(name="Mixed", agent_ids=[agent, foreign])
        )
        self.assertEqual(rejected.status_code, 422)
        pid = post(root + "/pools", name="Local", agent_ids=[agent])
        budget = dict(cost_center="Design", monthly_budget=250)
        self.admin.put(root + "/budget", json=budget).raise_for_status()
        members = self.admin.get(root + "/members").json()
        self.assertEqual(members["computer_pools"], [
            dict(id=pid, name="Local", agent_ids=[agent])
        ])
        for key, value in budget.items():
            self.assertEqual(members["workspace"][key], value)
        for path, status in [(other, 404), (root, 200), (root, 404)]:
            response = self.admin.request("DELETE", path + f"/pools/{pid}", json={})
            self.assertEqual(response.status_code, status)

        sid = post(root + "/skills", name="Layout", instructions="Review headings")
        copied = post(root + f"/skills/{sid}/copy/{target}", name="Proof")
        self.assertNotEqual(copied, sid)
        skills = self.admin.get(other + "/state").json()["skills"]
        self.assertEqual(
            [(s["id"], s["name"], s["instructions"]) for s in skills],
            [(copied, "Proof", "Review headings")],
        )
        user = post("/api/users", username="proofreader", password="local-test-only!", role="viewer")
        self.admin.put(
            root + "/members/proofreader", json=dict(role="viewer", revision=1)
        ).raise_for_status()
        for version, status in [(1, 409), (2, 200)]:
            response = self.admin.request(
                "DELETE", root + f"/members/{user}?version={version}", json={}
            )
            self.assertEqual(response.status_code, status)
        self.assertNotIn(user, [m["id"] for m in self.admin.get(root + "/members").json()["members"]])

    def test_workspace_rename(self):
        created = self.admin.post("/api/workspaces", json={"name": "Design"}).json()
        root = f"/api/workspaces/{created['id']}"
        path = root + "/name"
        for name, status in [("   ", 422), ("x" * 65, 422), ("Default", 409)]:
            response = self.admin.put(path, json=dict(name=name, revision=1))
            self.assertEqual(response.status_code, status)
        response = self.admin.put(path, json=dict(name="  Research  ", revision=1))
        self.assertEqual(
            response.json(), {**created, "name": "Research", "revision": 2}
        )
        stale = self.admin.put(path, json=dict(name="Stale", revision=1))
        self.assertEqual(stale.status_code, 409)
        snapshot = self.admin.get(root + "/state").json()
        self.assertEqual(snapshot["access"]["workspace"]["name"], "Research")
        self.assertIn("Research", [w["name"] for w in snapshot["workspaces"]])
        self.assertIn("workspace.renamed", [a["action"] for a in snapshot["audit"]])

    def test_workspace_boundaries(self):
        from psycopg.errors import ForeignKeyViolation

        def create(name):
            r = self.admin.post("/api/workspaces", json={"name": name})
            r.raise_for_status()
            return "/api/workspaces/" + str(r.json()["id"])

        def submit(path, **data):
            r = self.admin.post(path, json=data)
            r.raise_for_status()
            return r.json()

        finance, hr = create("Finance"), create("HR")
        password = "local-test-only!"
        person = submit("/api/users", username="maya", password=password, role="viewer")
        uid = person["id"]
        browser = TestClient(app, headers=HEADERS)
        self.addCleanup(browser.close)
        browser.post(
            "/api/login", json=dict(username="maya", password=password)
        ).raise_for_status()
        denied = browser.get(hr + "/state")
        self.assertEqual(denied.status_code, 403)
        rid = denied.headers["X-Request-ID"]
        self.assertEqual(query(f"SELECT actor FROM audit WHERE request_id='{rid}'"), [{"actor": "maya"}])
        for path in (finance, hr):
            for view in ("state", "runs"):
                first = self.admin.get(path + "/" + view)
                second = self.admin.get(path + "/" + view)
                first.raise_for_status()
                second.raise_for_status()
                ids = [r.headers["X-Request-ID"] for r in (first, second)]
                rows = query(f"SELECT request_id,workspace_id,action FROM audit WHERE request_id IN ('{ids[0]}','{ids[1]}')")
                self.assertEqual(rows, [dict(request_id=ids[0], workspace_id=int(path.split("/")[-1]),
                                             action="access.state" if view == "state" else "access.run_history")])
        self.assertEqual(browser.get(finance + "/state").status_code, 403)

        def grant(role, rev):
            return self.admin.put(
                finance + "/members/maya", json=dict(role=role, revision=rev)
            )

        grant("viewer", 1).raise_for_status()
        self.assertEqual(grant("admin", 1).status_code, 409)
        self.assertEqual(
            self.admin.post(
                finance + "/members/1/suspend", json=dict(reason="test", revision=2)
            ).status_code,
            409,
        )
        for workspace in (finance, hr):
            denied = browser.put(
                workspace + "/name", json=dict(name="Unauthorized", revision=2)
            )
            self.assertEqual(denied.status_code, 403)
        self.assertEqual(browser.get(finance + "/members").status_code, 403)
        self.assertEqual(browser.get(finance + "/audit?export=csv").status_code, 403)
        self.assertEqual(
            browser.post("/api/workspaces", json={"name": "Test"}).status_code, 403
        )
        settings = finance + "/settings/openai"
        body = dict(model="gpt-6-luna", revision=1, api_key="sample-secret-hr01")
        self.assertNotIn("openai_key_suffix", browser.get(finance + "/state").json())
        self.assertEqual(browser.put(settings, json=body).status_code, 403)
        self.assertEqual(browser.post(settings + "/models", json={}).status_code, 403)
        machines, flows, runs = [], [], []
        for url, value in ((hr, "hr-only-marker"), (finance, "finance-only-marker")):
            agent = submit(url + "/agents", name="Desktop", platform="linux")
            machines.append(agent)
            skill = submit(url + "/skills", name="Extract", instructions=value)
            flow = submit(
                url + "/workflows",
                name="Invoice",
                skill_id=skill["id"],
                require_approval=True,
                timeout=60,
                agent_ids=[agent["id"]],
            )
            flows.append(flow)
            state = self.admin.get(url + "/state").json()
            self.assertFalse(state["openai_configured"])
            self.assertIsNone(state["openai_key_suffix"])
            denied = self.admin.post(url + f"/workflows/{flow['id']}/run", json={"input": value})
            self.assertEqual(denied.status_code, 409)
            if url == hr:
                self.configure(key=body["api_key"], root=hr)
            else:
                with patch("server.integrations.openai.settings.httpx.get") as get:
                    get.return_value.json.return_value = {"id": body["model"]}
                    self.assertEqual(self.admin.put(settings, json=body).status_code, 409)
                self.configure(body["model"], "sample-secret-fin1", root=finance)
                other = self.admin.get(hr + "/state").json()
                self.assertEqual(other["openai_key_suffix"], "hr01")
                self.assertEqual(other["openai_revision"], 2)
                self.assertEqual(other["model"], "gpt-6.2-sol")
            with patch("server.integrations.openai.settings.httpx.get") as get:
                get.return_value.json.return_value = {"data": [{"id": "workspace-model"}]}
                response = self.admin.post(url + "/settings/openai/models", json={})
                self.assertEqual(response.json(), {"models": ["workspace-model"]})
                expected = body["api_key"] if url == hr else "sample-secret-fin1"
                self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], f"Bearer {expected}")
            run = submit(url + f"/workflows/{flow['id']}/run", input=value)
            runs.append(run)
        rid = runs[1]["id"]
        detail = finance + f"/runs/{rid}"
        action = finance + f"/workflows/{flows[1]['id']}/run"
        for path in (
            finance + "/state",
            finance + "/state?since=",
            detail,
            detail + "/events",
            finance + "/runs",
            "/api/state",
        ):
            response = browser.get(path)
            response.raise_for_status()
            self.assertNotIn("hr-only-marker", response.text)
            self.assertNotIn("finance-only-marker", response.text)
        self.assertNotIn("input", browser.get(detail).json())
        self.assertEqual(browser.post(action, json={"input": "test"}).status_code, 403)
        self.assertEqual(
            browser.get(finance + f"/runs/{runs[0]['id']}/events").status_code, 404
        )
        self.assertNotIn("hr-only-marker", self.admin.get(finance + "/state").text)
        self.assertEqual(
            self.admin.post(
                finance + "/pools",
                json=dict(name="Foreign", agent_ids=[machines[0]["id"]]),
            ).status_code,
            422,
        )
        with self.assertRaises(ForeignKeyViolation), pool.connection() as c:
            c.execute(
                "INSERT INTO pool(workspace_id,workflow_id,agent_id) VALUES(%s,%s,%s)",
                (int(finance.split("/")[-1]), flows[1]["id"], machines[0]["id"]),
            )
        grant("auditor", 2).raise_for_status()
        export = browser.get(finance + "/audit?export=csv")
        export.raise_for_status()
        rid = export.headers["X-Request-ID"]
        matches = browser.get(finance + "/audit", params={"q": rid}).json()
        self.assertEqual([r["action"] for r in matches], ["access.export"])
        self.assertEqual(matches[0]["details"], {})
        self.assertNotIn("finance-only-marker", export.text)
        self.assertNotIn("hr-only-marker", export.text)
        self.assertNotIn("input", browser.get(detail).json())
        grant("operator", 3).raise_for_status()
        self.assertEqual(browser.get(detail).json()["input"], "finance-only-marker")
        submit(detail + "/cancel")
        personal = browser.post(action, json={"input": "first"}).json()
        queued = browser.post(action, json={"input": "second"}).json()
        agent_header = {"Authorization": "Bearer " + machines[1]["token"]}
        job = self.admin.post(
            "/api/agent/claim", json={"platform": "linux"}, headers=agent_header
        ).json()["job"]
        self.assertEqual(job["id"], personal["id"])
        from tests.unit.server.test_model import png

        with patch("server.workers.inference.model.step", side_effect=ModelError("offline")) as step:
            response = self.admin.post(
                "/api/agent/step", headers=agent_header,
                json=dict(id=job["id"], lease=job["lease"], image=png(), feedback=""),
            )
            self.assertEqual(response.status_code, 502, response.text)
            self.assertEqual(step.call_args.kwargs["api_key"], "sample-secret-fin1")
            self.assertEqual(step.call_args.kwargs["model"], "gpt-6-luna")
        personal = queued
        queued = browser.post(action, json={"input": "third"}).json()
        job = self.admin.post(
            "/api/agent/claim", json={"platform": "linux"}, headers=agent_header
        ).json()["job"]
        self.assertEqual(job["id"], personal["id"])
        submit(finance + f"/members/{uid}/suspend", reason="Transfer", revision=4)
        self.assertEqual(browser.get(finance + "/state").status_code, 403)
        for run, status in ((personal, "uncertain"), (queued, "cancelled")):
            self.assertEqual(
                self.admin.get(finance + f"/runs/{run['id']}").json()["status"], status
            )
        self.assertEqual(
            self.admin.post(
                "/api/agent/finish",
                headers=agent_header,
                json=dict(id=job["id"], lease=job["lease"], result="late", error=""),
            ).status_code,
            409,
        )
        self.admin.request(
            "DELETE", finance + f"/members/{uid}/suspension?version=5", json={}
        ).raise_for_status()
        browser.get(finance + "/state").raise_for_status()
        account = submit(
            finance + "/service-accounts", name="svc", workflow_id=flows[1]["id"]
        )
        invoke = action.removesuffix("run") + "invoke"

        def call(url, key):
            return browser.post(
                url,
                headers={"Authorization": "Bearer " + key},
                json={"input": "offline"},
            )

        self.assertEqual(call(invoke, account["token"]).status_code, 202)
        self.assertEqual(
            call(
                hr + f"/workflows/{flows[0]['id']}/invoke", account["token"]
            ).status_code,
            401,
        )
        service = finance + f"/service-accounts/{account['id']}"
        rotated = submit(service + "/rotate")
        self.assertEqual(call(invoke, account["token"]).status_code, 401)
        self.admin.request("DELETE", service, json={}).raise_for_status()
        self.assertEqual(call(invoke, rotated["token"]).status_code, 401)

    def test_workspace_entra_and_reviews(self):
        from time import time
        from server.auth import COOKIE

        tenant = "00000000-0000-0000-0000-000000000001"
        group = "00000000-0000-0000-0000-000000000002"
        issuer = f"https://login.microsoftonline.com/{tenant}/v2.0"
        claims = dict(
            iss=issuer, sub="sample-user", tid=tenant, groups=[group], exp=time() + 3600
        )
        browser = TestClient(app, headers=HEADERS)
        self.addCleanup(browser.close)

        def login(**changes):
            response = sso._sign_in({**claims, **changes})
            cookie = httpx.Cookies()
            from http.cookies import SimpleCookie

            for value in response.headers.getlist("set-cookie"):
                if value.startswith(COOKIE + "="):
                    cookie.set(COOKIE, SimpleCookie(value)[COOKIE].value)
            browser.cookies = cookie
            return browser.get("/api/workspaces").json()

        workspace = self.admin.post("/api/workspaces", json={"name": "People"}).json()[
            "id"
        ]
        root = f"/api/workspaces/{workspace}"
        self.assertEqual(login(), [])
        path = root + "/group-bindings/" + group
        with patch.dict(
            os.environ,
            dict(
                SSO_ISSUER=issuer,
                SSO_CLIENT_ID="client",
                SSO_CLIENT_SECRET="example",
                SSO_REDIRECT_URI="http://localhost:8787/api/sso/callback",
            ),
        ):
            self.admin.put(
                path, json=dict(name="HR-Operators", role="operator", revision=1)
            ).raise_for_status()
        self.assertEqual(login()[0]["permissions"], ["content", "run"])
        self.assertEqual(login(hasgroups=True), [])
        self.assertEqual(login(groups=[]), [])
        self.assertEqual(login(exp=time() - 1), [])
        self.assertEqual(login(tid="other"), [])
        login()
        me = browser.get("/api/me").json()
        self.admin.post(
            root + "/roles",
            json=dict(name="Compliance", permissions=["audit", "review"]),
        ).raise_for_status()
        self.admin.put(
            root + "/members/" + me["username"],
            json=dict(role="Compliance", revision=2, days=1),
        ).raise_for_status()
        self.assertEqual(
            login()[0]["permissions"], ["audit", "content", "review", "run"]
        )
        self.admin.post(
            root + f"/members/{me['id']}/suspend",
            json=dict(reason="offboarding", revision=3),
        ).raise_for_status()
        self.assertEqual(login(), [])
        self.admin.request(
            "DELETE", root + f"/members/{me['id']}/suspension?version=4", json={}
        ).raise_for_status()
        self.admin.request("DELETE", path + "?version=5", json={}).raise_for_status()
        self.assertEqual(login()[0]["permissions"], ["audit", "content", "review"])
        with pool.connection() as c:
            c.execute(
                "UPDATE workspace_memberships SET expires_at=now() WHERE user_id=%s",
                (me["id"],),
            )
        self.assertEqual(browser.get(root + "/state").status_code, 403)
