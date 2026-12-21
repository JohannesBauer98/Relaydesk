"""Exercise the API across the actual Compose network. Only run via make integration."""

import concurrent.futures
import json
import os
import subprocess
import time
import unittest
from http.cookiejar import CookieJar
from pathlib import Path
from urllib import error, request

from scripts.trigger import sign

URL = os.environ["TEST_URL"]
PROJECT = os.environ["TEST_PROJECT"]
assert PROJECT.startswith("relaydesk-test-") and URL.startswith("http://127.0.0.1:")
PWD = (
    (Path(os.environ["RELAYDESK_CONFIG"]) / "app.env")
    .read_text()
    .split("BOOTSTRAP_PASSWORD=")[1]
    .strip()
)
AUTH = {"X-Relaydesk": "1"}


class Client:
    def __init__(self, username=None):
        self.opener = request.build_opener(request.HTTPCookieProcessor(CookieJar()))
        if username:
            self.call("login", {"username": username, "password": PWD})

    def call(self, path, data=None, expected=200, headers=AUTH, method=None):
        body = (
            data
            if isinstance(data, bytes)
            else json.dumps(data).encode()
            if data is not None
            else None
        )
        req = request.Request(
            URL + "/api/" + path,
            data=body,
            headers={"Content-Type": "application/json", **headers},
            method=method,
        )
        try:
            resp = self.opener.open(req, timeout=10)
        except error.HTTPError as ex:
            resp = ex
        with resp:
            assert resp.status == expected, (path, resp.status, expected)
            return json.load(resp)


def sql(statement):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-p",
            PROJECT,
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-At",
            "-U",
            "relaydesk",
            "-c",
            statement,
        ],
        text=True,
    ).strip()


def skill_file(sid, command="cat"):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-p",
            PROJECT,
            "exec",
            "-T",
            "app",
            command,
            f"/app/skills/skill-{sid}/SKILL.md",
        ],
        text=True,
    )


class EndToEnd(unittest.TestCase):
    def test_api(self):
        public = Client().call
        public("state", expected=401)
        public("login", {"username": "admin", "password": PWD}, 403, {})
        public("login", {"username": "admin", "password": "invalid"}, 401)
        admin = Client("admin").call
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
        self.assertEqual(op("state")["audit"], [])
        self.assertEqual(op("state")["hosts"], [])
        for client in (op, view):
            self.assertNotIn("openai_key_suffix", client("state"))
            client("settings/openai", dict(model="gpt-6-luna", revision=1), 403, method="PUT")
        op("hosts", dict(name="Blocked",max_starts=1,max_running=1),403)
        op("hosts/1", {}, 403, method="DELETE")
        op("agents/1/power", {"host_id":None},403)
        op("audit", expected=403)
        op("audit?export=csv", expected=403)
        denied = admin("audit?action=request.denied&actor=operator")
        self.assertEqual(denied[0]["details"]["http_status"], 403)
        self.assertEqual(denied[0]["target"], "/api/audit")
        op("users", dict(username="other", password=PWD, role="admin"), 403)
        admin("users/1", dict(role="viewer", enabled=False), 409, method="PATCH")
        admin("users/3", dict(role="viewer", enabled=False), method="PATCH")
        view("state", expected=401)
        a, b = [admin("agents", dict(name=n, platform="macos")) for n in ["A", "B"]]
        headers = [{"Authorization": "Bearer " + x["token"]} for x in (a, b)]
        extra = admin("agents", dict(name="Spare", platform="windows"))
        self.assertNotIn("mode", extra)
        op(f"agents/{extra['id']}/apps", {"paths": []}, 403, method="PUT")
        self.assertNotIn("desktop_apps", op("state")["agents"][0])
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
        verified = next(a for a in admin("state")["agents"] if a["id"] == extra["id"])
        self.assertIsNone(verified["last_seen"])
        self.assertIsNone(verified["poll_mode"])
        self.assertFalse(verified["online"])
        public("agent/claim", dict(platform="windows"), 403, bearer)
        public("agent/claim", dict(platform="linux"), 200, bearer)
        reported = next(a for a in op("state")["agents"] if a["id"] == extra["id"])
        self.assertEqual(reported["poll_mode"], "desktop")
        self.assertNotIn("desktop_apps", reported)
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
        updated = admin(path, dict(draft, agent_ids=[2], timeout=90), method="PUT")
        self.assertEqual(updated["agent_ids"], [2])
        self.assertEqual(updated["timeout"], 90)
        admin(path + "/webhook", {"enabled": True})
        admin(path, {}, method="DELETE")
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

        # Simulate a missing export before the Compose restart.
        skill_file(1, "rm")


class Persistence(unittest.TestCase):
    def test_restart(self):
        self.assertIn("Read headings", skill_file(1))
        state = Client("admin").call("state")
        self.assertEqual(len(state["runs"]), 14)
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
