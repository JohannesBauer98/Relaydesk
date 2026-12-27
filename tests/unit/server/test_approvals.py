import unittest

from pydantic import ValidationError

from server.runs.approvals import Approval, Decision, fingerprint, rights


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.rule = dict(
            action="Submit transfer",
            mode="continue",
            instructions="EUR 4,820",
            reviewers=["user:2"],
            minutes=14,
            on_timeout="escalate",
            recipients=["group:" + "a" * 64],
            escalators=["user:3"],
        )

    def test_strict_windows_and_recipients(self):
        for changes in (
            {"mode": "simulate"},
            {"mode": "desktop"},
            {"steps": [{"name": "Next", "instructions": "x" * 4000}]},
            {"steps": [{"name": "Next", "instructions": ""}]},
            {"steps": [{"name": "Next", "instructions": "Read"}] * 100},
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
        g = dict(requester=2, stage=1, rule=self.rule)
        group = self.rule["recipients"][0]
        self.assertEqual(rights(g, set()), [])
        self.assertEqual(rights(g, {"user:2"}), ["approve", "reject"])
        self.assertEqual(rights(g, {"user:3"}), ["escalate"])
        self.assertEqual(rights(g, {group}), [])
        g["stage"] = 2
        self.assertEqual(rights(g, {"user:2", "user:3"}), [])
        self.assertEqual(rights(g, {group}), ["approve", "reject"])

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
            self.assertIsNone(approvals.prepare(c, 9, 1))
            audit.assert_called_once_with(
                c, "system", "run.failed", 9, reason="Preparation context changed",
                phase="preparation", step=1, failure_code="PREPARATION_CHANGED",
            )

    def test_approval_exhaustion_and_expiry_do_not_release_instructions(self):
        from unittest.mock import Mock, patch
        from server.runs import approvals

        c = Mock()
        c.execute.return_value.rowcount = 0
        row = dict(id=9, workspace_id=1, status="awaiting_approval",
                   approval=dict(approved_by=2, rule=self.rule))
        with (
            patch.object(c.execute.return_value, "fetchone", return_value=row),
            patch.object(approvals, "current_context", return_value=True),
            patch.object(approvals, "identities", return_value={"user:2"}),
            patch.object(approvals, "rights", return_value={"approve"}),
            patch.object(approvals, "stop") as stop,
            patch.object(approvals, "event") as event,
        ):
            for remaining, reason in [(0, "Execution budget exhausted"), (1, "Approval expired")]:
                row["approval"]["remaining"] = remaining
                self.assertEqual(approvals.resume(c, 9, 1, "lease"), {"status": "stopped"})
                self.assertIn(reason, stop.call_args.args[2])
            event.assert_not_called()
