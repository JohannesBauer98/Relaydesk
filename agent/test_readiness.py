"""No desktop access, screenshots, input events or real Chrome launches."""

import ctypes
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent.__main__ import main, readiness
from agent.desktop import AppMissing, Locked, Window
from agent.worker import Stop


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.opts = SimpleNamespace(mode="desktop", desktop_app=None, app="Editor")

    @patch("agent.__main__.driver_for")
    def test_foreground_check_and_recovery(self, driver):
        current = driver.return_value.current
        current.side_effect = [
            Locked("locked"),
            AppMissing("wrong application"),
            Stop("permission denied"),
            OSError("private details"),
            Window(1, 2, 0, 0, 0, 100),
            Window(1, 2, 0, 0, 300, 100),
        ]
        for expected in (
            "locked",
            "app_missing",
            "unavailable",
            "unavailable",
            "app_missing",
            "ready",
        ):
            self.assertEqual(readiness(self.opts), expected)
        driver.return_value.capture.assert_not_called()

    @patch("agent.__main__.driver_for")
    def test_workspace_checks_inventory_without_launch(self, driver):
        self.opts.desktop_app = {"Editor": "example.editor"}
        check = driver.return_value.check_apps
        check.side_effect = [Locked(), AppMissing(), None]
        for expected in ("locked", "app_missing", "ready"):
            self.assertEqual(readiness(self.opts), expected)
        self.assertEqual(list(check.call_args.args[0]), ["example.editor"])
        driver.return_value.activate.assert_not_called()
        driver.return_value.current.assert_not_called()

    @patch("sys.platform", "linux")
    @patch.dict(os.environ, {}, clear=True)
    def test_browser(self):
        opts = SimpleNamespace(mode="browser", headless=False)
        with patch.dict(sys.modules, {"playwright.sync_api": Mock()}):
            self.assertEqual(readiness(opts), "unavailable")
            opts.headless = True
            self.assertEqual(readiness(opts), "ready")
        with patch.dict(sys.modules, {"playwright.sync_api": None}):
            self.assertEqual(readiness(opts), "unavailable")

    @patch("sys.platform", "darwin")
    @patch("sys.argv", ["agent", "--app", "private.app"])
    @patch.dict(os.environ, RELAYDESK_AGENT_TOKEN="fixture")
    @patch("agent.__main__.Api")
    def test_poll_only_reports_enum(self, api):
        with (
            patch("agent.__main__.driver_for", side_effect=Locked()),
            patch("pathlib.Path.exists", side_effect=[False, True]),
            patch("time.sleep"),
            patch("builtins.print"),
        ):
            api.return_value.post.return_value = {"job": None}
            self.assertEqual(main(), 0)
        api.return_value.post.assert_called_once_with(
            "claim", {"platform": "macos", "mode": "desktop", "readiness": "locked"}
        )

    def test_mac_session_and_permissions(self):
        quartz, ax = Mock(), Mock()
        quartz.kCGSessionOnConsoleKey = "console"
        with patch.dict(
            sys.modules,
            {
                "Quartz": quartz,
                "ApplicationServices": ax,
                "AppKit": Mock(),
                "PIL": Mock(),
            },
        ):
            from agent.mac import Mac

            ax.AXIsProcessTrusted.return_value = False
            with self.assertRaises(Stop):
                Mac("")
            ax.AXIsProcessTrusted.return_value = True
            quartz.CGPreflightPostEventAccess.return_value = False
            with self.assertRaisesRegex(Stop, "mouse and keyboard"):
                Mac("")
            quartz.CGPreflightPostEventAccess.return_value = True
            driver = Mac("")
            for session in (
                None,
                {"console": False},
                {"console": True, "CGSSessionScreenIsLocked": True},
            ):
                quartz.CGSessionCopyCurrentDictionary.return_value = session
                with self.assertRaises(Locked):
                    driver.check_session()
            quartz.CGSessionCopyCurrentDictionary.return_value = {"console": True}
            driver.check_session()

    def test_mac_refreshes_frontmost_app_before_input(self):
        kit, quartz = Mock(), Mock()
        quartz.kCGSessionOnConsoleKey = "console"
        quartz.CGSessionCopyCurrentDictionary.return_value = {"console": True}
        workspace = kit.NSWorkspace.sharedWorkspace.return_value
        workspace.frontmostApplication.return_value = None
        with patch.dict(
            sys.modules,
            {"Quartz": quartz, "ApplicationServices": Mock(), "AppKit": kit, "PIL": Mock()},
        ):
            from agent.mac import Mac

            driver = Mac("/Applications/Editor.app")
            with self.assertRaises(AppMissing):
                driver.current()
            loop = kit.NSRunLoop.currentRunLoop.return_value
            loop.runUntilDate_.assert_called_once()
            quartz.CGEventPost.assert_not_called()

    def test_windows_secure_desktop_and_disconnected_session(self):
        with (
            patch.dict(sys.modules, {"PIL": Mock()}),
            patch.object(ctypes, "WinDLL", create=True),
            patch.object(ctypes, "WINFUNCTYPE", create=True),
        ):
            import agent.windows as win

            state = ctypes.c_int(0)

            def query(_, session, kind, output, size):
                self.assertEqual((session, kind), (0xFFFFFFFF, 8))
                output._obj.value = ctypes.addressof(state)
                size._obj.value = ctypes.sizeof(state)
                return True

            win.session_info.side_effect = query
            driver = win.Windows("")
            for desktop in ("Winlogon", "Default"):

                def info(_, kind, name, length, size, desktop=desktop):
                    name.value = desktop
                    return True

                win.object_info.side_effect = info
                if desktop == "Default":
                    driver.check_session()
                else:
                    with self.assertRaises(Locked):
                        driver.check_session()
            state.value = 4
            with self.assertRaises(Locked):
                driver.check_session()
            self.assertEqual(win.close_desktop.call_count, 2)
            self.assertEqual(win.free_session.call_count, 3)

    def test_x11_session_and_cleanup(self):
        with (
            patch.dict(sys.modules, {"Xlib.display": Mock(), "PIL": Mock()}),
            patch.dict(os.environ, {"DISPLAY": ":1"}, clear=True),
            patch("subprocess.run") as run,
            patch("os.access", return_value=True),
        ):
            from agent.linux import Linux

            driver = Linux("")
            run.return_value.stdout = "Active=yes\nLockedHint=yes"
            with self.assertRaises(Locked):
                driver.check_apps(["editor"])
            driver.display.close.assert_called_once()
            run.return_value.stdout = "Active=yes\nLockedHint=no"
            Linux("").check_apps(["editor"])
