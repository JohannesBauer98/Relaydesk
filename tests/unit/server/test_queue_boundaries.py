"""Denials and interruptions around lease admission and workflow changes."""

import asyncio
import unittest
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from server import power
from server.agents import service as agents
from server.agents.schemas import Agent
from server.power import scheduler
from server.runs import approvals, lifecycle, queueing
from server.skills import service as skills
from server.workers import inference, leases, routes
from server.workers.schemas import Poll, Step
from server.workflows import service as workflows
from server.workflows.schemas import Workflow
from server.workspaces import service as spaces


class QueueBoundaries(unittest.TestCase):
    def setUp(self):
        self.user = dict(id=2, username="sample", workspace_id=1)
        self.request = Record(headers={}, state=Record())
        db = patch.object(routes.pool, "connection")
        self.c = db.start().return_value.__enter__.return_value
        self.addCleanup(db.stop)
        self.result = self.c.execute.return_value

    def denied(self, status, fn, *args):
        with self.assertRaises(HTTPException) as caught:
            fn(*args)
        self.assertEqual(caught.exception.status_code, status)
        return caught.exception.detail

    def test_host_inventory_and_busy_computer(self):
        with self.assertRaises(ValidationError):
            power.Limits(max_starts=2, max_running=1)
        self.denied(401, power.poll, None, self.request)
        self.request.headers["authorization"] = "Bearer fixture"
        self.denied(
            422, power.poll, Record(targets=[Record(key="vm")] * 2), self.request
        )
        self.c.execute.assert_not_called()
        self.result.fetchone.side_effect = [None, dict(id=4)]
        with patch.object(power, "one"), patch.object(power, "audit") as audit:
            self.assertIn(
                "busy",
                self.denied(
                    409, power.configure, 4, power.Unlink(host_id=None), self.user
                ),
            )
            audit.assert_not_called()

    def test_no_repeated_power_failures_or_unapproved_dispatch(self):
        row = dict(
            phase="failed",
            command=None,
            owned_since=None,
            run_id=None,
            enabled=True,
            agent_id=2,
        )
        with patch.object(scheduler, "event") as event:
            scheduler.reconcile(self.c, row, None, {})
            event.assert_not_called()
            self.result.__iter__.return_value = [row]
            scheduler.expire()
            event.assert_called_once_with(self.c, row, "timeout", "failed")
        for enabled in (False, True):
            self.result.fetchall.return_value = [
                dict(
                    row,
                    phase=None,
                    target="vm",
                    online=False,
                    busy=False,
                    auto_resume=False,
                    auto_start=enabled,
                )
            ]
            inventory = {"vm": Record(key="vm", status="off", actions=["resume"])}
            with patch.object(scheduler, "demand") as demand:
                self.assertEqual(
                    scheduler.schedule(
                        self.c, dict(id=1, max_running=2, max_starts=1), inventory
                    ),
                    [],
                )
                demand.assert_not_called()

    def test_review_expiry_and_exhaustion(self):
        grant = dict(
            stage=1, fingerprint="fixture", remaining=0, rule=dict(mode="continue")
        )
        row = dict(
            id=5, status="queued", lease="active", expires=20, approval=grant, approval_until=10, workspace_id=1
        )
        self.result.fetchall.return_value = [row]
        with patch.object(approvals, "stop") as stop:
            approvals.expire(self.c)
            stop.assert_called_once_with(
                self.c, row, "Approval expired before dispatch."
            )
        row["status"] = "awaiting_approval"
        data = Record(stage=1, fingerprint="fixture", decision="approve")
        with (
            patch.object(
                approvals, "one", side_effect=[row, dict(t=10), row, dict(t=9)]
            ),
            patch.object(approvals, "identities"),
            patch.object(approvals, "rights", return_value={"approve"}),
            patch.object(approvals, "current_context", return_value=True),
            patch.object(approvals, "event"),
        ):
            self.denied(410, approvals.decide, 5, data, self.user)
            self.denied(409, approvals.decide, 5, data, self.user)
        with patch.object(lifecycle, "interrupt", return_value=[]):
            self.denied(409, lifecycle.cancel, 5, self.user)

    def test_retired_skill_cannot_be_edited_enabled_or_queued(self):
        with patch.object(
            queueing, "one", return_value=dict(enabled=True, kind="retired")
        ):
            self.denied(409, queueing.enqueue, self.c, 1, None, "sample")
        with patch.object(skills, "one", return_value=dict(plan=None, kind="retired")):
            self.denied(409, skills.save_skill, Mock(kind="computer"), "sample", 3)
        self.result.fetchone.side_effect = [dict(id=1), None]
        with (
            patch.object(workflows, "one", return_value=dict(enabled=False)),
            patch.object(workflows.triggers, "resume") as resume,
        ):
            self.denied(409, workflows.toggle_flow, 1, Record(enabled=True), self.user)
            resume.assert_not_called()

    def test_legacy_workflow_cannot_remove_approval_or_widen_platforms(self):
        data = Workflow(
            name="sample", agent_ids=[2], skill_id=3, require_approval=False, timeout=60
        )
        self.result.fetchall.return_value = [dict(id=2, platform="linux")]
        with patch.object(workflows.approvals, "validate"):
            gated = data.model_copy(update=dict(approval=Mock()))
            self.denied(422, workflows.save_workflow, gated, self.user)
        with (
            patch.object(workflows, "lock_idle"),
            patch.object(workflows, "current_skill"),
            patch.object(workflows, "save_plan", return_value=3),
            patch.object(
                workflows,
                "one",
                side_effect=[
                    dict(approval=True),
                    dict(approval=None),
                    dict(max_steps=20, loop_detection=2),
                    dict(app_paths={"macos": []}),
                ],
            ),
        ):
            self.assertIn(
                "approval",
                self.denied(409, workflows.save_workflow, data, self.user, 4),
            )
            self.assertIn(
                "platform",
                self.denied(409, workflows.save_workflow, data, self.user, 4),
            )

    def test_role_does_not_grant_content_or_bypass_identity_requirements(self):
        self.result.fetchone.return_value = None
        self.denied(409, spaces.protect_admins, self.c)
        with patch.object(spaces.sso, "settings", return_value=None):
            self.denied(409, spaces.bind, None, None, self.user)
        self.denied(401, spaces.invoke, 1, 2, None, self.request)
        with patch.object(spaces, "audit") as audit:
            spaces.role(spaces.Role(name="Audit", permissions={"audit"}), self.user)
            self.assertEqual(audit.call_args.kwargs["permissions"], ["audit"])

    def test_rename_keeps_registration_and_pool_survives_member_removal(self):
        with (
            patch.object(agents, "one", return_value=dict(platform="linux")),
            patch.object(agents, "revoke") as revoke,
            patch.object(agents, "audit") as audit,
            patch.object(agents, "record") as record,
        ):
            agents.update_agent(4, Agent(name="New name", platform="linux"), self.user)
            revoke.assert_not_called()
            self.result.fetchall.return_value = [dict(id=7)]
            self.result.fetchone.return_value = {"agent_id": 3}
            agents.delete_agent(4, self.user)
            record.assert_called_once()
            self.assertNotIn(
                "workflow.disabled", [c.args[2] for c in audit.call_args_list]
            )

    def test_verify_finish_heartbeat_and_parallel_claim(self):
        self.denied(401, routes.verify, None, self.request)
        self.denied(422, routes.finish, Record(result=" ", error=""), self.request)
        self.request.headers["authorization"] = "Bearer sample"
        agent = dict(
            id=3,
            connected=True,
            recent=False,
            workspace_id=1,
            platform="linux",
            approved_apps=[],
        )
        with patch.object(leases, "one", return_value=agent):
            leases.authenticate(self.c, self.request)
            self.assertEqual(self.request.state.actor, "agent:3")
            self.assertEqual(self.c.execute.call_args.args[1], (3,))
        with (
            patch.object(routes, "authenticate", return_value=agent),
            patch.object(routes.controls, "parallel", 2),
        ):
            self.result.fetchone.return_value = None
            self.assertEqual(
                routes.claim(Poll(platform="linux"), self.request), dict(job=None)
            )
            self.c.execute.assert_any_call("SELECT pg_advisory_xact_lock(481232)")

    def test_inference_denial_late_failure_and_legacy_close(self):
        data = Step(
            id=7, lease="fixture", image="sample", feedback="", browser_modifier="ctrl"
        )
        job = dict(
            workflow_id=2,
            workspace_id=1,
            steps=1,
            openai_model="sample",
            approval=None,
            input="sample",
            phase="execution", history=[],
        )
        self.result.fetchone.return_value = job
        with (
            patch.object(
                inference, "authenticate", return_value=dict(id=3, poll_mode="desktop")
            ),
            patch.object(inference, "reserve", side_effect=[False, True, True]),
            patch.object(inference, "interrupt") as interrupt,
            patch.object(
                inference, "credentials", return_value=("model", "fixture", 1)
            ),
            patch.object(inference, "one", return_value=dict(instructions="sample")),
            patch.object(inference, "audit") as audit,
            patch.object(inference.model, "step") as step,
        ):
            self.denied(409, inference.decide, data, self.request)
            interrupt.assert_called_once()
            step.assert_not_called()
            self.result.rowcount = 0
            step.side_effect = inference.model.ModelError("failed")
            self.denied(502, inference.decide, data, self.request)
            audit.assert_not_called()
            step.side_effect = None
            step.return_value = (dict(actions=[], result="ok", close_window=True), [])
            self.assertEqual(
                inference.decide(data, self.request),
                dict(actions=[], result="ok", close_browser=True),
            )


class SubmissionFailure(unittest.IsolatedAsyncioTestCase):
    async def test_executor_shutdown_releases_capacity(self):
        slots = asyncio.BoundedSemaphore(1)
        with (
            patch.object(routes, "slots", slots),
            patch.object(routes, "inference") as executor,
        ):
            executor.submit.side_effect = RuntimeError("shutdown")
            with self.assertRaises(RuntimeError):
                await routes.step(Record(id=8), None)
            self.assertFalse(slots.locked())
            self.assertFalse(routes.inflight)
