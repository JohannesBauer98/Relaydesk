"""Real host transport, API and queue with local provider doubles only."""

from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from host.__main__ import Target, poll
from relaydesk_client.api import Api
from tests.support.compose import URL, Client, sql


class Machine:
    actions = ("start", "resume", "suspend", "shutdown")

    def __init__(self):
        self.state = "suspended"
        self.operations = []

    def status(self):
        return self.state

    def perform(self, action):
        self.operations.append(action)
        self.state = {"resume": "running", "suspend": "suspended"}[action]


class Power(TestCase):
    def setUp(self):
        self.admin = Client("admin").call
        self.post = Client().call
        self.agent = self.admin(
            "agents",
            dict(name="Power worker " + self._testMethodName, platform="windows"),
        )
        self.aid = self.agent["id"]
        self.worker = {"Authorization": "Bearer " + self.agent["token"]}
        self.host = self.admin(
            "hosts",
            dict(
                name="Power host " + self._testMethodName, max_starts=1, max_running=2
            ),
        )
        self.hid = self.host["id"]
        self.headers = {"Authorization": "Bearer " + self.host["token"]}
        self.path = f"agents/{self.aid}/power"
        self.policy = dict(
            host_id=self.hid,
            target="vm",
            auto_start=True,
            auto_resume=True,
            idle_action="suspend",
            idle_minutes=1,
            startup_timeout=180,
        )
        self.flow = self.admin(
            "workflows",
            dict(
                name="Power test " + self._testMethodName,
                agent_ids=[self.aid],
                skill_id=1,
                timeout=60,
                require_approval=False,
            ),
        )["id"]

    def enqueue(self):
        return self.admin(f"workflows/{self.flow}/run", {"input": "Sample"}, 202)["id"]

    def claim(self, ready):
        return self.post(
            "agent/claim", dict(platform="windows", readiness=ready), 200, self.worker
        )["job"]

    def test_delete_host(self):
        path = f"hosts/{self.hid}"
        self.post(path, {}, 401, method="DELETE")
        self.post("agent/host", {"targets": []}, 200, self.headers)
        self.admin(path + "/enabled", {"enabled": False})
        self.assertEqual(self.admin(path, {}, method="DELETE"), {"id": self.hid})
        self.admin(path, {}, 404, method="DELETE")
        self.post("agent/host", {"targets": []}, 401, self.headers)
        self.assertNotIn(self.hid, [h["id"] for h in self.admin("state")["hosts"]])
        self.assertEqual(
            sql(f"SELECT count(*) FROM audit WHERE action='host.deleted' AND target='{self.hid}'"),
            "1",
        )

    def test_power(self):
        admin = self.admin
        api = Api(URL, self.host["token"])
        receipts = []
        machine = Machine()
        with patch("host.__main__.build", return_value=machine):
            target = Target("vm", dict(provider="parallels"))
        with ThreadPoolExecutor(max_workers=2) as executor:

            def tick():
                poll(api, {"vm": target}, executor, receipts)
                target.pending.result(timeout=3)

            tick()
            tick()
            self.assertNotIn(self.host["token"], str(admin("state")))
            self.post("agent/host", {"targets": []}, 401, self.worker)
            self.post("agent/claim", {"platform": "windows"}, 401, self.headers)
            self.post(self.path, self.policy, 401)
            admin(self.path, dict(self.policy, target="missing"), 409)
            admin(self.path, self.policy)
            admin(f"hosts/{self.hid}", {}, 409, method="DELETE")
            rid = self.enqueue()
            tick()
            tick()
            tick()
            self.assertEqual(machine.operations, ["resume"])
            self.assertEqual(admin("state")["power"][0]["phase"], "waiting")
            self.assertIsNone(self.claim("locked"))
            self.assertIsNone(self.claim(None))
            linked = next(a for a in admin("state")["agents"] if a["id"] == self.aid)
            self.assertEqual(linked["availability"], "unavailable")
            self.assertEqual(admin(f"runs/{rid}")["status"], "queued")
            job = self.claim("ready")
            self.assertEqual(job["id"], rid)
            tick()
            self.assertEqual(machine.operations, ["resume"])
            self.post(
                "agent/finish",
                dict(id=rid, lease=job["lease"], result="ok", error=""),
                200,
                self.worker,
            )
            tick()
            self.assertEqual(machine.operations, ["resume"])
            sql(
                f"UPDATE runs SET finished_at=now()-interval '2 minutes' WHERE id={rid}"
            )
            tick()
            self.assertEqual(machine.operations, ["resume", "suspend"])
            sql(f"UPDATE hosts SET last_seen=now()-interval '1 minute' WHERE id={self.hid}")
            self.assertEqual(admin("state")["power"][0]["phase"], "stopping")
            self.assertIsNone(self.claim("ready"))
            tick()
            tick()
            self.assertIsNone(admin("state")["power"][0]["phase"])
            events = admin(f"runs/{rid}/events")
            self.assertIn("run.power_requested", [e["action"] for e in events])
            # An independently started VM does not inherit ownership.
            machine.state = "running"
            tick()
            tick()
            second = self.enqueue()
            job = self.claim("ready")
            self.post(
                "agent/finish",
                dict(id=second, lease=job["lease"], result="ok", error=""),
                200,
                self.worker,
            )
            sql(
                f"UPDATE runs SET finished_at=now()-interval '2 minutes' WHERE id={second}"
            )
            tick()
            self.assertEqual(machine.operations, ["resume", "suspend"])
        self.admin(self.path, {"host_id": None})
        target.report.update(provider="wol", actions=["wake"], status="unknown")
        payload = dict(targets=[target.report])
        self.post("agent/host", payload, 200, self.headers)
        admin(self.path, self.policy, 409)
        admin(self.path, dict(self.policy, auto_resume=False, idle_action="none"))
        sql(f"UPDATE agents SET last_seen=NULL WHERE id={self.aid}")
        rid = self.enqueue()

        def race(_):
            return Client().call("agent/host", payload, 200, self.headers)["commands"]

        with ThreadPoolExecutor(5) as ex:
            commands = [cmd for group in ex.map(race, range(5)) for cmd in group]
        self.assertEqual([cmd["action"] for cmd in commands], ["wake"])
        admin(self.path, {"host_id": None}, 409)
        sql("UPDATE power SET deadline=now()-interval '1 second'")
        self.assertFalse(race(0))
        self.assertEqual(admin("state")["power"][0]["phase"], "timeout")
        self.assertFalse(race(0))
        admin(f"runs/{rid}/cancel", {})
        self.assertFalse(race(0))
        rid = self.enqueue()
        command = race(0)[0]
        self.post(
            "agent/host",
            dict(payload, receipts=[dict(id=command["id"], ok=False)]),
            200,
            self.headers,
        )
        self.assertEqual(admin("state")["power"][0]["phase"], "failed")
        admin(f"runs/{rid}/cancel", {})
        admin(f"hosts/{self.hid}/rotate", {})
        self.post("agent/host", payload, 401, self.headers)
        admin(f"hosts/{self.hid}/enabled", {"enabled": False})
        self.assertEqual(admin("state")["power"][0]["phase"], "offline")
        admin(self.path, {"host_id": None})

    def test_provider_matrix(self):
        """Start from the console inventory and stop at each real adapter's I/O boundary."""
        import json
        import subprocess

        from host.providers import PROVIDERS

        script = """
            import { providers, hostExample } from "./apps/console/features/computers/providers.js";
            console.log(JSON.stringify(Object.keys(providers).map(hostExample)));
        """
        examples = json.loads(
            subprocess.check_output(["node", "--input-type=module", "-e", script])
        )
        configs = [next(iter(example["targets"].values())) for example in examples]
        self.assertCountEqual([cfg["provider"] for cfg in configs], PROVIDERS)
        api = Api(URL, self.host["token"])
        for config in configs:
            provider = config["provider"]
            sql(f"UPDATE agents SET last_seen=NULL WHERE id={self.aid}")
            with (
                self.subTest(provider=provider),
                patch("host.providers.base.run") as cli,
                patch("host.providers.base.Remote._request") as remote,
                patch("host.providers.wake_on_lan.socket") as udp,
                patch("host.providers.tart.subprocess.Popen") as launch,
                patch.dict(
                    "os.environ",
                    PVE_TOKEN="fixture",
                    VC_LOGIN="fixture",
                    BMC_LOGIN="fixture",
                    BMC_PASSWORD="fixture",
                ),
                ThreadPoolExecutor(2) as executor,
            ):
                cli.return_value = {
                    "parallels": config.get("uuid", "") + " suspended",
                    "ipmi": "Chassis Power is off",
                    "hyperv": "Off",
                    "aws": "stopped",
                    "azure": '{"instanceView":{"statuses":[{"code":"PowerState/deallocated"}]}}',
                    "libvirt": "State: shut off\nManaged save: no",
                    "tart": '{"State":"stopped"}',
                }.get(provider)
                launch.return_value.wait.side_effect = subprocess.TimeoutExpired(
                    "tart", 1
                )
                remote.return_value = (
                    {"data": {"status": "stopped"}}
                    if provider == "proxmox"
                    else {"state": "POWERED_OFF"}
                )
                if provider == "redfish":
                    remote.return_value = {"PowerState": "Off"}
                target = Target("vm", config)
                receipts = []

                def tick():
                    poll(api, {"vm": target}, executor, receipts)
                    target.pending.result(timeout=3)

                tick()
                tick()
                self.admin(
                    self.path,
                    dict(
                        self.policy,
                        auto_start=provider != "parallels",
                        auto_resume=provider == "parallels",
                        idle_action="none",
                    ),
                )
                rid = self.enqueue()
                tick()
                self.assertIsNotNone(target.command)
                if provider == "wol":
                    udp.socket.return_value.__enter__.return_value.sendto.assert_called_once()
                elif provider == "tart":
                    launch.assert_called_once()
                elif provider == "redfish":
                    self.assertTrue(
                        any(x.args[0] == "POST" for x in remote.call_args_list)
                    )
                elif provider in ("proxmox", "vsphere"):
                    self.assertTrue(
                        any(
                            x.args[0] == "POST" and "start" in x.args[1]
                            for x in remote.call_args_list
                        )
                    )
                else:
                    expected = {
                        "parallels": "resume",
                        "ipmi": "power on",
                        "hyperv": "Start-VM",
                        "aws": "start-instances",
                        "azure": "start",
                        "libvirt": "start",
                    }[provider]
                    self.assertIn(expected, " ".join(cli.call_args.args))
                tick()
                job = self.claim("ready")
                self.assertEqual(job["id"], rid)
                self.post(
                    "agent/finish",
                    dict(id=rid, lease=job["lease"], result="ok", error=""),
                    200,
                    self.worker,
                )
                tick()
                self.admin(self.path, {"host_id": None})

    def test_pool_and_capacity(self):
        admin = self.admin
        second = admin("agents", dict(name="Second VM", platform="windows"))
        other = second["id"]
        admin(
            f"workflows/{self.flow}",
            dict(
                name="Mixed pool",
                agent_ids=[self.aid, other],
                skill_id=1,
                timeout=60,
                require_approval=False,
            ),
            method="PUT",
        )

        def target(key, stamp):
            return dict(
                key=key,
                provider="hyperv",
                actions=["start", "resume", "suspend"],
                status="off",
                fingerprint=stamp * 64,
            )

        targets = [target("vm", "a"), target("extra", "b")]

        def tick():
            return self.post("agent/host", dict(targets=targets), 200, self.headers)[
                "commands"
            ]

        tick()
        admin(self.path, self.policy)
        admin(f"agents/{other}/power", self.policy, 409)
        admin(f"agents/{other}/power", dict(self.policy, target="extra"))
        self.assertIsNone(self.claim("ready"))
        jobs = [self.enqueue(), self.enqueue()]
        self.assertFalse(tick())  # warm worker takes precedence
        sql(f"UPDATE agents SET last_seen=NULL WHERE id={self.aid}")
        admin(f"hosts/{self.hid}/limits", dict(max_starts=1, max_running=1))
        self.assertEqual(len(tick()), 1)
        self.assertFalse(tick())
        admin(f"hosts/{self.hid}/limits", dict(max_starts=2, max_running=2))
        self.assertEqual(len(tick()), 1)
        self.assertFalse(tick())
        self.assertEqual(
            {p["run_id"] for p in admin("state")["power"] if p["host_id"] == self.hid},
            set(jobs),
        )
        for rid in jobs:
            admin(f"runs/{rid}/cancel", {})
        admin(f"hosts/{self.hid}/enabled", {"enabled": False})
        post = dict(targets=targets)
        self.post("agent/host", post, 401, self.headers)
        for aid in (self.aid, other):
            admin(f"agents/{aid}/power", {"host_id": None})
