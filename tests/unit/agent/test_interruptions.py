"""Desktop recovery and command boundaries with no interactive session."""

import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent import access, bridge, desktop, workspace
from agent.cli import commands
from agent.permissions.actions import validate
from agent.profile import Profile
from agent.runtime import execution, polling, worker
from agent.runtime.lease import Lease
from agent.runtime.options import ExecutionMode as Mode, WorkerOptions
from relaydesk_client.errors import ApiError, FocusChanged, Stop


class InterruptionTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.stop = Mock()
        self.stop.exists.return_value = False
        self.job = dict(id=9, lease="fixture", timeout=30, kind="computer")
        self.lease = Lease(self.api, self.job, self.stop)
        self.driver = Mock()
        self.driver.current.return_value = desktop.Window(1, 2, 0, 0, 200, 100)

    def test_native_json_pipe_refuses_elevated_process(self):
        with (
            tempfile.TemporaryFile() as source,
            io.BytesIO() as data,
            patch("sys.stdin", source),
            patch("sys.stdout", Mock(buffer=data)),
            patch.dict(sys.modules),
            patch("relaydesk_diagnostics.start"),
            patch("agent.permissions.user.standard_user", return_value=False),
            patch("sys.argv", ["bridge", "load"]),
            self.assertRaises(SystemExit) as exc,
        ):
            sys.modules.pop("agent.bridge", None)
            try:
                runpy.run_module("agent.bridge", run_name="__main__")
            finally:
                output = data.getvalue()
        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(json.loads(output), {"status": "Run as a standard user"})

    @patch.object(bridge, "standard_user", return_value=True)
    def test_profile_missing_dependencies_and_empty_revision(self, _):
        send = Mock()
        with patch("agent.profile.vault", side_effect=ImportError("private")):
            self.assertEqual(bridge.execute("load", send), 1)
            self.assertIn("Missing worker dependencies", send.call_args.args[0])
        with (
            patch.object(Profile, "load", return_value=None),
            patch.object(Profile, "forget") as forget,
        ):
            self.assertEqual(bridge.execute("forget", send), 0)
            forget.assert_called_once()
        with patch.object(access, "database") as db:
            access.clear("")
            with self.assertRaises(ValueError):
                access.apps("v1", dict(path="/app", allow=1))
            db.assert_not_called()
        with self.assertRaises(ValueError):
            Profile("https://example.test:0", "token")

    def test_start_callbacks_and_cli_refusals(self):
        start = Mock()
        with (
            patch("sys.stderr"),
            patch.object(bridge, "execute", return_value=0) as execute,
            patch.dict(os.environ, RELAYDESK_AGENT_TOKEN="fixture"),
        ):
            self.assertEqual(
                commands.profile_command(
                    ["verify", "--url", "https://example.test", "--mode", "managed"],
                    start,
                ),
                0,
            )
            start.assert_called_once_with("agent", "verify")
            self.assertEqual(execute.call_args.kwargs["request"]["mode"], "managed")
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "empty"
                path.touch(mode=0o600)
                with self.assertRaises(SystemExit):
                    commands.profile_command(
                        [
                            "verify",
                            "--url",
                            "https://example.test",
                            "--token-file",
                            str(path),
                        ],
                        None,
                    )
            for platform, args in [
                ("linux", ["--app", "Editor"]),
                ("other", ["--desktop"]),
                ("linux", ["--desktop", "--url", "http://example.test"]),
                ("linux", ["--list-desktop-apps"]),
            ]:
                with (
                    patch("sys.platform", platform),
                    patch.object(sys, "argv", ["agent", *args]),
                    patch("agent.discovery.discover", return_value={}),
                    self.assertRaises(SystemExit) as error,
                ):
                    os.environ["RELAYDESK_AGENT_TOKEN"] = "fixture"
                    commands.main(on_start=start)
                self.assertEqual(error.exception.code, 2)
                start.assert_called_with("agent")

    @patch("builtins.print")
    def test_continuous_poll_rechecks_stop_after_dispatch(self, _):
        opts = WorkerOptions(
            Mode.LOCAL_APPS,
            self.stop,
            local_apps=(("Editor", str(Path.cwd() / "Editor")),),
        )
        self.api.claim.return_value = {"job": self.job}
        self.stop.exists.side_effect = [False, True]
        with (
            patch.object(polling, "readiness", return_value="ready"),
            patch.object(polling, "interrupted", return_value=True),
            patch.object(polling, "event") as record,
            patch.object(polling, "handle") as handle,
        ):
            self.assertEqual(polling.poll_jobs(self.api, opts, "linux"), 0)
            handle.assert_called_once()
            record.assert_any_call("INTERRUPTED", "WARN", phase="poll")
            self.assertTrue(self.api.claim.call_args.args[0]["path_filter"])
        self.stop.exists.side_effect = None
        self.api.claim.side_effect = ApiError("offline")
        wait = Mock()
        with patch.object(polling, "readiness", return_value="ready"):
            self.assertEqual(
                polling.poll_jobs(
                    self.api,
                    WorkerOptions(Mode.FULL_DESKTOP, self.stop, once=True),
                    "linux",
                    wait=wait,
                ),
                1,
            )
        wait.assert_not_called()

    def test_heartbeat_continues_until_stop_and_deadline_is_inclusive(self):
        self.api.heartbeat.return_value = False
        with patch.object(self.lease.halt, "wait", side_effect=[False, True]):
            self.lease.monitor()
        self.api.heartbeat.assert_called_once_with(self.lease.auth)
        self.assertFalse(self.lease.halt.is_set())
        with (
            patch("time.monotonic", return_value=self.lease.deadline),
            self.assertRaisesRegex(Stop, "deadline"),
        ):
            self.lease.check()

    @patch("builtins.print")
    def test_worker_refuses_unknown_job_or_missing_launcher(self, _):
        opts = WorkerOptions(Mode.MANAGED_APPS, self.stop)
        with self.assertRaisesRegex(Stop, "No desktop apps"):
            worker.execute(opts, {}, ["/editor"], self.lease)
        self.assertEqual(
            worker.handle(self.api, opts, dict(self.job, kind="other"), {}), 1
        )
        self.assertIn("Unsupported job", self.api.finish.call_args.args[0]["error"])

    def test_wait_and_model_boundaries(self):
        target = Mock()
        target.capture.return_value = (b"png", 200, 100)
        self.assertFalse(execution.repeated_cycle([], b"", 0))
        self.lease.loop_detection = True
        with self.assertRaisesRegex(Stop, "threshold"):
            execution.computer(target, self.lease)
        self.lease.loop_detection = 0
        target.capture.side_effect = FocusChanged()
        with self.assertRaises(FocusChanged):
            execution.computer(target, self.lease)
        target.capture.side_effect = None
        self.api.step.side_effect = [
            dict(result=None, actions=[dict(type="wait")]),
            dict(result=None, actions=[]),
        ]
        with (
            patch.object(self.lease.halt, "wait") as wait,
            self.assertRaisesRegex(Stop, "action count"),
        ):
            execution.computer(target, self.lease)
        wait.assert_called_once_with(1)
        target.act.assert_not_called()

    @patch("builtins.print")
    def test_focus_delay_then_move_scroll_and_keyboard_policy(self, _):
        with (
            patch.object(desktop, "driver_for", return_value=self.driver),
            patch.object(desktop, "computer", return_value="ok"),
            patch.object(desktop.time, "sleep") as pause,
        ):
            self.assertEqual(desktop.desktop("editor", self.lease), "ok")
            self.assertEqual(pause.call_count, 10)
        target = desktop.Desktop(self.driver, self.lease)
        target.size = (100, 50)
        target.act(dict(type="move", x=5, y=6))
        self.driver.move.assert_called_once_with(10, 12)
        target.act(dict(type="scroll", x=1, y=2, scroll_x=30, scroll_y=-30))
        self.driver.scroll.assert_called_once_with(30, -30)
        target.point({"type": "unknown"}, 1, 2)
        self.driver.click.assert_not_called()
        action = dict(type="keypress", keys=["ctrl", "a"])
        validate(action, 100, 100, "ctrl")
        with self.assertRaisesRegex(Stop, "shortcut"):
            target.keyboard(action)
        with self.assertRaises(Stop):
            validate(dict(action, keys=["ctrl", 1]), 100, 100, "ctrl")
        with self.assertRaises(Stop):
            desktop.FullDesktop(self.driver, self.lease).shortcut("w")

    def test_workspace_selection_and_launch_restrictions(self):
        with tempfile.TemporaryDirectory() as folder:
            with (
                patch("sys.platform", "linux"),
                self.assertRaisesRegex(ValueError, "installed application"),
            ):
                workspace.approved_apps(["Editor=" + folder])
            with (
                patch("sys.platform", "darwin"),
                patch.object(workspace, "installed", return_value=False),
                self.assertRaisesRegex(ValueError, "bundle"),
            ):
                workspace.approved_apps(["Editor=/Missing.app"])
        with self.assertRaises(Stop):
            workspace.Workspace({}, self.driver, self.lease)
        path = str(Path.cwd() / "editor")
        with (
            patch.object(workspace, "driver_for", return_value=self.driver),
            patch.object(
                workspace, "computer", side_effect=lambda target, lease: target
            ),
        ):
            for paths in (None, [path]):
                target = workspace.workspace({"Editor": path}, self.lease, paths)
                self.assertEqual(target.restricted, paths is not None)
                with self.assertRaisesRegex(Stop, "single left"):
                    target.act(dict(type="click", button="right", x=2, y=2))

    def test_stable_screen_and_long_label(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Install Pillow for synthetic captures")
        self.driver.foreground.return_value = (1, 2)
        self.driver.screen.side_effect = lambda: (
            Image.new("RGB", (200, 100)),
            (200, 100),
        )
        target = desktop.FullDesktop(self.driver, self.lease)
        self.assertEqual(target.capture()[1:], (200, 100))
        self.driver.screen.assert_called_once()
        apps = {"W" * 100: "example.editor"}
        target = workspace.Workspace(apps, self.driver, self.lease)
        target.window = self.driver.current.return_value
        self.assertEqual(target.capture()[1:], (200, 100 + workspace.BAR))
        self.assertEqual(list(target.buttons), list(apps))

    def test_workspace_retries_only_observations(self):
        target = workspace.Workspace(
            {"Editor": "org.example.Editor"}, self.driver, Mock()
        )
        with (
            patch.object(target, "check", side_effect=FocusChanged()) as check,
            self.assertRaises(FocusChanged),
        ):
            target.settle_for_capture()
        self.assertEqual(check.call_count, 6)
        self.assertEqual(target.lease.halt.wait.call_count, 5)
        self.driver.activate.assert_not_called()

    def test_launcher_preserves_label_when_font_cannot_fit(self):
        try:
            from PIL import ImageDraw
        except ImportError:
            self.skipTest("Install Pillow for synthetic captures")
        target = workspace.Workspace(
            {"Editor": "org.example.Editor"}, self.driver, Mock()
        )
        with patch.object(ImageDraw.ImageDraw, "textlength", return_value=2000):
            target.capture()
        self.assertIn("Editor", target.buttons)
