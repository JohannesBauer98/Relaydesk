"""One fixed close operation, shared by the CLI and the native workers."""

import unittest
from unittest.mock import Mock, call, patch

from agent.runtime.execution import computer
from agent.runtime.lease import Lease
from agent.runtime.options import ExecutionMode, WorkerOptions
from agent.runtime.worker import handle
from relaydesk_client.api import Api
from relaydesk_client.errors import ApiError, FocusChanged, Stop


class ApprovalCleanup(unittest.TestCase):
    def setUp(self):
        self.api = Mock(spec=Api)
        self.api.pause.return_value = "awaiting_approval"
        self.api.continuation.return_value = dict(status="running", timeout=12, cleanup_only=True)
        self.prepare = dict(actions=[], result="Example Domain")
        self.close = dict(actions=[dict(type="keypress", keys=["ctrl", "w"])],
                          result="Window cleanup", close_window=True)
        self.api.step.side_effect = [self.prepare, self.close]
        self.stop = Mock()
        self.stop.exists.return_value = False
        self.job = dict(id=1, kind="computer", lease="fixture", pause_for_approval=True,
                        timeout=30, remaining_steps=2, trace_actions=True)
        self.lease = Lease(self.api, self.job, self.stop)
        self.lease.notify = Mock()
        self.target = Mock(multi_app=True, full_desktop=False, focus=(1, 2),
                           shortcut_modifier="ctrl", can_close=True)
        self.target.capture.return_value = (b"example", 80, 60)

    def test_only_close_with_receipts(self):
        self.assertEqual(computer(self.target, self.lease), "Window cleanup")
        self.lease.notify.assert_called_with("Checking window for cleanup")
        self.assertEqual(self.api.step.call_args.args[0]["feedback"], "Window cleanup only.")
        self.target.act.assert_not_called()
        self.target.shortcut.assert_called_once_with("w")
        self.assertEqual(self.api.report_action.call_args_list, [
            call({**self.lease.auth, "step": 2, "index": 1, "phase": phase})
            for phase in ("started", "completed")
        ])

    def test_cli_still_reports_a_stopped_run(self):
        options = WorkerOptions(ExecutionMode.FULL_DESKTOP, self.stop)
        with patch("agent.desktop.full_desktop", side_effect=lambda lease: computer(self.target, lease)), patch("builtins.print"):
            self.assertEqual(handle(self.api, options, self.job, {}), 1)
        self.api.finish.assert_called_once()
        self.target.shortcut.assert_called_once_with("w")

    def test_cannot_send_an_approved_action(self):
        self.api.step.side_effect = [self.prepare, dict(actions=[dict(type="click", x=1, y=2)], result=None)]
        with self.assertRaisesRegex(Stop, "Only verified"):
            computer(self.target, self.lease)
        self.target.act.assert_not_called()
        self.target.shortcut.assert_not_called()

    def test_changed_frame(self):
        self.target.capture.side_effect = [(b"a", 80, 60), (b"b", 80, 60)]
        with self.assertRaisesRegex(Stop, "changed before cleanup"):
            computer(self.target, self.lease)
        self.api.step.assert_called_once()
        self.target.shortcut.assert_not_called()

    def test_existing_window(self):
        self.target.can_close = False
        with self.assertRaisesRegex(Stop, "pre-existing"):
            computer(self.target, self.lease)
        self.api.step.assert_called_once()
        self.target.shortcut.assert_not_called()

    def test_other_window_with_same_pixels(self):
        self.target.full_desktop = True
        self.target.multi_app = False
        def capture():
            self.target.focus = (1, self.target.capture.call_count)
            return b"example", 80, 60

        self.target.capture.side_effect = capture
        with self.assertRaisesRegex(Stop, "window changed"):
            computer(self.target, self.lease)
        self.target.shortcut.assert_not_called()

    def test_no_retry_after_loss_of_focus(self):
        self.target.shortcut.side_effect = FocusChanged("Focus lost")
        with self.assertRaises(FocusChanged):
            computer(self.target, self.lease)
        self.target.clear_focus.assert_not_called()
        self.assertEqual(self.api.report_action.call_args.args[0]["phase"], "failed")

    def test_invalid_cleanup_flags(self):
        client = Api("https://console.example/", "fixture")
        for reply in [dict(status="waiting", cleanup_only=True),
                      dict(status="running", timeout=8, cleanup_only=1)]:
            with patch.object(client, "post", return_value=reply), self.assertRaises(ApiError):
                client.continuation(self.lease.auth)
