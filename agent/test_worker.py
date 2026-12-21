"""Offline safety and contract checks. Never open a browser or touch a desktop."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from agent.desktop import Desktop, Window
from agent.worker import (
    ApiError,
    Lease,
    RefuseRedirects,
    StepStopped,
    Stop,
    computer,
    handle,
    model_failure,
    origin,
    validate,
)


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
        options, api = Mock(managed_apps=True, desktop_app={"Editor": "/bin/editor"}), Mock()
        options.stop_file.exists.return_value = False
        job = {"id": 1, "lease": "fake", "timeout": 30, "kind": "computer"}
        with patch("agent.workspace.workspace") as launch, patch("builtins.print"):
            self.assertEqual(handle(api, options, job), 1)
        launch.assert_not_called()
        self.assertIn("explicit app permissions", api.post.call_args.args[1]["error"])

    def test_terminated_lease_has_no_finish_call(self):
        options, api = Mock(desktop_app=None, managed_apps=False), Mock()
        options.stop_file.exists.return_value = False
        job = {"id": 1, "lease": "fake", "timeout": 30, "kind": "computer"}
        with (
            patch(
                "agent.desktop.desktop",
                side_effect=StepStopped("Mocked model failure."),
            ),
            patch("builtins.print"),
        ):
            self.assertEqual(handle(api, options, job), 1)
        api.post.assert_not_called()

    def test_browser_result_waits_for_cleanup(self):
        target = Mock(multi_app=True, browser_modifier="cmd", can_close=True)
        target.capture.return_value = (b"png", 20, 20)
        lease = Mock(auth={})
        lease.api.post.return_value = {"result": "sample", "close_browser": True}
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
            api.post.side_effect = error
            api.post.return_value = {"cancel": True}
            f = Mock()
            f.exists.return_value = False
            lease = Lease(api, {"id": 2, "lease": "test", "timeout": 30}, f)
            with patch.object(lease.halt, "wait", side_effect=[False, True]):
                lease.monitor()
            with self.assertRaises(Stop):
                lease.check()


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
        lease = Mock()
        lease.auth = {"id": 1, "lease": "secret"}
        action = {"type": "type", "text": "sample"}
        lease.api.post.side_effect = [
            {"actions": [action], "result": None},
            {"actions": [], "result": "sample entered"},
        ]
        target = Mock()
        target.capture.return_value = (b"png", 400, 200)
        self.assertEqual(computer(target, lease), "sample entered")
        target.act.assert_called_once_with(action)
        self.assertEqual(
            lease.api.post.call_args_list[0],
            call("step", {"id": 1, "lease": "secret", "image": "cG5n", "feedback": ""}),
        )

    def test_stop_after_start_receipt(self):
        api = Mock()
        lease = Lease(
            api,
            {"id": 1, "lease": "mock", "timeout": 60, "trace_actions": True},
            Mock(),
        )
        lease.stop_file.exists.return_value = False

        def respond(endpoint, data):
            if endpoint == "step":
                return {
                    "actions": [{"type": "type", "text": "private-text"}],
                    "result": None,
                }
            if data["phase"] == "started":
                lease.halt.set()
            return {"ok": True}

        api.post.side_effect = respond
        target = Mock()
        target.capture.return_value = (b"png", 20, 20)
        with self.assertRaises(Stop):
            computer(target, lease)
        target.act.assert_not_called()
        self.assertEqual(
            [x.args[1]["phase"] for x in api.post.call_args_list[1:]],
            ["started", "failed"],
        )
        self.assertNotIn("private-text", str(api.post.call_args_list))

    def test_whole_batch_checked_before_acting(self):
        target = Mock()
        target.capture.return_value = (b"png", 20, 20)
        lease = Mock()
        lease.auth = {}
        lease.api.post.return_value = {
            "actions": [{"type": "type", "text": "abc"}, {"type": "shell"}],
            "result": None,
        }
        with self.assertRaises(Stop):
            computer(target, lease)
        target.act.assert_not_called()
