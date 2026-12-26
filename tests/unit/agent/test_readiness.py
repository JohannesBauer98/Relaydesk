"""No desktop access, screenshots or input events."""

import ctypes
import os
import sys
import unittest
from unittest.mock import Mock, patch

from agent.__main__ import main
from agent.release import VERSION
from agent.desktop import AppMissing, FullDesktop, Locked, Window
from agent.runtime.options import ExecutionMode, WorkerOptions
from agent.runtime.polling import readiness
from relaydesk_client.errors import Stop


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.opts = WorkerOptions(ExecutionMode.SINGLE_APP, Mock(), app="Editor")

    @patch("agent.runtime.polling.driver_for")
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

    @patch("agent.runtime.polling.driver_for")
    def test_direct_session_needs_no_application(self, driver):
        opts = WorkerOptions(ExecutionMode.FULL_DESKTOP, Mock())
        driver.return_value.check_apps.side_effect = [Locked(), None]
        self.assertEqual(readiness(opts), "locked")
        self.assertEqual(readiness(opts), "ready")
        driver.return_value.check_apps.assert_called_with(())
        driver.return_value.current.assert_not_called()

    @patch("agent.runtime.polling.driver_for")
    def test_workspace_checks_inventory_without_launch(self, driver):
        apps = {"Editor": "example.editor"}
        opts = WorkerOptions(ExecutionMode.LOCAL_APPS, Mock(), local_apps=tuple(apps.items()))
        check = driver.return_value.check_apps
        check.side_effect = [Locked(), AppMissing(), None]
        for expected in ("locked", "app_missing", "ready"):
            self.assertEqual(readiness(opts, apps), expected)
        self.assertEqual(list(check.call_args.args[0]), ["example.editor"])
        driver.return_value.activate.assert_not_called()
        driver.return_value.current.assert_not_called()

    @patch("sys.platform", "darwin")
    @patch("sys.argv", ["agent", "--app", "private.app"])
    @patch.dict(os.environ, RELAYDESK_AGENT_TOKEN="fixture")
    @patch("agent.cli.commands.Api")
    def test_poll_only_reports_enum(self, api):
        with (
            patch("agent.runtime.polling.driver_for", side_effect=Locked()),
            patch("pathlib.Path.exists", side_effect=[False, True]),
            patch("time.sleep"),
            patch("builtins.print"),
        ):
            api.return_value.claim.return_value = {"job": None}
            self.assertEqual(main(), 0)
        api.return_value.claim.assert_called_once_with(
            {"approval_pause": True, "agent_version": VERSION, "platform": "macos", "mode": "desktop", "readiness": "locked"}
        )

    @patch("sys.argv", ["agent", "--managed-apps", "--allow-app", "/bin/editor", "--once"])
    @patch("agent.cli.commands.Api")
    def test_managed_dispatch(self, api):
        apps = {"Editor": "/bin/editor"}
        with (
            patch.dict(os.environ, RELAYDESK_AGENT_TOKEN="fixture"),
            patch("agent.discovery.discover", return_value=dict(apps, Private="/bin/private")),
            patch("agent.runtime.polling.readiness", return_value="ready"),
            patch("agent.runtime.polling.handle", return_value=0) as handle,
            patch("pathlib.Path.exists", return_value=False),
            patch("builtins.print"),
        ):
            api.return_value.claim.return_value = {"job": {"app_paths": ["/bin/editor"]}}
            self.assertEqual(main(), 0)
            poll = api.return_value.claim.call_args.args[0]
            self.assertEqual(poll["mode"], "managed")
            self.assertEqual(poll["allowed_apps"], {"paths": ["/bin/editor"]})
            self.assertEqual(handle.call_args.args[3], apps)

    @patch("sys.argv", ["agent", "--managed-apps", "--allow-app", "/missing"])
    @patch.dict(os.environ, RELAYDESK_AGENT_TOKEN="fixture")
    @patch("agent.cli.commands.Api")
    def test_unsupported_local_grant(self, api):
        with patch("agent.discovery.discover", return_value={}), patch("sys.stderr"):
            self.assertEqual(main(), 1)
        api.return_value.claim.assert_not_called()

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
            from agent.platforms.macos.driver import Mac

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
            from agent.platforms.macos.driver import Mac

            driver = Mac("/Applications/Editor.app")
            with self.assertRaises(AppMissing):
                driver.current()
            loop = kit.NSRunLoop.currentRunLoop.return_value
            loop.runUntilDate_.assert_called_once()
            app = Mock()
            app.processIdentifier.return_value = 41
            workspace.frontmostApplication.return_value = app
            driver.windows = Mock(return_value=[
                {"kCGWindowOwnerPID": 41, "kCGWindowLayer": 0, "kCGWindowNumber": 17}
            ])
            self.assertEqual(driver.foreground(), (41, 17))
            app.bundleURL.assert_not_called()
            app.bundleURL.return_value.path.return_value = "/Applications/Editor.app"
            self.assertIsNone(driver.app_path((42, 17)))
            quartz.CGEventPost.assert_not_called()

            # An existing sibling can appear before the new window on macOS.
            target = FullDesktop(driver, Mock())
            target.focus = (41, 17)
            driver.handles = Mock(return_value={17, 18})
            driver.windows.side_effect = [
                [{"kCGWindowOwnerPID": 41, "kCGWindowLayer": 0, "kCGWindowNumber": handle}]
                for handle in (17, 18, 19, 19)
            ]
            driver.shortcut = Mock()
            target.shortcut("n")
            self.assertEqual(target.owned, {(41, 19)})
            driver.shortcut.assert_called_once_with("n")
            quartz.CGEventPost.assert_not_called()

    def test_mac_without_window_id_requires_unique_focused_bounds(self):
        kit, quartz, ax = Mock(), Mock(), Mock()
        ax.__bundle__ = Mock()
        with patch.dict(sys.modules, {
            "Quartz": quartz, "ApplicationServices": ax, "AppKit": kit, "PIL": Mock(),
            "objc": Mock(),
        }):
            from agent.platforms.macos.driver import Mac

            driver = Mac("org.example.Test")
            app = Mock()
            app.processIdentifier.return_value = 41
            app.bundleIdentifier.return_value = driver.bundle
            driver.foreground_app = Mock(return_value=app)

            def surface(handle, height):
                return {
                    "kCGWindowOwnerPID": 41, "kCGWindowLayer": 0,
                    "kCGWindowNumber": handle,
                    "kCGWindowBounds": dict(X=10, Y=20, Width=800, Height=height),
                }

            panel, main = surface(18, 150), surface(17, 600)
            driver.windows = Mock(return_value=[panel, main])
            ax.AXUIElementCopyAttributeValue.return_value = (0, Mock())
            ax.AXValueGetValue.side_effect = lambda value, kind, out: (
                True, Mock(x=10, y=20, width=800, height=600)
            )
            self.assertEqual(driver.current(), Window(41, 17, 10, 20, 800, 600))
            self.assertEqual(driver.foreground(), (41, 17))
            with self.assertRaisesRegex(Stop, "obscured"):
                driver.check_point(20, 30, driver.current())
            driver.windows.return_value = [surface(19, 600), main]
            with self.assertRaises(AppMissing):
                driver.current()
            driver.windows.return_value = [panel, surface(20, 300)]
            with self.assertRaises(AppMissing):
                driver.foreground()
            ax.AXUIElementCopyAttributeValue.return_value = (1, None)
            with self.assertRaises(AppMissing):
                driver.current()
            quartz.CGEventPost.assert_not_called()

    def test_windows_secure_desktop_and_disconnected_session(self):
        with (
            patch.dict(sys.modules, {"PIL": Mock()}),
            patch.object(ctypes, "WinDLL", create=True),
            patch.object(ctypes, "WINFUNCTYPE", create=True),
        ):
            import agent.platforms.windows.driver as win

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
            state.value = 0
            win.foreground.return_value = 17

            def identify(hwnd, pid):
                pid._obj.value = 41
                return True

            win.get_pid.side_effect = identify
            self.assertEqual(driver.foreground(), (41, 17))
            win.image_name.assert_not_called()
            # A non-activating popup must not redirect keyboard input. A
            # different foreground HWND must be reported, even for the same PID.
            driver.verify = Mock(return_value=41)
            win.visible.return_value = True
            win.minimized.return_value = False
            win.ancestor.return_value = 18
            current = driver.current()
            self.assertEqual(current.handle, 17)
            with self.assertRaisesRegex(Stop, "obscured"):
                driver.check_point(1, 1, current)
            win.foreground.return_value = 18
            self.assertEqual(driver.current().handle, 18)
            win.minimized.return_value = True
            with self.assertRaises(AppMissing):
                driver.current()

    def test_x11_session_and_cleanup(self):
        with (
            patch.dict(sys.modules, {"Xlib.display": Mock(), "PIL": Mock()}),
            patch.dict(os.environ, {"DISPLAY": ":1"}, clear=True),
            patch("subprocess.run") as run,
            patch("os.access", return_value=True),
        ):
            from agent.platforms.linux.driver import Linux

            driver = Linux("")
            run.return_value.stdout = "Active=yes\nLockedHint=yes"
            with self.assertRaises(Locked):
                driver.check_apps(["editor"])
            driver.display.close.assert_called_once()
            run.return_value.stdout = "Active=yes\nLockedHint=no"
            Linux("").check_apps(["editor"])
            active = Linux("")
            root = active.display.screen().root
            root.get_full_property.return_value.value = [17]
            active.exe = "/fixture"
            active.identity = Mock(return_value=41)
            window = active.display.create_resource_object.return_value
            child = Mock()
            child.query_tree.return_value.parent = window
            focus = active.display.get_input_focus.return_value
            focus.focus = child
            with patch("agent.platforms.linux.driver.xdo", return_value="41"):
                self.assertEqual(active.foreground(), (41, 17))
                focus.focus = root
                self.assertEqual(active.foreground(), (None, 17))
                focus.focus = child
            with patch("agent.platforms.linux.driver.xdo", return_value="17"):
                self.assertEqual(active.current().handle, 17)
                run.return_value.stdout = "Active=yes\nLockedHint=yes"
                with self.assertRaises(Locked):
                    active.current()
                with self.assertRaises(Locked):
                    active.activate("/fixture")
                run.return_value.stdout = "Active=yes\nLockedHint=no"
                # A popup outside the active window tree cannot receive input.
                child.query_tree.return_value.parent = root
                with self.assertRaisesRegex(Stop, "Unexpected keyboard focus"):
                    active.current()
            active.display.close()
