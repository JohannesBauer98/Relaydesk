"""Offline safety and contract checks. Never open a browser or touch a desktop."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from agent.desktop import Desktop, FullDesktop, Window
from agent.permissions.actions import validate
from agent.runtime.execution import computer
from agent.runtime.lease import Lease
from agent.runtime.options import ExecutionMode, WorkerOptions
from agent.runtime.worker import handle
from relaydesk_client.api import RefuseRedirects, origin
from relaydesk_client.errors import (
    ApiError,
    FocusChanged,
    StepStopped,
    Stop,
    model_failure,
)


class WorkflowLimits(unittest.TestCase):
    def setUp(self):
        self.target = Mock()
        self.target.capture.return_value = (b"screen", 20, 20)
        self.lease = Mock(auth={}, remaining_steps=30, loop_detection=3)
        self.click = {"type": "click", "x": 1, "y": 2, "button": "left"}
        self.action = {"result": None, "actions": [self.click]}
        self.lease.api.step.return_value = self.action

    def test_consecutive_screenshots_allow_visible_progress(self):
        self.lease.loop_detection = 2
        self.target.capture.side_effect = [(s, 20, 20) for s in (b"loading", b"loading", b"ready")]
        screenshot = {"result": None, "actions": [{"type": "screenshot"}]}
        self.lease.api.step.side_effect = [screenshot, screenshot, {"result": "ok"}]
        self.assertEqual(computer(self.target, self.lease), "ok")
        self.target.act.assert_not_called()

    def test_multi_step_loop_stops_before_next_request(self):
        self.target.capture.side_effect = [(s, 20, 20) for s in [b"a", b"b"] * 4]
        key = {"result": None, "actions": [{"type": "keypress", "keys": ["Enter"]}]}
        self.lease.api.step.side_effect = [self.action, key] * 3
        with self.assertRaisesRegex(Stop, "Loop detected after 3 consecutive cycles"):
            computer(self.target, self.lease)
        self.assertEqual(self.lease.api.step.call_count, 6)
        self.assertEqual(self.target.act.call_count, 6)

    def test_launcher_reselection_does_not_reset_consecutive_focus_failures(self):
        self.target.multi_app = True
        self.target.shortcut_modifier = None
        screen = (b"png", 20, 20)
        self.target.capture.side_effect = [
            FocusChanged(), screen, FocusChanged(), screen, FocusChanged(),
        ]
        with self.assertRaises(FocusChanged):
            computer(self.target, self.lease)
        self.assertEqual(self.target.clear_focus.call_count, 2)
        self.assertEqual(self.target.act.call_count, 2)

    def test_progress_and_different_clicks_break_repetition(self):
        self.target.capture.side_effect = [(s, 20, 20) for s in [b"a"] * 3 + [b"b"] * 4]
        changed = {"result": None, "actions": [dict(self.click, x=2)]}
        self.lease.api.step.side_effect = [self.action] * 4 + [changed, self.action, {"result": "ok"}]
        self.assertEqual(computer(self.target, self.lease), "ok")

    def test_disabled_detection_allows_result_above_old_cap(self):
        self.lease.loop_detection = 0
        self.lease.remaining_steps = 31
        self.lease.api.step.side_effect = [self.action] * 30 + [{"result": "ok"}]
        self.assertEqual(computer(self.target, self.lease), "ok")

    def test_budget_and_invalid_claim(self):
        self.lease.remaining_steps = 2
        with self.assertRaisesRegex(Stop, "step limit reached"):
            computer(self.target, self.lease)
        for size in (0, 201, True):
            self.lease.remaining_steps = size
            with self.assertRaisesRegex(Stop, "Invalid workflow"):
                computer(self.target, self.lease)
        self.assertEqual(self.lease.api.step.call_count, 2)


class GuardTests(unittest.TestCase):
    def test_no_remote_plaintext_or_embedded_user(self):
        for url in (
            "http://example.org",
            "https://a:b@example.org",
            "https://a/b",
            "file:///tmp",
            "http://localhost.example.org",
        ):
            with self.assertRaises(ValueError):
                origin(url)
        self.assertEqual(origin("http://127.0.0.1:8787/"), "http://127.0.0.1:8787")
        self.assertIsNone(RefuseRedirects().redirect_request())

    def test_model_errors_filter_proxy_bodies(self):
        message = model_failure(
            io.BytesIO(b'{"detail":"OpenAI request failed (HTTP 401)."}')
        )
        self.assertIn("401", message)
        for body in (b"secret", b'{"detail":"secret"}'):
            self.assertNotIn("secret", model_failure(io.BytesIO(body)))

    def test_managed_worker_rejects_unrestricted_job(self):
        options, api = (
            WorkerOptions(ExecutionMode.MANAGED_APPS, Mock()),
            Mock(),
        )
        options.stop_file.exists.return_value = False
        job = {"id": 1, "lease": "fake", "timeout": 30, "kind": "computer"}
        with patch("agent.workspace.workspace") as launch, patch("builtins.print"):
            self.assertEqual(handle(api, options, job, {}), 1)
        launch.assert_not_called()
        self.assertIn("explicit app permissions", api.finish.call_args.args[0]["error"])

    def test_direct_worker_rejects_restricted_job(self):
        options = WorkerOptions(ExecutionMode.FULL_DESKTOP, Mock())
        options.stop_file.exists.return_value = False
        api = Mock()
        job = {
            "id": 1,
            "lease": "fake",
            "timeout": 30,
            "kind": "computer",
            "app_paths": ["/bin/editor"],
        }
        with patch("agent.desktop.full_desktop") as launch, patch("builtins.print"):
            self.assertEqual(handle(api, options, job, {}), 1)
        launch.assert_not_called()
        self.assertIn("restrictions", api.finish.call_args.args[0]["error"])

    def test_terminated_lease_has_no_finish_call(self):
        options, api = WorkerOptions(ExecutionMode.SINGLE_APP, Mock(), app="Editor"), Mock()
        options.stop_file.exists.return_value = False
        job = {"id": 1, "lease": "fake", "timeout": 30, "kind": "computer"}
        with (
            patch(
                "agent.desktop.desktop",
                side_effect=StepStopped("Mocked model failure."),
            ),
            patch("builtins.print"),
        ):
            self.assertEqual(handle(api, options, job, {}), 1)
        api.finish.assert_not_called()

    def test_application_result_waits_for_cleanup(self):
        target = Mock(multi_app=True, shortcut_modifier="cmd", can_close=True)
        target.capture.return_value = (b"png", 20, 20)
        lease = Mock(auth={}, remaining_steps=30, loop_detection=3)
        lease.api.step.return_value = {"result": "sample", "close_window": True}
        self.assertEqual(computer(target, lease), "sample")
        target.shortcut.assert_called_once_with("w")
        target.shortcut.side_effect = Stop("Interrupted")
        with self.assertRaises(Stop):
            computer(target, lease)
        target.can_close = False
        with self.assertRaises(Stop):
            computer(target, lease)
        self.assertEqual(target.shortcut.call_count, 2)

    def test_keys_text_and_coordinates(self):
        invalid = [
            {"type": "type", "text": "a\tb"},
            {"type": "type", "text": "x" * 1001},
            {"type": "keypress", "keys": ["ctrl", "q"]},
            {"type": "keypress", "keys": ["Meta"]},
            {"type": "double_click", "x": 1, "y": 30},
            {"type": "click", "x": -1, "y": 0},
            {"type": "click", "x": 0, "y": 0, "button": "other"},
            {"type": "scroll", "x": 1, "y": 1, "scroll_x": 100000, "scroll_y": 0},
            {"type": "shell"},
        ]
        for action in invalid:
            with self.assertRaises(Stop):
                validate(action, 40, 30)
        validate({"type": "type", "text": "München"}, 40, 30)
        validate({"type": "keypress", "keys": ["ArrowUp"]}, 40, 30)

    def test_stop_file(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "stop"
            lease = Lease(Mock(), {"id": 2, "lease": "test", "timeout": 30}, f)
            lease.check()
            f.touch()
            with self.assertRaises(Stop):
                lease.check()

    def test_heartbeat_invalidates_lease(self):
        for error in (None, ApiError("offline")):
            api = Mock()
            api.heartbeat.side_effect = error
            api.heartbeat.return_value = True
            f = Mock()
            f.exists.return_value = False
            lease = Lease(api, {"id": 2, "lease": "test", "timeout": 30}, f)
            with patch.object(lease.halt, "wait", side_effect=[False, True]):
                lease.monitor()
            with self.assertRaises(Stop):
                lease.check()


class DirectDesktopTests(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.lease = Mock(auth={}, remaining_steps=30, loop_detection=3)
        self.target = FullDesktop(self.driver, self.lease)
        self.target.focus = (7, 2)
        self.target.bounds = (1200, 900)
        self.target.size = (600, 450)
        self.driver.foreground.return_value = self.target.focus

    def test_shortcuts_use_the_platform_without_app_names(self):
        for platform, modifier in (
            ("darwin", "cmd"),
            ("win32", "ctrl"),
            ("linux", "ctrl"),
        ):
            with patch("sys.platform", platform):
                self.assertEqual(self.target.shortcut_modifier, modifier)
                self.target.act({"type": "keypress", "keys": [modifier, "a"]})
                self.driver.shortcut.assert_called_with("a")
        self.target.focus = (None, None)
        self.assertIsNone(self.target.shortcut_modifier)

    def test_focus_change_requests_fresh_image_without_replay(self):
        self.target.capture = Mock(side_effect=[(b"first", 30, 20), (b"next", 30, 20)])
        self.driver.foreground.return_value = (8, 3)
        self.lease.api.step.side_effect = [
            {"actions": [{"type": "type", "text": "never sent"}], "result": None},
            {"actions": [], "result": "reassessed"},
        ]
        self.assertEqual(computer(self.target, self.lease), "reassessed")
        self.driver.type_text.assert_not_called()
        first, second = self.lease.api.step.call_args_list
        self.assertNotEqual(first.args[0]["image"], second.args[0]["image"])
        self.assertIn("skipped", second.args[0]["feedback"])
        self.lease.report.assert_called_with("failed", step=1, index=1)

    def test_focus_changes_are_bounded(self):
        self.target.capture = Mock(return_value=(b"png", 30, 20))
        self.driver.foreground.return_value = (8, 3)
        self.lease.api.step.return_value = {
            "actions": [{"type": "keypress", "keys": ["Enter"]}],
            "result": None,
        }
        with self.assertRaises(FocusChanged):
            computer(self.target, self.lease)
        self.assertEqual(self.target.capture.call_count, 3)
        self.driver.key.assert_not_called()

    def test_lost_focus_never_closes_another_window(self):
        self.target.owned.add(self.target.focus)
        self.driver.foreground.return_value = (7, 42)
        self.target.capture = Mock(return_value=(b"png", 30, 20))
        self.lease.api.step.side_effect = [
            {"actions": [], "result": "not final", "close_window": True},
            {"actions": [], "result": "reassessed"},
        ]
        self.assertEqual(computer(self.target, self.lease), "reassessed")
        self.driver.shortcut.assert_not_called()
        self.assertEqual(self.target.capture.call_count, 2)

    def test_partial_text_stops_without_retry(self):
        self.target.capture = Mock(return_value=(b"png", 30, 20))
        self.driver.foreground.side_effect = [(7, 2), (8, 3)]
        self.lease.api.step.return_value = {
            "actions": [{"type": "type", "text": "x" * 17}],
            "result": None,
        }
        with self.assertRaisesRegex(Stop, "partial"):
            computer(self.target, self.lease)
        self.driver.type_text.assert_called_once_with("x" * 16)
        self.target.capture.assert_called_once()

    def test_wait_stops_on_cancel_and_timeout(self):
        self.lease.check.side_effect = [None, Stop("cancelled")]
        with self.assertRaisesRegex(Stop, "cancelled"):
            self.target.wait_for(lambda: False, "timeout")
        self.lease.check.side_effect = None
        with self.assertRaisesRegex(Stop, "timeout"):
            self.target.wait_for(lambda: False, "timeout", timeout=0)

    def test_same_keyboard_window_permits_input_through_suggestions(self):
        self.driver.foreground.return_value = (7, 2)
        self.target.act({"type": "type", "text": "https://example.org"})
        self.target.act({"type": "keypress", "keys": ["enter"]})
        self.driver.key.assert_called_once_with("Enter")
        self.driver.current.assert_not_called()
        self.driver.foreground.return_value = (8, 4)
        with self.assertRaises(Stop):
            self.target.act({"type": "keypress", "keys": ["enter"]})
        self.driver.key.assert_called_once()

    def test_same_process_window_change_blocks_stale_input(self):
        self.driver.foreground.return_value = (7, 3)
        for action in [
            dict(type="type", text="sample"), dict(type="keypress", keys=["Enter"]),
            dict(type="move", x=1, y=2), dict(type="click", x=1, y=2, button="left"),
            dict(type="scroll", x=1, y=2, scroll_y=1, scroll_x=0),
        ]:
            with self.subTest(action=action), self.assertRaises(FocusChanged):
                self.target.act(action)
        self.driver.key.assert_not_called()
        self.driver.type_text.assert_not_called()
        self.driver.move.assert_not_called()
        self.driver.click.assert_not_called()
        self.driver.scroll.assert_not_called()

    def test_separate_focus_changes_recover_after_successful_input(self):
        self.target.capture = Mock(return_value=(b"png", 30, 20))
        self.driver.foreground.side_effect = [(7, 3), (7, 3), (7, 2), (7, 3), (7, 2)]
        key = {"actions": [{"type": "keypress", "keys": ["Enter"]}], "result": None}
        self.lease.api.step.side_effect = [key] * 5 + [{"result": "ok"}]
        self.assertEqual(computer(self.target, self.lease), "ok")
        self.assertEqual(self.driver.key.call_count, 2)

    def test_same_process_switch_during_capture_discards_the_first_frame(self):
        with patch.dict("sys.modules", {"PIL": Mock()}):
            self.driver.foreground.side_effect = [(7, 2), (7, 3), (7, 3)]
            self.driver.screen.side_effect = [
                (Mock(), (10, 10)), (Mock(size=(20, 20)), (20, 20))
            ]
            self.target.capture()
            self.assertEqual(self.target.focus, (7, 3))
            self.assertEqual(self.driver.screen.call_count, 2)

    def test_screen_coordinates_and_cancellation(self):
        self.driver.handles.return_value = {2}
        self.target.act({"type": "click", "x": 20, "y": 10})
        self.driver.click.assert_called_once_with(40, 20, False, False)
        self.assertFalse(self.target.can_close)
        with self.assertRaises(Stop):
            self.target.shortcut("w")
        self.lease.check.side_effect = Stop("Cancelled")
        with self.assertRaises(Stop):
            self.target.act({"type": "click", "x": 20, "y": 10})
        self.driver.click.assert_called_once()

    def test_verify_new_window_and_close(self):
        self.driver.handles.return_value = {2}
        old = self.target.focus
        new = (7, 9)
        self.driver.foreground.side_effect = [old, new, new, new, new]
        self.target.shortcut("n")
        self.assertEqual(self.target.focus, new)
        self.assertTrue(self.target.can_close)
        self.target.shortcut("w")
        self.assertFalse(self.target.can_close)

    def test_direct_step_has_no_launcher(self):
        self.target.capture = Mock(return_value=(b"png", 600, 450))
        self.lease.api.step.return_value = {"result": "ok"}
        self.assertEqual(computer(self.target, self.lease), "ok")
        fields = self.lease.api.step.call_args.args[0]
        self.assertTrue(fields["full_desktop"])
        self.assertNotIn("multi_app", fields)

    def test_managed_geometry_refresh_retains_window_identity(self):
        win = Window(1, 2, 0, 0, 100, 100)
        self.driver.current.return_value = win
        target = Desktop(self.driver, self.lease)
        self.driver.current.return_value = win._replace(width=200)
        target.check(refresh=True)
        self.assertEqual(target.window.width, 200)
        self.driver.current.return_value = win._replace(handle=9)
        with self.assertRaises(Stop):
            target.check(refresh=True)


class DriverTests(unittest.TestCase):
    def test_wrong_window_never_receives_click(self):
        driver = Mock()
        driver.current.side_effect = [
            Window(22, 42, 0, 0, 400, 200),
            Window(22, 43, 0, 0, 400, 200),
        ]
        target = Desktop(driver, Mock())
        with self.assertRaises(Stop):
            target.act({"type": "click", "x": 1, "y": 2})
        driver.click.assert_not_called()

    def test_retina_and_origin_mapping(self):
        driver = Mock()
        driver.current.return_value = Window(42, 71, 150, 200, 400, 200)
        target = Desktop(driver, Mock())
        target.size = (800, 400)
        target.act({"type": "click", "x": 100, "y": 200})
        driver.click.assert_called_once_with(200, 300, False, False)

    def test_computer_mocked_step(self):
        lease = Mock(remaining_steps=30, loop_detection=3)
        lease.auth = {"id": 1, "lease": "secret"}
        action = {"type": "type", "text": "sample"}
        lease.api.step.side_effect = [
            {"actions": [action], "result": None},
            {"actions": [], "result": "sample entered"},
        ]
        target = Mock()
        target.capture.return_value = (b"png", 400, 200)
        self.assertEqual(computer(target, lease), "sample entered")
        target.act.assert_called_once_with(action)
        self.assertEqual(
            lease.api.step.call_args_list[0],
            call({"id": 1, "lease": "secret", "image": "cG5n", "feedback": ""}),
        )

    def test_stop_after_start_receipt(self):
        api = Mock()
        lease = Lease(
            api,
            {"id": 1, "lease": "mock", "timeout": 60, "trace_actions": True},
            Mock(),
        )
        lease.stop_file.exists.return_value = False

        api.step.return_value = {
            "actions": [{"type": "type", "text": "private-text"}],
            "result": None,
        }

        def respond(data):
            if data["phase"] == "started":
                lease.halt.set()
            return {"ok": True}

        api.report_action.side_effect = respond
        target = Mock()
        target.capture.return_value = (b"png", 20, 20)
        with self.assertRaises(Stop):
            computer(target, lease)
        target.act.assert_not_called()
        self.assertEqual(
            [x.args[0]["phase"] for x in api.report_action.call_args_list],
            ["started", "failed"],
        )
        self.assertNotIn("private-text", str(api.report_action.call_args_list))

    def test_whole_batch_checked_before_acting(self):
        target = Mock()
        target.capture.return_value = (b"png", 20, 20)
        lease = Mock(remaining_steps=30, loop_detection=3)
        lease.auth = {}
        lease.api.step.return_value = {
            "actions": [{"type": "type", "text": "abc"}, {"type": "shell"}],
            "result": None,
        }
        with self.assertRaises(Stop):
            computer(target, lease)
        target.act.assert_not_called()
