"""Approval boundaries with a synthetic worker and real PostgreSQL transactions."""

import concurrent.futures
import unittest
import time

from scripts.trigger import sign
from tests.support.compose import Client, PWD, sql


class Approvals(unittest.TestCase):
    def test_gate(self):
        admin = Client("admin").call
        agent = admin("agents", dict(name="Approval fixture", platform="linux"))
        auth = {"Authorization": "Bearer " + agent["token"]}
        worker = Client().call
        user = admin("users", dict(username="approvaluser", password=PWD, role="admin"))
        reviewer = Client("approvaluser").call
        uid = user["id"]
        rule = dict(
            action="Submit transfer",
            mode="continue",
            instructions="EUR 4,820.00 to Sample Ltd",
            reviewers=["user:1"],
            minutes=14,
            on_timeout="escalate",
            recipients=[f"user:{uid}"],
            escalators=[f"user:{uid}"],
            final_minutes=15,
        )
        config = dict(
            name="Approval fixture",
            agent_ids=[agent["id"]],
            plan=dict(steps=[dict(name="Prepare", instructions="Read only")]),
            timeout=180,
            require_approval=True,
            approval=rule,
        )
        admin(
            "workflows",
            dict(config, approval=dict(rule, reviewers=["user:999999"])),
            422,
        )
        wid = admin("workflows", config)["id"]
        path = f"workflows/{wid}"

        def claim():
            return worker("agent/claim", dict(platform="linux", approval_pause=True), 200, auth)["job"]

        lease = {}
        image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

        def resume():
            return worker("agent/continuation", lease, 200, auth)

        def complete():
            self.assertEqual(resume()["status"], "running")
            self.assertEqual(resume()["status"], "stopped")
            worker("agent/finish", dict(**lease, result="Done", error=""), 200, auth)

        def prepare(actor=reviewer, rid=None):
            if rid is None:
                rid = actor(path + "/run", dict(input="Invoice 2048"), 202)["id"]
            job = claim()
            self.assertEqual(job["instructions"], "Read only")
            self.assertEqual(job["id"], rid)
            self.assertTrue(job["pause_for_approval"])
            lease.update(id=rid, lease=job["lease"])
            pause = dict(**lease, result="Verified invoice", image=image)
            self.assertEqual(worker("agent/pause", pause, 200, auth)["status"], "awaiting_approval")
            worker("agent/pause", pause, 409, auth)
            worker("agent/finish", dict(**lease, result="Premature", error=""), 409, auth)
            self.assertFalse(worker("agent/heartbeat", lease, 200, auth)["cancel"])
            self.assertEqual(resume()["status"], "waiting")
            self.assertIsNone(claim())
            route = f"runs/{rid}"
            row = actor(route)
            self.assertEqual(row["status"], "awaiting_approval")
            return route, dict(
                stage=1, decision="approve", fingerprint=row["approval"]["fingerprint"]
            )

        # Ownership changes invalidate outstanding work even before the first claim.
        root = "workspaces/1/"
        account = admin(
            root + "service-accounts", dict(name="Gate service", workflow_id=wid)
        )
        rotate = root + f"service-accounts/{account['id']}/rotate"

        def invoke(token):
            return worker(
                root + path + "/invoke",
                dict(input="Invoice 2048"),
                202,
                {"Authorization": "Bearer " + token, "X-Relaydesk": "1"},
            )["id"]

        queued = invoke(account["token"])
        token = reviewer(rotate, {})["token"]
        self.assertEqual(admin(f"runs/{queued}")["status"], "cancelled")
        self.assertIsNone(claim())
        route, body = prepare(rid=invoke(token))
        admin(rotate, {})
        self.assertEqual(admin(route)["status"], "cancelled")
        admin(route + "/approval", body, 409)
        admin(root + f"service-accounts/{account['id']}", {}, method="DELETE")

        # Replays must never return worker output, rejection reasons or the proposal.
        secret = admin(path + "/webhook", {"enabled": True})["secret"]
        payload = b'{"input":"Invoice 2048"}'
        signature = sign(secret, "gate-1", payload)

        def hook():
            return worker(f"hooks/{wid}", payload, 202, signature)

        rid = hook()["id"]
        route, body = prepare(rid=rid)
        self.assertEqual(hook(), {"id": rid, "status": "awaiting_approval"})
        self.assertIn(rid, [r["id"] for r in admin("state")["my_requests"]])
        admin(route + "/approval", dict(body, decision="escalate"), 403)
        reviewer(route + "/approval", dict(body, decision="escalate"))
        reviewer(
            route + "/approval",
            dict(body, stage=2, decision="reject", reason="Mismatch"),
        )
        self.assertEqual(hook(), {"id": rid, "status": "action_rejected"})
        admin(path + "/webhook", {"enabled": False})

        route, body = prepare()
        decision = route + "/approval"
        self.assertIn(
            int(route.split("/")[1]),
            [r["id"] for r in admin("state")["action_requests"]],
        )
        reviewer(decision, body, 403)
        admin(decision, dict(body, fingerprint="0" * 64), 409)
        admin(route + "/review", dict(approve=True), 409)
        admin(path, config, 409, method="PUT")

        def race(_):
            try:
                admin(decision, body)
                return True
            except AssertionError as e:
                self.assertEqual(e.args[0][1], 409)
                return False

        with concurrent.futures.ThreadPoolExecutor(2) as ex:
            self.assertEqual(sum(ex.map(race, range(2))), 1)
        complete()
        admin(route + "/review", dict(approve=True))
        route, body = prepare()
        admin(route + "/approval", dict(body, decision="reject"), 422)
        admin(route + "/approval", dict(body, decision="reject", reason="Duplicate"))
        self.assertTrue(reviewer("state")["rejection_notices"])
        self.assertEqual(admin(route)["status"], "action_rejected")
        # A manual requester assigned to this stage can approve their own run.
        route, body = prepare(admin)
        rid = int(route.split("/")[1])
        state = admin("state")
        for key in ("my_requests", "action_requests"):
            item = next(row for row in state[key] if row["id"] == rid)
            self.assertEqual(item["reviewers"], ["user:1"])
        self.assertNotIn(rid, [r["id"] for r in reviewer("state")["my_requests"]])
        admin(route + "/approval", body)
        self.assertEqual(admin(route)["approval"]["approved_by"], 1)
        complete()
        admin(route + "/approval", body, 409)
        admin(route + "/review", dict(approve=True))
        state = admin("state")
        self.assertEqual(state["recent_requests"][0]["id"], rid)
        for key in ("my_requests", "action_requests"):
            self.assertNotIn(rid, [row["id"] for row in state[key]])
        route, body = prepare(admin)
        reviewer(route + "/approval", dict(body, decision="escalate"))
        reviewer(route + "/approval", body, 409)
        admin(route + "/cancel", {})
        reviewer(route + "/approval", dict(body, stage=2), 409)
        route, body = prepare(admin)
        rid = route.split("/")[1]
        sql(f"UPDATE runs SET approval_until=now()-interval '1 second' WHERE id={rid}")
        for _ in range(35):
            if admin(route)["approval"]["stage"] == 2:
                break
            time.sleep(0.2)
        self.assertEqual(admin(route)["approval"]["stage"], 2)
        reviewer(route + "/approval", dict(body, stage=2))
        complete()
        admin(route + "/review", dict(approve=True))
        route, body = prepare()
        rid = route.split("/")[1]
        sql(f"UPDATE runs SET approval_until=now()-interval '1 day' WHERE id={rid}")
        for _ in range(35):
            if admin(route)["status"] == "approval_expired":
                break
            time.sleep(0.2)
        self.assertEqual(admin(route)["status"], "approval_expired")
        admin(route + "/approval", body, 409)
        route, body = prepare()
        sql("UPDATE runs SET input='Changed' WHERE id=" + route.split("/")[1])
        admin(route + "/approval", body, 409)
        admin(route + "/cancel", {})
        rule.update(mode="continue", instructions="Read the approved report title")
        admin(path, config, method="PUT")
        route, body = prepare(admin)
        admin(route + "/approval", body)
        self.assertIsNone(claim())
        admin(route + "/approval", body, 409)
        self.assertLessEqual(resume()["timeout"], 180)
        worker("agent/finish", dict(**lease, result="Done", error=""), 200, auth)
        self.assertEqual(admin(route)["status"], "pending")
        self.assertIsNone(claim())
        admin(route + "/review", dict(approve=True))
        # A worker lost after dispatch has an ambiguous outcome. Never replay it.
        route, body = prepare()
        admin(route + "/approval", body)
        self.assertEqual(resume()["status"], "running")
        lost = lease.copy()
        sql(f"UPDATE runs SET expires=now()-interval '1 second' WHERE id={lost['id']}")
        for _ in range(35):
            if admin(route)["status"] == "uncertain":
                break
            time.sleep(0.2)
        self.assertEqual(admin(route)["status"], "uncertain")
        self.assertIsNone(claim())
        worker(
            "agent/finish",
            dict(id=lost["id"], lease=lost["lease"], result="Late", error=""),
            409,
            auth,
        )

        # Do not offer a decision if preparation has already spent the budget.
        for exhausted in ("steps=30", "deadline=clock_timestamp()+interval '0.95 seconds'"):
            rid = admin(path + "/run", dict(input="Budget"), 202)["id"]
            job = claim()
            self.assertEqual(job["id"], rid)
            lease.update(id=rid, lease=job["lease"])
            sql(f"UPDATE runs SET {exhausted} WHERE id={rid}")
            payload = dict(**lease, result="Too late", image=image)
            self.assertEqual(worker("agent/pause", payload, 200, auth)["status"], "failed")
            self.assertEqual(admin(f"runs/{rid}")["status"], "failed")
            self.assertEqual(resume()["status"], "stopped")

        # A direct workspace admin grant does not substitute for a mapped group.
        gid = "00000000-0000-0000-0000-000000000001"
        sql(f"""INSERT INTO group_role_bindings VALUES(1,'sample','finance','{gid}','Operations leads','reviewer');
        INSERT INTO identity_group_memberships VALUES(1,'sample','finance','{gid}',now()+interval '1 hour')""")
        group = next(
            p["key"]
            for p in admin("state")["approval_directory"]
            if p["name"] == "Operations leads"
        )
        rule.update(reviewers=[group])
        admin(path, config, method="PUT")
        route, body = prepare()
        admin(route + "/approval", body)
        sql(
            f"DELETE FROM identity_group_memberships WHERE external_id='{gid}' AND issuer='sample'"
        )
        self.assertEqual(resume()["status"], "stopped")
        self.assertEqual(admin(route)["status"], "approval_expired")
        # Stage one lost its only member. Automatic escalation still has a reviewer.
        route, body = prepare()
        admin(route + "/approval", body, 403)
        admin(route + "/cancel", {})
        blocked = dict(rule, on_timeout="stop", recipients=[], escalators=[])
        admin(path, dict(config, approval=blocked), method="PUT")
        admin(path + "/run", dict(input="No route"), 409)
        self.assertIsNone(claim())
        sql(
            f"DELETE FROM group_role_bindings WHERE external_id='{gid}' AND issuer='sample'"
        )
        # No-decision stop and automatic completion are independent switches.
        rule.update(
            mode="continue",
            reviewers=["user:1"],
            on_timeout="stop",
            recipients=[],
            escalators=[],
            notify=False,
        )
        config.update(require_approval=False)
        admin(path, config, method="PUT")
        route, body = prepare(admin)
        admin(route + "/approval", dict(body, decision="reject", reason="Wrong title"))
        self.assertNotIn(int(route.split("/")[1]), [r["id"] for r in admin("state")["recent_requests"]])
        route, body = prepare()
        admin(route + "/approval", body)
        complete()
        self.assertEqual(admin(route)["status"], "succeeded")
        route, body = prepare()
        sql(f"UPDATE runs SET expires=now()-interval '1 second' WHERE id={lease['id']}")
        self.assertTrue(worker("agent/heartbeat", lease, 200, auth)["cancel"])
        self.assertEqual(resume()["status"], "stopped")
        for _ in range(35):
            if admin(route)["status"] == "cancelled":
                break
            time.sleep(0.2)
        self.assertEqual(admin(route)["status"], "cancelled")
        route, body = prepare()
        admin(path, {"enabled": False}, method="PATCH")
        self.assertEqual(admin(route)["status"], "cancelled")
        admin(route + "/approval", body, 409)
        admin(path, {}, method="DELETE")
        admin("agents/" + str(agent["id"]), {}, method="DELETE")

    def test_window_cleanup(self):
        """Use a synthetic last preparation observation. Never call a model or a desktop."""
        import hashlib
        import json

        admin = Client("admin").call
        agent = admin("agents", dict(name="Cleanup fixture", platform="linux"))
        auth = {"Authorization": "Bearer " + agent["token"]}
        worker = Client().call
        config = dict(
            name="Close only the verified window", agent_ids=[agent["id"]],
            plan=dict(steps=[dict(name="Inspect", instructions="Read the title")]),
            timeout=180, require_approval=True,
            approval=dict(action="Protected", instructions="Never dispatched on denial",
                          mode="continue", reviewers=["user:1"], minutes=30, on_timeout="stop",
                          close_on_rejection=True, close_on_timeout=True),
        )
        wid = admin("workflows", config)["id"]
        path = f"workflows/{wid}"
        image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        guard = dict(image_hash=hashlib.sha256(image.encode()).hexdigest(), modifier="ctrl", multi_app=True)

        def run(case):
            rid = admin(path + "/run", {"input": "fixture"}, 202)["id"]
            route = f"runs/{rid}"
            job = worker("agent/claim", dict(platform="linux", approval_pause=True), 200, auth)["job"]
            self.assertEqual(job["id"], rid)
            lease = dict(id=rid, lease=job["lease"])

            def send(endpoint, expected=200, **values):
                return worker("agent/" + endpoint, {**lease, **values}, expected, auth)

            entry = {"actions": []}
            if case != "unowned":
                entry["close_guard"] = guard
            sql(f"UPDATE runs SET steps=1,history='{json.dumps([entry])}'::jsonb WHERE id={rid}")
            send("pause", image=image, result="Example Domain")
            rule = admin(route)["approval"]
            body = dict(stage=1, fingerprint=rule["fingerprint"], decision="reject", reason="Mismatch")
            if case == "approved":
                admin(route + "/approval", dict(body, decision="approve", reason=""))
                reply = send("continuation")
                self.assertEqual(reply["status"], "running")
                self.assertFalse(reply.get("cleanup_only"))
                self.assertNotIn("cleanup", admin(route)["approval"])
                self.assertEqual(send("finish", result="Wikipedia", error="")["status"], "pending")
                admin(route + "/review", dict(approve=True))
                return
            expected = "approval_expired" if case == "timeout" else "action_rejected"
            if case == "timeout":
                sql(f"UPDATE runs SET approval_until=now()-interval '1 second' WHERE id={rid}")
                for _ in range(35):
                    if admin(route)["status"] != "awaiting_approval":
                        break
                    time.sleep(0.2)
            else:
                admin(route + "/approval", body)
            admin(route + "/approval", dict(body, decision="approve"), 409)
            self.assertNotIn(rid, [item["id"] for item in admin("state")["action_requests"]])
            if case == "unowned":
                self.assertEqual(send("continuation")["status"], "stopped")
            else:
                self.assertEqual(admin(route)["status"], "running")
                self.assertEqual(admin(route)["approval"]["cleanup"]["state"], "pending")
                self.assertFalse(send("heartbeat")["cancel"])
                params = dict(multi_app=True, can_close_window=True, shortcut_modifier="ctrl",
                              image=image, feedback="fixture")
                send("step", 409, **params)
                reply = send("continuation")
                self.assertTrue(reply["cleanup_only"])
                self.assertLessEqual(reply["timeout"], 20)
                self.assertEqual(send("continuation")["status"], "stopped")
                send("finish", 409, result="Premature", error="")
                if case == "lost":
                    sql(f"UPDATE runs SET expires=now()-interval '1 second' WHERE id={rid}")
                    send("step", 409, **params)
                    for _ in range(35):
                        if admin(route)["status"] != "running":
                            break
                        time.sleep(0.2)
                elif case == "cancel":
                    admin(route + "/cancel", {})
                    send("step", 409, **params)
                elif case == "changed":
                    send("step", 409, **dict(params, image="changed"))
                else:
                    decision = send("step", **params)
                    self.assertTrue(decision["close_window"])
                    self.assertEqual(decision["actions"], [{"type": "keypress", "keys": ["ctrl", "w"]}])
                    send("step", 409, **params)
                    receipt = dict(step=2, index=1)
                    send("action", **receipt, phase="started")
                    send("action", 409, **receipt, phase="started")
                    send("finish", 409, result="Premature", error="")
                    if case == "failed":
                        send("action", **receipt, phase="failed")
                        send("finish", result="", error="Fixture error")
                    else:
                        send("action", **receipt, phase="completed")
                        self.assertEqual(send("finish", result="Window cleanup", error="")["run_status"], expected)
            result = admin(route)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["result"], "Example Domain")
            self.assertNotIn("approved_by", result["approval"])
            if case != "timeout":
                self.assertEqual(result["error"], "Mismatch")
            state = {"cancel": "interrupted", "lost": "interrupted", "changed": "skipped", "unowned": "skipped",
                     "failed": "failed"}.get(case, "closed")
            self.assertEqual(result["approval"]["cleanup"], dict(state=state, outcome=expected))
            names = [e["action"] for e in admin(route + "/events")]
            self.assertIn("run.cleanup_" + state, names)
            self.assertNotIn("run.approval_consumed", names)
            self.assertNotIn("run.succeeded", names)
            self.assertFalse(any(name.startswith("openai.") for name in names))
            self.assertTrue(send("heartbeat")["cancel"])
            send("finish", 409, result="Late", error="")

        for case in ("approved", "reject", "timeout", "changed", "unowned", "cancel", "lost", "failed"):
            with self.subTest(case=case):
                run(case)
        admin(path, {}, method="DELETE")
        admin("agents/" + str(agent["id"]), {}, method="DELETE")
