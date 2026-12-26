"""Use fake desktop sessions, leases and credential backends."""

import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent import desktop, profile, workspace
from agent.permissions.user import standard_user
from agent.runtime import worker
from agent.runtime.options import ExecutionMode, WorkerOptions
from relaydesk_client.errors import FocusChanged, Stop


class RuntimeTests(unittest.TestCase):
    def test_entrypoint_exit_codes_and_sanitized_fatal_error(self):
        for error, expected in [
            (KeyboardInterrupt(), 130),
            (
                RuntimeError("private"),
                "Agent stopped unexpectedly. Check the local agent logs.",
            ),
        ]:
            with (
                patch("agent.cli.commands.main", side_effect=error),
                patch("relaydesk_diagnostics.event") as log,
                patch.dict(sys.modules),
                self.assertRaises(SystemExit) as caught,
            ):
                sys.modules.pop("agent.__main__", None)
                runpy.run_module("agent.__main__", run_name="__main__")
            self.assertEqual(caught.exception.code, expected)
            if expected == 130:
                log.assert_not_called()
            else:
                log.assert_called_once_with("INTERNAL_ERROR", "FATAL", exc=error)

    def test_profile_selects_explicit_backend(self):
        for platform, module, name in [
            ("macos", "macOS", "Keyring"),
            ("linux", "SecretService", "Keyring"),
            ("windows", "Windows", "WinVaultKeyring"),
        ]:
            backend = Mock()
            with (
                patch.object(profile, "PLATFORM", platform),
                patch.dict(sys.modules, {"keyring.backends." + module: backend}),
            ):
                self.assertIs(profile.vault(), getattr(backend, name).return_value)
        with (
            patch("sys.platform", "win32"),
            patch("agent.platforms.windows.standard_user", return_value=False),
        ):
            self.assertFalse(standard_user())

    def test_invalid_mode_combinations(self):
        for mode, kwargs in [
            ("managed", {}),
            (ExecutionMode.SINGLE_APP, {}),
            (ExecutionMode.LOCAL_APPS, {}),
            (ExecutionMode.FULL_DESKTOP, dict(app="editor")),
        ]:
            with self.assertRaises(ValueError):
                WorkerOptions(mode, Mock(), **kwargs)

    def test_managed_grant_revocation_stops_before_finish(self):
        api, stop = Mock(), Mock()
        stop.exists.return_value = False
        options = WorkerOptions(ExecutionMode.MANAGED_APPS, stop, revision="v1")
        job = dict(
            id=1, lease="job", timeout=60, kind="computer", app_paths=["/editor"]
        )
        with (
            patch("agent.access.allowed", side_effect=[{"/editor"}, set()]),
            patch.object(workspace, "workspace", return_value="discard me") as launch,
            patch("builtins.print"),
        ):
            self.assertEqual(worker.handle(api, options, job, {"Editor": "/editor"}), 1)
        launch.assert_called_once()
        finish = api.finish.call_args.args[0]
        self.assertEqual(finish["result"], "")
        self.assertIn("stop requested", finish["error"])

    def test_worker_truncates_results_and_sanitizes_driver_failures(self):
        options = WorkerOptions(ExecutionMode.FULL_DESKTOP, Mock())
        options.stop_file.exists.return_value = False
        job = dict(id=1, lease="job", timeout=60, kind="computer")
        for outcome, message in [
            ("x" * 12001, ""),
            (" ", "No result"),
            (ImportError("private"), "dependency missing"),
            (RuntimeError("private"), "Local execution failed"),
        ]:
            api = Mock()
            with (
                patch.object(desktop, "full_desktop", side_effect=[outcome]),
                patch("builtins.print") as output,
            ):
                self.assertEqual(
                    worker.handle(api, options, job, {}), int(bool(message))
                )
            api.finish.assert_called_once()
            payload = api.finish.call_args.args[0]
            self.assertEqual(payload["result"], "" if message else "x" * 12000)
            self.assertIn(message, payload["error"])
            self.assertNotIn("private", str(payload) + str(output.call_args))

    def test_launcher_accepts_only_matching_local_binary_format(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve() / "Editor.exe"
            for platform, header in [("linux", b"\x7fELF"), ("win32", b"MZ00")]:
                with patch("sys.platform", platform):
                    path.write_bytes(b"text")
                    with self.assertRaises(ValueError):
                        workspace.approved_apps(["Editor=" + str(path)])
                    path.write_bytes(header)
                    self.assertEqual(
                        workspace.approved_apps(["Editor=" + str(path)]),
                        {"Editor": str(path)},
                    )

    def test_capture_rechecks_focus_and_disposes_linux_display(self):
        driver, lease = Mock(), Mock()
        with (
            patch("sys.platform", "linux"),
            patch.object(desktop, "driver_for", return_value=driver),
            patch.object(desktop, "computer", side_effect=Stop),
            self.assertRaises(Stop),
        ):
            desktop.full_desktop(lease)
        driver.display.close.assert_called_once()
        with patch.dict(sys.modules, {"PIL": Mock()}):
            target = desktop.FullDesktop(driver, lease)
            driver.screen.return_value = Mock(), (400, 200)
            driver.foreground.side_effect = [(1, 2), (3, 4), (5, 6)]
            with self.assertRaisesRegex(Stop, "changed during capture"):
                target.capture()
            self.assertEqual(driver.screen.call_count, 2)
            driver.foreground.side_effect = None
            driver.foreground.return_value = (4, 5)
            with self.assertRaises(FocusChanged):
                target.verify_point(1, 2)
            driver.click.assert_not_called()

    def test_synthetic_capture_resizes_and_rechecks_identity(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Install Pillow for synthetic captures")
        import io

        driver, lease = Mock(), Mock()
        image = Image.new("RGB", (3200, 1600), "blue")
        window = desktop.Window(1, 2, 0, 0, 3200, 1600)
        driver.current.return_value = window
        driver.capture.side_effect = lambda handle: image.copy()
        target = desktop.Desktop(driver, lease)
        data, width, height = target.capture()
        self.assertEqual((width, height), (1600, 800))
        with Image.open(io.BytesIO(data)) as decoded:
            self.assertEqual(decoded.getpixel((0, 0)), (0, 0, 255))
        driver.current.side_effect = [window, window._replace(handle=3)]
        with self.assertRaises(FocusChanged):
            target.capture()
        full = desktop.FullDesktop(driver, lease)
        full.pending_click = {2}
        driver.foreground.side_effect = [(1, 2), (3, 4), (3, 4)]
        driver.screen.side_effect = lambda: (image.copy(), image.size)
        data, width, height = full.capture()
        self.assertEqual((width, height), (1600, 800))
        self.assertEqual(full.owned, {(3, 4)})
        self.assertIsNone(full.pending_click)

    def test_cli_rejects_mixed_modes_and_unreadable_token(self):
        from agent.cli import commands

        with (
            patch("sys.stderr"),
            patch.object(commands.polling, "poll_jobs") as poll,
            patch.dict("os.environ", RELAYDESK_AGENT_TOKEN="fixture"),
            tempfile.TemporaryDirectory() as temp,
        ):
            for args in [
                [],
                ["--desktop", "--allow-app", "/editor"],
                ["--list-desktop-apps", "--app", "Editor"],
                ["--desktop-app", "invalid"],
                ["--desktop", "--token-file", str(Path(temp) / "missing")],
                ["profile", "verify"],
                ["profile", "load", "--mode", "managed"],
                ["profile", "load", "--allow", "/editor"],
                ["profile", "load", "--url", "https://console.example"],
            ]:
                with (
                    self.subTest(args=args),
                    patch("sys.argv", ["agent", *args]),
                    self.assertRaises(SystemExit) as caught,
                ):
                    commands.main()
                self.assertEqual(caught.exception.code, 2)
            poll.assert_not_called()

    def test_capture_limits_and_launcher_reselection(self):
        from agent.runtime.execution import computer

        lease = Mock(auth={}, remaining_steps=3, loop_detection=0)
        target = Mock(multi_app=True)
        for capture in [
            (b"", 1, 1),
            (b"png", 4097, 1),
            (b"x" * (6 * 1024 * 1024 + 1), 1, 1),
        ]:
            target.capture.return_value = capture
            with self.assertRaisesRegex(Stop, "Image out of bounds"):
                computer(target, lease)
        lease.api.step.assert_not_called()
        target.capture.side_effect = [FocusChanged(), (b"png", 1, 1)]
        lease.api.step.return_value = dict(result="ok", actions=[])
        self.assertEqual(computer(target, lease), "ok")
        target.clear_focus.assert_called_once()
        self.assertIn("Reselect", lease.api.step.call_args.args[0]["feedback"])
        target.act.assert_not_called()

    def test_local_permissions_limit_rolls_back_the_extra_grant(self):
        from agent import access

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(Path, "home", return_value=Path(temp)),
        ):
            paths = {f"/bin/app{i}" for i in range(64)}
            with access.database() as db:
                db.executemany(
                    "INSERT INTO grants VALUES (?,?)", [("r", p) for p in paths]
                )
            with (
                patch("agent.discovery.discover", return_value={"Extra": "/extra"}),
                self.assertRaises(ValueError),
            ):
                access.apps("r", {"allow": True, "path": "/extra"})
            self.assertEqual(access.allowed("r"), paths)
            access.reconcile("r", {"App": "/bin/app1"})
            self.assertEqual(access.allowed("r"), {"/bin/app1"})
            with patch.object(access, "database", side_effect=OSError):
                self.assertEqual(access.allowed("r"), set())

    def test_workspace_activation_retries_transient_focus_but_stops_on_lock(self):
        driver, lease = Mock(), Mock()
        driver.handles.return_value = set()
        window = desktop.Window(1, 2, 0, 0, 800, 600)
        driver.current.side_effect = [Stop(), window, desktop.Locked()]
        target = workspace.Workspace({"Editor": "org.example.Editor"}, driver, lease)
        target.activate("Editor")
        self.assertEqual(target.focus, (1, 2))
        lease.halt.wait.assert_called_once()
        with self.assertRaises(desktop.Locked):
            target.activate("Editor")
        lease.halt.wait.assert_called_once()
        target.clear_focus()
        with self.assertRaisesRegex(Stop, "Select"):
            target.act(dict(type="type", text="sample"))
        driver.type_text.assert_not_called()

    def test_single_app_startup_checks_cancellation_before_focus(self):
        driver, lease = Mock(), Mock()
        lease.check.side_effect = [None, Stop()]
        with (
            patch.object(desktop, "driver_for", return_value=driver),
            patch.object(desktop.time, "sleep") as sleep,
            patch("builtins.print"),
            self.assertRaises(Stop),
        ):
            desktop.desktop("Editor", lease)
        sleep.assert_called_once_with(0.5)
        driver.current.assert_not_called()

    def test_driver_dispatch_preserves_platform_and_target(self):
        for platform, name, target in [
            ("darwin", "Mac", "local.editor"),
            ("linux", "Linux", ""),
            ("win32", "Windows", "editor.exe"),
        ]:
            module = Mock()
            path = {"win32": "windows", "darwin": "macos", "linux": "linux"}[platform]
            with (
                patch("sys.platform", platform),
                patch.dict(sys.modules, {f"agent.platforms.{path}.driver": module}),
            ):
                self.assertIs(
                    desktop.driver_for(target), getattr(module, name).return_value
                )
                getattr(module, name).assert_called_once_with(target)
        with patch("sys.platform", "linux"), self.assertRaises(Stop):
            desktop.driver_for("editor")
