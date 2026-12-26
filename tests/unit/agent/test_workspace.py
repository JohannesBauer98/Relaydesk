"""Offline app selection and interruption tests, without a display."""

import unittest
from pathlib import PurePosixPath, PureWindowsPath
from unittest.mock import Mock, patch

from agent.desktop import Window
from agent.runtime.execution import computer
from agent.workspace import BAR, Workspace, approved_apps, filtered_apps
from relaydesk_client.errors import Stop


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.driver = Mock()
        self.driver.handles.return_value = {7}
        self.lease = Mock(remaining_steps=30, loop_detection=3)
        self.target = Workspace({"Test": "org.example.Test"}, self.driver, self.lease)
        self.driver.current.return_value = Window(42, 7, 100, 100, 500, 300)
        self.target.buttons = {"Test": (5, 0, 400)}
        self.click = dict(type="click", x=200, y=20, button="left")

    @patch("sys.platform", "darwin")
    def test_local_config(self):
        self.assertEqual(approved_apps(["Test=org.example.Test"]), self.target.apps)
        for args in (
            [],
            ["App=--help"],
            ["App=org.example.App --arg"],
            ["A=x.a", "A=y.b"],
        ):
            with self.assertRaises(ValueError):
                approved_apps(args)

    @patch("sys.platform", "darwin")
    def test_explicit_selection_uses_the_same_64_app_limit(self):
        entries = [f"App{i}=org.example.App{i}" for i in range(65)]
        self.assertEqual(len(approved_apps(entries[:-1])), 64)
        with self.assertRaisesRegex(ValueError, "64"):
            approved_apps(entries)

    def test_click_can_reveal_a_verified_sibling_without_granting_close(self):
        self.target.restricted = True
        self.target.window = self.driver.current.return_value
        self.target.active = "Test"
        self.target.size = self.target.bounds = (500, 300)
        self.target.act(dict(self.click, y=BAR + 50))
        self.driver.current.return_value = self.target.window._replace(handle=99)
        self.target.settle_for_capture()
        self.assertEqual(self.target.focus, (42, 99))
        self.assertFalse(self.target.can_close)
        self.driver.click.assert_called_once()

    def test_click_cannot_transfer_focus_to_an_unapproved_app(self):
        from agent.desktop import AppMissing
        from relaydesk_client.errors import FocusChanged

        self.target.window = self.driver.current.return_value
        self.target.follow_click = True
        self.driver.current.side_effect = AppMissing()
        with self.assertRaises(FocusChanged):
            self.target.settle_for_capture()
        self.driver.capture.assert_not_called()
        self.assertFalse(self.target.follow_click)

    def test_application_window_ownership(self):
        self.driver.handles.return_value = {7}
        self.target.act(self.click)
        modifier = self.target.shortcut_modifier
        self.target.act({"type": "keypress", "keys": [modifier, "l"]})
        self.driver.shortcut.assert_called_once_with("l")
        with self.assertRaises(Stop):
            self.target.shortcut("w")
        old = self.target.window
        new = old._replace(handle=10)
        self.driver.current.side_effect = [old, new, new]
        self.driver.foreground.return_value = (new.pid, new.handle)
        self.target.shortcut("n")
        self.assertTrue(self.target.can_close)
        self.target.shortcut("w")
        self.assertIsNone(self.target.window)

    def test_approval_scope_after_focus_change(self):
        self.target.restricted = True
        self.target.window = self.driver.current.return_value
        self.target.active = "Test"
        self.driver.current.return_value = self.target.window._replace(handle=99)
        self.lease.auth = {}
        self.lease.api.step.side_effect = [
            {"actions": [{"type": "type", "text": "never sent"}], "result": None},
            {"actions": [], "result": "reassessed"},
        ]
        screens = []

        def observe():
            screens.append(self.target.focus)
            return b"png", 640, 480

        with patch.object(self.target, "capture", side_effect=observe):
            self.assertEqual(computer(self.target, self.lease), "reassessed")
        self.assertEqual(screens, [(42, 7), None])
        self.assertIsNone(self.target.active)
        self.driver.type_text.assert_not_called()
        self.assertNotIn("shortcut_modifier", self.lease.api.step.call_args.args[0])

    def test_shortcut_rechecks_focus(self):
        self.driver.handles.return_value = set()
        self.target.act(self.click)
        self.driver.current.return_value = self.target.window._replace(handle=99)
        with self.assertRaises(Stop):
            self.target.shortcut("w")
        self.driver.shortcut.assert_not_called()

    def test_launcher_is_not_os_input(self):
        self.target.act(self.click)
        self.driver.activate.assert_called_once_with("org.example.Test")
        self.driver.click.assert_not_called()
        self.target.size = (800, 600)
        self.target.bounds = (1600, 1200)
        self.target.act(dict(self.click, y=BAR + 100))
        self.driver.click.assert_called_once_with(400, 200, False, False)
        with self.assertRaises(Stop):
            self.target.act(dict(self.click, x=600, y=BAR + 100))
        self.driver.click.assert_called_once()

    def test_multiple_launcher_rows(self):
        apps = {str(i): f"org.example.App{i}" for i in range(7)}
        target = Workspace(apps, self.driver, self.lease)
        self.assertEqual(target.bar_height, 2 * BAR)
        target.buttons = {"0": (5, 0, 400), "6": (5, BAR, 400)}
        target.act(dict(self.click, y=BAR + 20))
        self.driver.activate.assert_called_once_with("org.example.App6")
        target.size = target.bounds = (800, 600)
        target.act(dict(self.click, y=2 * BAR + 150))
        self.driver.click.assert_called_once_with(200, 150, False, False)

    def test_interruption_and_invalid_button(self):
        with self.assertRaises(Stop):
            self.target.act(dict(self.click, x=401))
        self.lease.check.side_effect = Stop("Cancelled")
        with self.assertRaises(Stop):
            self.target.act(self.click)
        self.driver.activate.assert_not_called()

    def test_unexpected_focus(self):
        self.target.act(self.click)
        self.driver.current.return_value = Window(100, 1, 0, 0, 640, 480)
        with self.assertRaises(Stop):
            self.target.act(dict(type="type", text="sample"))
        self.driver.type_text.assert_not_called()

    @patch("agent.workspace.Path", PurePosixPath)
    @patch("sys.platform", "linux")
    def test_full_managed_list_stays_window_restricted(self):
        apps = {str(i): f"/usr/bin/reader{i}" for i in range(64)}
        self.assertEqual(filtered_apps(apps, list(apps.values())), apps)
        with self.assertRaises(Stop):
            filtered_apps(apps, [*apps.values(), "/other"])

    @patch("sys.platform", "linux")
    def test_require_every_path(self):
        apps = {"Editor": "/usr/bin/editor", "Other": "/usr/bin/other"}
        self.assertEqual(
            filtered_apps(apps, [apps["Editor"]]), {"Editor": apps["Editor"]}
        )
        for paths in (
            [],
            "bad",
            [None],
            ["editor"],
            ["/usr/bin/Editor"],
            [apps["Editor"], "/usr/bin/missing"],
            [apps["Editor"]] * 2,
        ):
            with self.assertRaises(Stop):
                filtered_apps(apps, paths)

    @patch("sys.platform", "win32")
    @patch("agent.workspace.Path", PureWindowsPath)
    def test_windows_match_retains_local_value(self):
        apps = {"Reader": r"C:\Program Files\Reader.exe"}
        self.assertEqual(filtered_apps(apps, [apps["Reader"].lower()]), apps)
        with self.assertRaises(Stop):
            filtered_apps(apps, [r"D:\Program Files\Reader.exe"])

    @patch("sys.platform", "darwin")
    @patch("agent.workspace.Path", PurePosixPath)
    @patch("agent.workspace.installed", return_value=True)
    def test_mac_paths_exclude_bundle_ids(self, installed):
        path = "/Applications/Reader.app"
        apps = approved_apps(["Reader=" + path, "Other=com.example.Other"])
        self.assertEqual(filtered_apps(apps, [path]), {"Reader": path})
        with self.assertRaises(Stop):
            filtered_apps(apps, ["com.example.Other"])

    @patch("agent.workspace.installed", return_value=False)
    def test_removed_app_cannot_launch(self, installed):
        self.target.restricted = True
        with self.assertRaises(Stop):
            self.target.act(self.click)
        self.driver.activate.assert_not_called()

    def test_restricted_window_coordinates_and_interrupt(self):
        self.target.restricted = True
        self.target.window = self.driver.current.return_value
        self.target.size = (250, 150)
        self.target.bounds = (500, 300)
        self.target.act(dict(self.click, y=BAR + 50))
        self.driver.click.assert_called_once_with(500, 200, False, False)
        with self.assertRaises(Stop):
            self.target.act(dict(self.click, x=255, y=BAR + 50))
        self.driver.current.return_value = Window(100, 1, 0, 0, 640, 480)
        with self.assertRaises(Stop):
            self.target.act(self.click)
        self.driver.activate.assert_not_called()

    def test_large_launcher_pages_do_not_send_os_input(self):
        try:
            __import__("PIL.Image")
        except ImportError:
            self.skipTest("Requires desktop dependencies")
        apps = {f"App {i}": f"example.app{i}" for i in range(500)}
        target = Workspace(apps, self.driver, self.lease)
        _, width, height = target.capture()
        self.assertLess(height, 1100)
        self.assertNotIn("App 48", target.buttons)
        target.act(dict(self.click, x=width - 30, y=height - 20))
        self.driver.activate.assert_not_called()
        self.driver.click.assert_not_called()
        target.capture()
        self.assertIn("App 48", target.buttons)
        target.act(dict(self.click, x=35))
        self.driver.activate.assert_called_once_with("example.app48")
        self.lease.check.side_effect = Stop("Cancelled")
        with self.assertRaises(Stop):
            target.act(dict(self.click, x=25, y=height - 20))

    def test_restricted_capture(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Requires desktop dependencies")
        self.target.restricted = True
        self.target.window = self.driver.current.return_value
        self.driver.capture.return_value = Image.new("RGB", (500, 300))
        self.assertEqual(self.target.capture()[1:], (500, 300 + BAR))
        self.driver.capture.assert_called_once_with(7)
        self.driver.capture.side_effect = Stop("Unavailable")
        with self.assertRaises(Stop):
            self.target.capture()
        self.driver.screen.assert_not_called()
