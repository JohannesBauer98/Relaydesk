"""Exercise the API across the actual Compose network. Only run via make integration."""

import concurrent.futures
import io
import json
import subprocess
import time
import unittest
import zipfile

from scripts.trigger import sign
from tests.support.compose import URL, PWD, Client, skill_file, sql


class EndToEnd(unittest.TestCase):
    def test_api(self):
        public = Client().call
        public("state", expected=401)
        download = "agents/downloads/"
        public(download + "cli?source=true", expected=401)
        public("login", {"username": "admin", "password": PWD}, 403, {})
        public("login", {"username": "admin", "password": "invalid"}, 401)
        owner = Client("admin")
        admin = owner.call
        admin(download + "unknown", expected=422)
        admin(download + "cli", expected=404)
        for target, entry in {
            "macos": "apps/agent/native/macos/build.sh",
            "windows": "apps/agent/native/windows/Relaydesk.csproj",
            "linux": "apps/agent/native/linux/relaydesk-agent",
            "cli": "agent.py",
        }.items():
            with owner.opener.open(f"{URL}/api/{download}{target}?source=true", timeout=10) as response:
                self.assertEqual(response.headers.get_filename(), f"Relaydesk-{target}-source.zip")
                self.assertEqual(response.headers.get_content_type(), "application/zip")
                with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
                    self.assertIsNone(archive.testzip())
                    with open("VERSION", "rb") as version:
                        self.assertEqual(archive.read("VERSION"), version.read())
                    self.assertEqual(json.loads(archive.read("relaydesk.json")),
                                     dict(target=target, version=admin("state")["server_version"], source=True))
                    self.assertIn(entry, archive.namelist())
                    self.assertIn("apps/agent/README.md", archive.namelist())
                    if target != "cli":
                        self.assertIn("apps/agent/native/README.md", archive.namelist())
                        self.assertIn("apps/console/vendor/LUCIDE-LICENSE.txt", archive.namelist())
                    self.assertIn("packages/relaydesk_client/api.py", archive.namelist())
                    self.assertFalse(any(name.startswith(("apps/server/server/", ".relaydesk/")) for name in archive.namelist()))
        self.assertEqual(sql("SELECT count(*) FROM audit WHERE action='access.agent_download' AND actor='admin'"), "4")
        self.assertTrue(admin("state")["openai_configured"])
        self.assertEqual(
            sql("SELECT has_table_privilege('rd_app','audit','DELETE')"), "f"
        )
        self.assertEqual(
            sql("SELECT rolsuper FROM pg_roles WHERE rolname='rd_app'"), "f"
        )
        events = admin("audit")
        self.assertEqual(admin("audit?before=" + str(events[0]["id"])), events[1:])
        for role in ["operator", "viewer"]:
            admin("users", dict(username=role, password=PWD, role=role))
        op = Client("operator").call
        view = Client("viewer").call
        self.assertEqual(view("state")["users"], [])
        view("runs/1/retry", {}, 403)
        self.assertEqual(op("state")["audit"], [])
        self.assertEqual(op("state")["hosts"], [])
        for client in (op, view):
            self.assertNotIn("openai_key_suffix", client("state"))
            self.assertEqual(client("state")["agent_packages"], [])
            client(download + "windows?source=true", expected=403)
            client("settings/openai/models", {}, 403, method="POST")
            client("settings/openai", dict(model="gpt-6-luna", revision=1), 403, method="PUT")
        op("hosts", dict(name="Blocked",max_starts=1,max_running=1),403)
        op("hosts/1", {}, 403, method="DELETE")
        op("agents/1/power", {"host_id":None},403)
        op("audit", expected=403)
        op("audit?export=csv", expected=403)
        denied = admin("audit?action=request.denied&actor=operator")
        self.assertEqual(denied[0]["details"]["http_status"], 403)
        self.assertEqual(denied[0]["target"], "/api/audit")
        op("workspaces/1/audit?export=csv", expected=403)
        denied = admin("audit?action=request.denied&actor=operator")
        self.assertEqual(denied[0]["target"], "/api/workspaces/{workspace_id}/audit")
        op("users", dict(username="other", password=PWD, role="admin"), 403)
        admin("users/1", dict(role="viewer", enabled=False), 409, method="PATCH")
        admin("users/3", dict(role="viewer", enabled=False), method="PATCH")
        view("state", expected=401)
        a, b = [admin("agents", dict(name=n, platform="macos")) for n in ["A", "B"]]
        headers = [{"Authorization": "Bearer " + x["token"]} for x in (a, b)]
        extra = admin("agents", dict(name="Spare", platform="windows"))
        self.assertNotIn("mode", extra)
        op(f"agents/{extra['id']}/apps", {"paths": []}, 405, method="PUT")
        self.assertNotIn("approved_apps", op("state")["agents"][0])
        computer_path = f"agents/{extra['id']}"
        edit = dict(name="Linux PC", platform="linux")
        op(computer_path, edit, 403, method="PATCH")
        op(computer_path, {}, 403, method="DELETE")
        admin(computer_path, dict(edit, name="A"), 409, method="PATCH")
        self.assertEqual(admin(computer_path, edit, method="PATCH")["platform"], "linux")
        bearer = {"Authorization": "Bearer " + extra["token"]}
        public("agent/verify", dict(platform="windows"), 403, bearer)
        public("agent/verify", dict(platform="linux"), 401, {"Authorization": "Bearer invalid"})
        self.assertEqual(public("agent/verify", dict(platform="linux"), 200, bearer), {"verified": True})
        version = admin("state")["server_version"]
        for reported_version, match in [(version, True), ("999.0.0", False)]:
            request = dict(platform="linux", agent_version=reported_version)
            self.assertEqual(public("agent/verify", request, 200, bearer),
                             dict(verified=match, compatible=match, server_version=version))
        public("agent/verify", dict(platform="linux", agent_version="invalid"), 422, bearer)
        public("agent/verify", dict(platform="windows", agent_version="999.0.0"), 403, bearer)
        events = sql(f"""SELECT string_agg(action,',' ORDER BY id) FROM audit
                         WHERE actor='agent:{extra["id"]}' AND workspace_id=1""")
        self.assertEqual(events, "request.denied,agent.verified,agent.verified,agent.incompatible,request.denied")
        verified = next(a for a in admin("state")["agents"] if a["id"] == extra["id"])
        self.assertIsNone(verified["last_seen"])
        self.assertIsNone(verified["agent_version"])
        self.assertIsNone(verified["poll_mode"])
        self.assertFalse(verified["online"])
        public("agent/claim", dict(platform="windows"), 403, bearer)
        public("agent/claim", dict(platform="linux"), 200, bearer)
        reported = next(a for a in op("state")["agents"] if a["id"] == extra["id"])
        self.assertEqual(reported["poll_mode"], "desktop")
        self.assertNotIn("approved_apps", reported)
        self.assertNotIn("desktop_readiness", reported)
        self.assertIsNone(reported["compatible"])
        for value, expected in [("999.0.0", False), (version, True)]:
            reply = public("agent/claim", dict(platform="linux", mode="full",
                           agent_version=value, readiness="locked"), 200, bearer)
            self.assertEqual(reply.get("incompatible", False), not expected)
            row = next(a for a in op("state")["agents"] if a["id"] == extra["id"])
            self.assertEqual((row["agent_version"], row["compatible"], row["availability"]),
                             (value, expected, "locked"))
        public("agent/claim", dict(platform="linux", agent_version="bad"), 422, bearer)
        bearer = {"Authorization": "Bearer " + admin(computer_path + "/rotate", {})["token"]}
        cleared = next(a for a in admin("state")["agents"] if a["id"] == extra["id"])
        self.assertIsNone(cleared["agent_version"])
        self.assertIsNone(cleared["availability"])
        skill = admin(
            "skills", dict(name="Search", instructions="Read headings")
        )
        data = dict(name="../Example", kind="computer", instructions="Read labels")
        sid = admin("skills", data)["id"]
        path = f"skills/{sid}"
        self.assertIn("Read labels", skill_file(sid))
        op(path, data, 403, method="PUT")
        op(path, {}, 403, method="DELETE")
        admin(path, dict(skill, kind="google"), 422, method="PUT")
        data.update(name="New", description="Check: labels", instructions="Read title")
        admin(path, data, method="PUT")
        self.assertEqual(
            skill_file(sid),
            f'---\nname: skill-{sid}\ndescription: "Check: labels"\n---\n\nRead title\n',
        )
        admin(path, {}, method="DELETE")
        with self.assertRaises(subprocess.CalledProcessError):
            skill_file(sid)
        admin(path, {}, 404, method="DELETE")
        config = dict(
            name="First",
            skill_id=skill["id"],
            agent_ids=[1, 2],
            require_approval=True,
            timeout=60,
        )
        flow = admin("workflows", config)
        admin("skills/1", {}, 409, method="DELETE")
        self.assertEqual(flow["agent_ids"], [1, 2])
        admin("workflows", config, 409)
        spare = dict(config, name="Spare flow", agent_ids=[extra["id"]])
        spare_flow = admin("workflows", spare)
        run_path = f"workflows/{spare_flow['id']}/run"
        active = admin(run_path, {"input": "active"}, 202)
        waiting = admin(run_path, {"input": "waiting"}, 202)
        desktop = dict(platform="linux", mode="desktop")
        public("agent/claim", dict(desktop, mode="browser"), 422, bearer)
        job = public("agent/claim", dict(platform="linux"), 200, bearer)["job"]
        self.assertEqual(job["id"], active["id"])
        admin(computer_path, {}, method="DELETE")
        self.assertEqual(admin(f"runs/{active['id']}")["status"], "uncertain")
        self.assertEqual(admin(f"runs/{waiting['id']}")["status"], "cancelled")
        public("agent/claim", dict(platform="linux"), 401, bearer)
        admin(computer_path, dict(enabled=True), 404, method="PATCH")
        admin(computer_path + "/rotate", {}, 404)
        admin("workflows", dict(spare, name="Removed"), 422)
        admin(f"workflows/{spare_flow['id']}", dict(enabled=True), 409, method="PATCH")
        self.assertEqual(len(admin("state")["agents"]), 2)
        replacement = admin("agents", edit)
        spare_path = f"workflows/{spare_flow['id']}"
        restored = admin(spare_path, dict(spare, agent_ids=[replacement["id"]]), method="PUT")
        self.assertFalse(restored["enabled"])
        admin(spare_path, dict(enabled=True), method="PATCH")
        admin(spare_path, {}, method="DELETE")
        flowpath = "workflows/1"
        for method in ("PUT", "DELETE"):
            op(flowpath, config, 403, method=method)
        draft = dict(config, name="Draft")
        path = "workflows/" + str(admin("workflows", draft)["id"])
        original = admin(path + "/run", {"input": "retry sample"}, 202)
        rid = original["id"]
        retry = f"runs/{rid}/retry"
        op(retry, {}, 409)
        sql(f"UPDATE runs SET status='failed',finished_at=now(),error='test failure' WHERE id={rid}")
        public(retry, {}, 401)
        admin(path, dict(enabled=False), method="PATCH")
        op(retry, {}, 409)
        admin(path, dict(enabled=True), method="PATCH")
        # A failed audit insert must roll back the new run and its deduplication key.
        sql("""CREATE FUNCTION reject_retry() RETURNS trigger LANGUAGE plpgsql AS $$
               BEGIN RAISE EXCEPTION 'synthetic audit failure'; END $$;
               CREATE TRIGGER reject_retry BEFORE INSERT ON audit
               FOR EACH ROW WHEN (NEW.action='run.queued' AND NEW.details ? 'retry_of')
               EXECUTE FUNCTION reject_retry()""")
        try:
            op(retry, {}, 500)
            self.assertIsNone(op(f"runs/{rid}")["retry_id"])
        finally:
            sql("DROP TRIGGER reject_retry ON audit; DROP FUNCTION reject_retry()")
        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            attempts = list(ex.map(lambda _: Client("operator").call(
                "workspaces/1/" + retry, {}, 202), range(2)))
        child = attempts[0]
        self.assertEqual(child["id"], attempts[1]["id"])
        self.assertNotEqual(child["id"], rid)
        self.assertEqual(child["retry_of"], rid)
        self.assertEqual(child["status"], "queued")
        self.assertEqual(child["actor"], "operator")
        self.assertIsNone(child["agent_id"])
        self.assertIsNone(child["approval"])
        for field in ("workflow_id", "workflow_version", "input"):
            self.assertEqual(child[field], original[field])
        parent = op(f"runs/{rid}")
        self.assertEqual(parent["retry_id"], child["id"])
        self.assertEqual(parent["status"], "failed")
        self.assertEqual(parent["error"], "test failure")
        events = admin(f"runs/{child['id']}/events")
        queued = [e for e in events if e["action"] == "run.queued"]
        self.assertEqual([e["details"]["retry_of"] for e in queued], [rid])
        self.assertNotIn("retry sample", json.dumps(events))
        op(f"runs/{child['id']}/cancel", {})
        op(f"runs/{child['id']}/retry", {}, 409)
        sql(f"UPDATE runs SET status='failed',input='' WHERE id={child['id']}")
        op(f"runs/{child['id']}/retry", {}, 409)
        updated = admin(path, dict(draft, agent_ids=[2], timeout=90), method="PUT")
        op(retry, {}, 409)
        self.assertEqual(updated["agent_ids"], [2])
        self.assertEqual(updated["timeout"], 90)
        # Convert one shared legacy workflow without affecting its sibling.
        plan = dict(steps=[
            dict(name="First action", instructions="Read headings"),
            dict(name="Second action", instructions="Close the window"),
        ], result="Return the headings")
        inline = dict(draft, plan=plan)
        del inline["skill_id"]
        op(path, inline, 403, method="PUT")
        admin(path, dict(inline, skill_id=1), 422, method="PUT")
        admin(path, dict(inline, plan=dict(steps=[])), 422, method="PUT")
        admin(path, dict(inline, plan=dict(plan, result="x" * 4000)), 422, method="PUT")
        owned = admin(path, inline, method="PUT")["skill_id"]
        self.assertNotEqual(owned, skill["id"])
        self.assertIn("Read headings\n\nClose the window\n\nReturn the headings", skill_file(owned))
        self.assertNotIn("Close the window", skill_file(skill["id"]))
        admin(f"skills/{owned}", data, 409, method="PUT")
        admin("workflows", dict(draft, name="Other", skill_id=owned), 409)
        plan["steps"].reverse()
        admin(path, dict(inline, name="First"), 409, method="PUT")
        self.assertIn("Read headings\n\nClose the window", skill_file(owned))
        self.assertEqual(admin(path, inline, method="PUT")["skill_id"], owned)
        self.assertIn("Close the window\n\nRead headings", skill_file(owned))
        admin(path + "/webhook", {"enabled": True})
        admin(path, {}, method="DELETE")
        self.assertFalse(any(s["id"] == owned for s in admin("state")["skills"]))
        admin(path, {}, 404, method="DELETE")
        admin(path, {"enabled": True}, 404, method="PATCH")
        admin(path + "/webhook", {"enabled": True}, 404)
        admin(path + "/run", {"input": "blocked"}, 404)
        self.assertEqual(len(admin("state")["workflows"]), 1)
        hook = admin(flowpath + "/webhook", {"enabled": True})["secret"]
        payload = {"input": "public test"}
        body = json.dumps(payload).encode()
        sig = sign(hook, "event-1", body)
        public(
            "hooks/1",
            body,
            401,
            sign(hook, "event-1", body, time.time_ns() // 1000000000 - 600),
        )
        public("hooks/1", body + b" ", 401, sig)
        public("hooks/1", body, 401, {**sig, "Idempotency-Key": "event-2"})
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            ids = list(
                ex.map(
                    lambda _: Client().call("hooks/1", body, 202, sig)["id"], range(12)
                )
            )
        self.assertEqual(len(set(ids)), 1)
        admin(flowpath, config, 409, method="PUT")
        admin(flowpath, {}, 409, method="DELETE")
        admin("skills/1", skill, 409, method="PUT")
        admin(flowpath, inline, 409, method="PUT")
        other = b'{"input":"changed"}'
        public("hooks/1", other, 409, sign(hook, "event-1", other))
        admin(flowpath + "/webhook", {"enabled": True})
        public("hooks/1", body, 401, sig)
        poll = {"platform": "macos", "mode": "desktop"}

        def claim(h):
            return Client().call("agent/claim", poll, 200, h)["job"]

        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            jobs = list(ex.map(claim, headers))
        self.assertEqual(jobs.count(None), 1)
        i = 1 - jobs.index(None)
        job = jobs[i]
        h = headers[i]
        auth = dict(id=job["id"], lease=job["lease"])
        self.assertFalse(public("agent/heartbeat", auth, 200, h)["cancel"])
        self.assertTrue(public("agent/heartbeat", auth, 200, headers[1 - i])["cancel"])
        self.assertIsNone(claim(h))
        public("agent/step", dict(**auth, image="fake", feedback=""), 409, headers[1 - i])
        public(
            "agent/step",
            dict(**auth, image="fake", feedback="", full_desktop=True, multi_app=True),
            422,
            h,
        )
        done = dict(**auth, result="Verified", error="")
        public("agent/finish", done, 409, headers[1 - i])
        public("agent/finish", done, 200, h)
        public("agent/finish", done, 409, h)
        self.assertEqual(admin("state")["pending"][0]["result"], "Verified")
        review = "runs/%s/review" % job["id"]
        op(review, {"approve": True}, 403)
        admin(review, {"approve": True})
        admin(review, {"approve": False}, 409)

        def launch():
            return op(flowpath + "/run", payload, 202)["id"]

        run = launch()
        self.assertEqual(claim(h)["id"], run)
        op(f"runs/{run}/cancel", {})
        self.assertTrue(
            public("agent/heartbeat", dict(id=run, lease="old"), 200, h)["cancel"]
        )
        ids = [launch() for _ in range(10)]
        with concurrent.futures.ThreadPoolExecutor(10) as ex:
            pair = [j for j in ex.map(claim, headers * 5) if j]
        self.assertEqual(len(pair), 2)
        self.assertEqual(sorted(j["id"] for j in pair), ids[:2])
        admin("agents/1/rotate", {})
        public("agent/claim", poll, 401, headers[0])
        sql(
            "UPDATE runs SET expires=now()-interval '10 seconds' WHERE status='running'"
        )
        for _ in range(15):
            if (
                sql(
                    "SELECT count(*) FROM runs WHERE status='uncertain' AND workflow_id=1"
                )
                == "2"
            ):
                break
            time.sleep(0.5)
        self.assertEqual(
            sql("SELECT count(*) FROM runs WHERE status='uncertain' AND workflow_id=1"),
            "2",
        )
        admin(flowpath, dict(enabled=False), method="PATCH")
        self.assertIsNone(claim(headers[1]))
        op(flowpath + "/run", payload, 409)
        op("password", dict(current=PWD, password=PWD + "new"))
        op("logout", {})
        op("state", expected=401)
        data = admin("state")
        for value in (PWD, a["token"], hook, job["lease"]):
            self.assertNotIn(value, json.dumps(data))
        self.assertIn("run.approved", [e["action"] for e in data["audit"]])
        self.assertEqual(admin("state?include_audit=false")["audit"], [])

        # Simulate a missing export before the Compose restart.
        skill_file(1, "rm")


class Persistence(unittest.TestCase):
    def test_restart(self):
        self.assertIn("Read headings", skill_file(1))
        state = Client("admin").call("state")
        self.assertEqual(len(state["runs"]), 16)
        child = next(r for r in state["runs"] if r["retry_of"])
        parent = next(r for r in state["runs"] if r["id"] == child["retry_of"])
        self.assertEqual(parent["retry_id"], child["id"])
        self.assertTrue(any(r["status"] == "approved" for r in state["runs"]))


class Timer(unittest.TestCase):
    def test_trigger(self):
        api = Client("admin").call
        path = "workflows/1"
        self.assertFalse(api("sso/config")["enabled"])
        api("sso/start", expected=404)
        settings = dict(
            enabled=True, cron="0 9 * * 1-5", timezone="Europe/Berlin", input="timer"
        )
        api(path + "/schedule", dict(settings, cron="invalid"), 422)
        api(path + "/schedule", dict(settings, timezone="Nowhere/Here"), 422)
        api(path + "/schedule", dict(settings, input="q" * 2001), 422)
        self.assertTrue(api(path + "/schedule", settings)["next_at"])
        # Workflow 1 is paused after EndToEnd. No catch-up on resume.
        sql("UPDATE schedules SET next_at=now()-interval '2 days'")
        api(path, {"enabled": True}, method="PATCH")
        self.assertEqual(sql("SELECT count(*) FROM schedules WHERE next_at>now()"), "1")
        # Simulate API downtime; expect just one catch-up.
        sql("UPDATE schedules SET next_at=now()-interval '2 days'")
        for _ in range(25):
            if sql("SELECT count(*) FROM runs WHERE source='schedule'") == "1":
                break
            time.sleep(0.2)
        self.assertEqual(sql("SELECT input FROM runs WHERE source='schedule'"), "timer")
        self.assertEqual(sql("SELECT count(*) FROM schedules WHERE next_at>now()"), "1")
        api(path + "/schedule", {"enabled": False})
        self.assertIsNone(api("state")["workflows"][0]["schedule"])
