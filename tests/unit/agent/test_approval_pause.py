"""Run the shared CLI and native worker loop without a window or network."""

import unittest
from unittest.mock import Mock, call, patch

from agent.runtime.execution import computer
from agent.runtime.lease import ApprovalEnded, Lease
from relaydesk_client.api import Api
from relaydesk_client.errors import ApiError, FocusChanged, Stop


class ApprovalPause(unittest.TestCase):
    def setUp(self):
        self.api = Mock(spec=Api)
        self.api.step.side_effect = [
            {"actions": [], "result": "Example Domain"},
            {"actions": [], "result": "Wikipedia"},
        ]
        self.api.pause.return_value = "awaiting_approval"
        self.api.continuation.side_effect = [
            {"status": "waiting"},
            {"status": "running", "timeout": 12},
        ]
        self.auth = {"id": 7, "lease": "fixture"}
        job = dict(self.auth, pause_for_approval=True, remaining_steps=2, timeout=30)
        stop = Mock()
        stop.exists.return_value = False
        self.lease = Lease(self.api, job, stop)
        self.lease.notify = Mock()
        self.target = Mock(
            multi_app=True, full_desktop=False, focus=("firefox", 1),
            shortcut_modifier="ctrl", can_close=True,
        )
        self.target.capture.side_effect = [(b"a", 50, 50), (b"b", 50, 50)]

    def test_wait_preserves_target_and_uses_a_fresh_observation(self):
        def waiting(seconds):
            self.assertEqual(self.lease.deadline, float("inf"))
            self.assertEqual(seconds, 2)
            self.target.capture.assert_called_once()
            self.api.step.assert_called_once()
            self.target.act.assert_not_called()

        self.lease.deadline = 130
        with patch.object(self.lease.halt, "wait", waiting), patch(
            "agent.runtime.lease.time.monotonic", return_value=100
        ):
            self.assertEqual(computer(self.target, self.lease), "Wikipedia")
            self.assertEqual(self.lease.deadline, 112)
        self.api.pause.assert_called_once_with(self.auth, "Example Domain", "YQ==")
        self.assertEqual(self.api.continuation.call_args_list, [call(self.auth)] * 2)
        first, second = [entry.args[0] for entry in self.api.step.call_args_list]
        self.assertIs(first["window_owned"], True)
        self.assertNotIn("can_close_window", first)
        self.assertNotIn("window_owned", second)
        self.assertTrue(second["can_close_window"])
        self.assertEqual(second["image"], "Yg==")
        self.assertEqual(second["lease"], first["lease"])
        self.target.clear_focus.assert_not_called()
        self.target.shortcut.assert_not_called()
        self.assertEqual(self.lease.notify.call_args_list, [
            call("Paused · Waiting for approval"), call("Running a job"),
        ])

    def test_stopped_request_does_not_send_another_frame(self):
        self.api.continuation.side_effect = [{"status": "stopped"}]
        with self.assertRaises(ApprovalEnded):
            computer(self.target, self.lease)
        self.target.capture.assert_called_once()
        self.api.step.assert_called_once()
        self.target.act.assert_not_called()

    def test_lost_lease_wins_over_concurrent_approval(self):
        def lost(auth):
            self.lease.halt.set()
            return {"status": "running", "timeout": 8}

        self.api.continuation.side_effect = lost
        with self.assertRaisesRegex(Stop, "lease lost"):
            computer(self.target, self.lease)
        self.api.step.assert_called_once()

    def test_cannot_close_a_window_in_preparation(self):
        self.api.step.side_effect = [{"result": "Ready", "actions": [], "close_window": True}]
        with self.assertRaisesRegex(Stop, "before approval"):
            computer(self.target, self.lease)
        self.api.pause.assert_not_called()
        self.target.shortcut.assert_not_called()

    def test_preparation_reports_current_ownership_after_opening_a_window(self):
        self.target.can_close = False
        self.target.act.side_effect = lambda _: setattr(self.target, "can_close", True)
        self.api.step.side_effect = [
            {"actions": [{"type": "keypress", "keys": ["ctrl", key]}], "result": None}
            for key in ("n", "W")
        ]
        with self.assertRaisesRegex(Stop, "before approval"):
            computer(self.target, self.lease)
        first, second = [entry.args[0] for entry in self.api.step.call_args_list]
        self.assertIs(first["window_owned"], False)
        self.assertIs(second["window_owned"], True)
        self.assertNotIn("can_close_window", second)
        self.target.act.assert_called_once_with({"type": "keypress", "keys": ["ctrl", "n"]})
        self.api.pause.assert_not_called()

    def test_focus_loss_never_falls_back_to_reselecting_an_app(self):
        self.api.continuation.side_effect = [{"status": "running", "timeout": 8}]
        self.target.verify_focus.side_effect = [None, FocusChanged("Focus lost")]
        with self.assertRaises(FocusChanged):
            computer(self.target, self.lease)
        self.target.clear_focus.assert_not_called()
        self.api.step.assert_called_once()

    def test_direct_desktop_cannot_switch_windows_during_capture(self):
        self.target.multi_app = False
        self.target.full_desktop = True
        self.api.continuation.side_effect = [{"status": "running", "timeout": 8}]

        def capture():
            self.target.focus = ("firefox", self.target.capture.call_count)
            return b"frame", 40, 40

        self.target.capture.side_effect = capture
        with self.assertRaisesRegex(Stop, "window changed"):
            computer(self.target, self.lease)
        self.api.step.assert_called_once()

    def test_invalid_continuation_does_not_grant_permission(self):
        client = Api("https://console.example/", "fixture")
        for reply in [{}, {"status": "approved"}, *(
            {"status": "running", "timeout": t} for t in (True, 0, 1801, "1")
        )]:
            with self.subTest(reply=reply), patch.object(client, "post", return_value=reply):
                with self.assertRaises(ApiError):
                    client.continuation(self.auth)
