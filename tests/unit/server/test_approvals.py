import unittest

from pydantic import ValidationError

from server.runs.approvals import Approval, Decision, fingerprint, rights


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.rule = dict(
            action="Submit transfer",
            mode="simulate",
            instructions="EUR 4,820",
            reviewers=["user:2"],
            minutes=14,
            on_timeout="escalate",
            recipients=["group:" + "a" * 64],
            escalators=["user:3"],
        )

    def test_strict_windows_and_recipients(self):
        for changes in (
            {"minutes": True},
            {"minutes": 0},
            {"final_minutes": 1441},
            {"reviewers": []},
            {"recipients": []},
            {"recipients": ["user:2"]},
            {"on_timeout": "stop"},
            {"on_timeout": "approve"},
            {"mode": "shell"},
            {"instructions": " "},
            {"approvers": ["user:4"]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                Approval(**dict(self.rule, **changes))
        self.assertEqual(Approval(**self.rule).final_minutes, 15)
        with self.assertRaises(ValidationError):
            Decision(stage=1, decision="approve", fingerprint="")

    def test_stage_specific_rights(self):
        g = dict(requester=1, stage=1, rule=self.rule)
        group = self.rule["recipients"][0]
        self.assertEqual(rights(g, 1, {"user:2", "user:3", group}), [])
        self.assertEqual(rights(g, 2, {"user:2"}), ["approve", "reject"])
        self.assertEqual(rights(g, 3, {"user:3"}), ["escalate"])
        self.assertEqual(rights(g, 4, {group}), [])
        g["stage"] = 2
        self.assertEqual(rights(g, 1, {group}), [])
        self.assertEqual(rights(g, 2, {"user:2", "user:3"}), [])
        self.assertEqual(rights(g, 4, {group}), ["approve", "reject"])

    def test_binding(self):
        ctx = dict(
            id=2, agent_id=3, input="INV-2048", result="Verified", rule=self.rule
        )
        original = fingerprint(ctx)
        self.assertEqual(original, fingerprint(dict(reversed(list(ctx.items())))))
        for key in ctx:
            self.assertNotEqual(original, fingerprint({**ctx, key: None}))
        self.rule["instructions"] = "EUR 4,821"
        self.assertNotEqual(original, fingerprint(ctx))

    def test_preparation_fails_when_requester_is_gone(self):
        from unittest.mock import Mock, patch
        from server.runs import approvals

        c = Mock()
        with (
            patch.object(approvals, "context", return_value={"requester": None}),
            patch.object(approvals, "audit") as audit,
        ):
            self.assertEqual(approvals.prepare(c, 9, 1), {"status": "failed"})
            audit.assert_called_once_with(
                c, "system", "run.failed", 9, reason="Preparation context changed",
                phase="preparation", step=1, failure_code="PREPARATION_CHANGED",
            )

    def test_approval_exhaustion_and_expiry_do_not_release_instructions(self):
        from unittest.mock import Mock, patch
        from server.runs import approvals

        c = Mock()
        c.execute.return_value.rowcount = 0
        row = dict(id=9, workspace_id=1, approval=dict(approved_by=2, rule=self.rule))
        with (
            patch.object(approvals, "one", return_value=row),
            patch.object(approvals, "current_context", return_value=True),
            patch.object(approvals, "identities", return_value={"user:2"}),
            patch.object(approvals, "rights", return_value={"approve"}),
            patch.object(approvals, "stop") as stop,
            patch.object(approvals, "event") as event,
        ):
            for remaining, reason in [(0, "Decision budget exhausted"), (1, "Approval expired")]:
                job = dict(id=9, remaining_steps=remaining)
                self.assertFalse(approvals.resume(c, job))
                self.assertIn(reason, stop.call_args.args[2])
                self.assertNotIn("instructions", job)
            event.assert_not_called()
