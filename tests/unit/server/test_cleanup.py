"""Cleanup guards on the last preparation decision and the fresh observation."""

import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

from server.runs import cleanup
from server.workers import inference
from server.workers.schemas import Step


class WindowCleanup(unittest.TestCase):
    def setUp(self):
        self.data = Step(id=7, lease="fixture", image="example", feedback="", multi_app=True,
                         shortcut_modifier="ctrl", window_owned=True)
        self.c = Mock()
        self.row = dict(id=7, approval={"cleanup": {"state": "checking", "outcome": "action_rejected"}},
                        history=[{"actions": [], "close_guard": cleanup.observation(self.data)}])

    def test_preparation_marks_only_verified_windows(self):
        job = dict(workspace_id=1, workflow_id=7, steps=1, input="", history=[],
                   approval=None, phase="preparation", openai_model="fixture")
        self.c.execute.return_value.fetchone.return_value = job
        with (
            patch.object(inference.pool, "connection") as pool,
            patch.object(inference, "authenticate", return_value={"id": 2, "poll_mode": "managed"}),
            patch.object(inference, "reserve", return_value=True),
            patch.object(inference, "credentials", return_value=("model", "fixture", 1)),
            patch.object(inference, "one", return_value={"instructions": "Read title", "cleanup_enabled": True}),
            patch.object(inference, "audit"),
            patch.object(inference.model, "step", return_value=({"actions": [], "result": "Title"}, [])),
        ):
            pool.return_value.__enter__.return_value = self.c
            for owned in (True, False, None):
                inference.decide(self.data.model_copy(update={"window_owned": owned}), Mock())
                boundary = inference.one.call_args.args[2].obj[-1]
                self.assertEqual("close_guard" in boundary, bool(owned))
                self.assertNotIn(self.data.image, str(boundary))

    def test_guard_matches_all_fields(self):
        for change in ({"image": "new"}, {"multi_app": False, "full_desktop": True},
                       {"shortcut_modifier": "cmd"}, {"can_close_window": False}):
            with self.subTest(change=change), patch.object(cleanup, "end") as end:
                data = self.data.model_copy(update={"can_close_window": True, **change})
                self.assertIsNone(cleanup.step(self.c, self.row, data, 2, True))
                end.assert_called_once_with(self.c, self.row, "agent:2", "skipped")
        self.c.execute.assert_not_called()

    def test_wait_for_acknowledgement_and_no_replay(self):
        for state in ("pending", "issued"):
            self.row["approval"]["cleanup"]["state"] = state
            with self.assertRaises(HTTPException):
                cleanup.step(self.c, self.row, self.data, 2, True)
        self.c.execute.assert_not_called()

    def test_no_cleanup_on_approval_or_without_opt_in(self):
        row = dict(status="awaiting_approval", approval=dict(rule={}))
        self.assertFalse(cleanup.schedule(self.c, row, "action_rejected", "Reason", "fixture"))
        row["approval"].update(approved_by=1, rule={"close_on_timeout": True})
        self.assertFalse(cleanup.schedule(self.c, row, "approval_expired", "Expired", "system"))
        self.c.execute.assert_not_called()
