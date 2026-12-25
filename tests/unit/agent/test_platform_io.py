"""Platform adapter contracts using synthetic OS handles and pixel buffers."""

import ctypes
from importlib import import_module
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from agent.desktop import AppMissing
from relaydesk_client.errors import Stop


class PlatformIO(unittest.TestCase):
    def setUp(self):
        self.pil = MagicMock()
        self.quartz = MagicMock()
        self.modules = {
            "PIL": self.pil,
            "Quartz": self.quartz,
            "ApplicationServices": Mock(),
            "AppKit": Mock(),
            "Xlib": Mock(),
            "Xlib.display": Mock(),
            "Xlib.ext": Mock(),
        }
        for context in (
            patch.dict(sys.modules, self.modules),
            patch.object(ctypes, "WinDLL", create=True),
            patch.object(ctypes, "WINFUNCTYPE", create=True),
            patch.dict(os.environ, {"DISPLAY": ":1"}, clear=True),
        ):
            context.start()
            self.addCleanup(context.stop)

        # Always import the adapters against this test's OS doubles.
        for platform in ("windows", "macos", "linux"):
            sys.modules.pop(f"agent.platforms.{platform}.driver", None)

    def test_windows_capture_bounds_and_cleanup(self):
        win = import_module("agent.platforms.windows.driver")

        driver = win.Windows("")
        pixels = ctypes.create_string_buffer(b"abcd")

        def bounds(handle, rect):
            rect._obj.right, rect._obj.bottom = dimensions
            return True

        def allocate(dc, header, mode, bits, *args):
            bits._obj.value = ctypes.addressof(pixels)
            return 23

        win.client_rect.side_effect = bounds
        win.create_bitmap.side_effect = allocate
        for dimensions in [(0, 10), (8000, 8000)]:
            with self.assertRaises(Stop):
                driver.capture(17)
        win.create_dc.assert_not_called()
        dimensions = (1, 1)
        win.print_window.side_effect = [False, True]
        with self.assertRaises(Stop):
            driver.capture(17)
        win.delete_dc.assert_called_once_with(win.create_dc.return_value)
        win.delete_object.assert_called_once_with(23)
        driver.capture(17)
        self.pil.Image.frombytes.assert_called_once_with(
            "RGB", (1, 1), b"abcd", "raw", "BGRX"
        )
        self.assertEqual(win.delete_object.call_count, 2)

    def test_windows_identity_and_restore(self):
        win = import_module("agent.platforms.windows.driver")

        driver = win.Windows("editor.exe")

        def identify(handle, pid):
            pid._obj.value = 42
            return True

        def image(process, flags, path, length):
            path.value = "Editor.EXE"
            return True

        win.get_pid.side_effect = identify
        win.image_name.side_effect = [False]
        with self.assertRaises(AppMissing):
            driver.verify(10)
        win.close_handle.assert_called_once()
        win.image_name.side_effect = image
        self.assertEqual(driver.verify(10), 42)
        win.callback = lambda fn: fn
        win.enumerate_windows.side_effect = lambda visit, data: visit(10, data)
        win.minimized.return_value = True
        with patch("subprocess.Popen") as launch:
            driver.activate("Editor.exe")
            win.restore.assert_called_once_with(10, 9)
            win.activate_window.assert_called_once_with(10)
            launch.assert_not_called()
            driver.activate("Other.exe")
            self.assertEqual(launch.call_args.args[0], ["Other.exe"])

    def test_windows_partial_shortcut_releases_keys_and_stops(self):
        win = import_module("agent.platforms.windows.driver")

        driver = win.Windows("")
        send = win.u.SendInput
        send.side_effect = [1, 2]
        with self.assertRaises(Stop):
            driver.shortcut("w")
        count, events, _ = send.call_args.args
        self.assertEqual(count, 2)
        self.assertEqual(
            [(e.payload.key.vk, e.payload.key.flags) for e in events],
            [(87, 2), (17, 2)],
        )
        send.side_effect = None
        send.return_value = 2
        driver.type_text("😀")
        self.assertEqual(
            [c.args[1][0].payload.key.scan for c in send.call_args_list[-2:]],
            [0xD83D, 0xDE00],
        )
        send.return_value = 0
        with self.assertRaises(Stop):
            driver.key("Enter")

    @patch("subprocess.run")
    def test_mac_capture_scopes_and_launch(self, run):
        from agent.platforms.macos.driver import Mac

        driver = Mac("")
        driver.activate("example.editor")
        self.assertEqual(
            run.call_args.args[0], ["/usr/bin/open", "-b", "example.editor"]
        )
        driver.capture(17)
        self.assertEqual(run.call_args.args[0][1:-1], ["-x", "-o", "-l17"])
        bounds = self.quartz.CGDisplayBounds.return_value
        bounds.size.width, bounds.size.height = 1440, 900
        self.assertEqual(driver.screen()[1], (1440, 900))
        self.assertEqual(run.call_args.args[0][1:-1], ["-x", "-m"])
        driver.check_session = Mock()
        lookup = self.modules[
            "AppKit"
        ].NSWorkspace.sharedWorkspace.return_value.URLForApplicationWithBundleIdentifier_
        lookup.return_value = None
        with self.assertRaises(AppMissing):
            driver.check_apps(["example.editor"])

    def test_mac_unicode_pointer_and_window_inventory(self):
        from agent.platforms.macos.driver import Mac

        driver = Mac("")
        q = self.quartz
        q.CGWindowListCopyWindowInfo.side_effect = [None, [{"kCGWindowNumber": 17}]]
        with self.assertRaises(Stop):
            driver.handles()
        self.assertEqual(driver.handles(), {17})
        driver.type_text("a😀")
        self.assertEqual(
            [c.args[1] for c in q.CGEventKeyboardSetUnicodeString.call_args_list],
            [3, 3],
        )
        driver.shortcut("w")
        self.assertEqual(q.CGEventSetFlags.call_args.args[1], q.kCGEventFlagMaskCommand)
        driver.key("Enter")
        driver.move(10, 20)
        driver.click(10, 20, False, True)
        self.assertEqual(
            [c.args[2] for c in q.CGEventSetIntegerValueField.call_args_list],
            [1, 1, 2, 2],
        )
        driver.scroll(5, -12)
        q.CGEventCreateScrollWheelEvent.assert_called_once_with(
            None, q.kCGScrollEventUnitPixel, 2, 12, -5
        )

    def test_linux_capture_cleanup_even_on_invalid_pixels(self):
        from agent.platforms.linux.driver import Linux

        driver = Linux("")
        display = driver.display
        window = display.create_resource_object.return_value
        window.get_geometry.return_value = SimpleNamespace(
            width=1, height=1, border_width=2
        )
        pixmap = window.composite_name_window_pixmap.return_value
        display.has_extension.return_value = False
        with self.assertRaises(Stop):
            driver.capture(7)
        window.composite_redirect_window.assert_not_called()
        display.has_extension.return_value = True
        for depth, data in [(16, b"abcd"), (24, b"a")]:
            pixmap.get_image.return_value = SimpleNamespace(depth=depth, data=data)
            with self.assertRaises(Stop):
                driver.capture(7)
        pixmap.get_image.return_value = SimpleNamespace(depth=32, data=b"abcd")
        driver.capture(7)
        self.assertEqual(pixmap.get_image.call_args.args[:4], (2, 2, 1, 1))
        self.assertEqual(pixmap.free.call_count, 3)
        self.assertEqual(window.composite_unredirect_window.call_count, 3)
        self.assertEqual(display.flush.call_count, 3)

    @patch("subprocess.run")
    def test_linux_local_only_and_fixed_input_commands(self, run):
        from agent.platforms.linux.driver import Linux

        for env in [{"DISPLAY": "remote:1"}, {"WAYLAND_DISPLAY": "wayland-0"}]:
            with patch.dict(os.environ, env), self.assertRaises(Stop):
                Linux("")
        driver = Linux("")
        root = driver.display.screen.return_value.root
        root.get_full_property.side_effect = [None, SimpleNamespace(value=[10, 11])]
        with self.assertRaises(Stop):
            driver.handles()
        self.assertEqual(driver.handles(), {10, 11})
        pointer = root.query_pointer.return_value
        pointer.root_x, pointer.root_y, pointer.child.id = 1, 2, 10
        driver.check_point(1, 2, SimpleNamespace(handle=10))
        with self.assertRaises(Stop):
            driver.check_point(1, 3, SimpleNamespace(handle=10))
        driver.type_text("--sample")
        self.assertEqual(
            run.call_args.args[0], ["/usr/bin/xdotool", "type", "--file", "-"]
        )
        self.assertEqual(run.call_args.kwargs["input"], "--sample")
        with patch("agent.platforms.linux.driver.xdo") as xdo:
            driver.move(1, 2)
            driver.click(1, 2, True, False)
            driver.scroll(-10000, 1)
            driver.shortcut("w")
            driver.key("ArrowUp")
            self.assertEqual(
                xdo.call_args_list,
                [
                    call("mousemove", 1, 2),
                    call("click", "--repeat", 1, 3),
                    call("click", "--repeat", 12, 6),
                    call("click", "--repeat", 1, 5),
                    call("key", "ctrl+w"),
                    call("key", "Up"),
                ],
            )

    def test_windows_window_list_and_pointer_failures(self):
        win = import_module("agent.platforms.windows.driver")

        driver = win.Windows("")
        win.callback = lambda fn: fn
        win.enumerate_windows.side_effect = lambda visit, data: (
            visit(8, data) and visit(9, data)
        )
        self.assertEqual(driver.handles(), {8, 9})
        win.enumerate_windows.side_effect = None
        win.enumerate_windows.return_value = False
        with self.assertRaises(Stop):
            driver.handles()
        win.u.SetCursorPos.return_value = False
        with self.assertRaises(Stop):
            driver.move(2, 4)
        with patch.object(win.time, "sleep"):
            driver.click(2, 4, True, True)
        driver.scroll(25, 50)
        self.assertEqual(
            [c.args[0] for c in win.u.mouse_event.call_args_list],
            [8, 16, 8, 16, 0x800, 0x1000],
        )
        driver.check_session = Mock()
        with (
            patch.object(win.Path, "is_file", return_value=False),
            self.assertRaises(AppMissing),
        ):
            driver.check_apps(["editor.exe"])
        win.foreground.return_value = 0
        self.assertEqual(driver.foreground(), (None, None))
        with self.assertRaises(AppMissing):
            driver.identity(0)
        win.open_process.return_value = None
        with self.assertRaises(Stop):
            driver.identity(10)

    @patch("subprocess.Popen")
    @patch("os.readlink")
    def test_linux_cached_window_is_revalidated(self, readlink, launch):
        linux = import_module("agent.platforms.linux.driver")

        driver = linux.Linux("")
        driver.check_session = Mock()
        exe = "/bin/editor"
        driver.activate(exe)
        self.assertEqual(launch.call_args.args[0], [exe])
        driver.windows[exe] = 12
        with patch.object(linux, "xdo", return_value="42") as xdo:
            readlink.return_value = "/bin/other"
            with self.assertRaises(AppMissing):
                driver.activate(exe)
            xdo.assert_called_once_with("getwindowpid", 12)
            readlink.return_value = exe
            driver.activate(exe)
            xdo.assert_called_with("windowactivate", 12)
            root = driver.display.screen.return_value.root
            root.get_full_property.side_effect = [None, SimpleNamespace(value=[12])]
            self.assertEqual(driver.foreground(), (None, None))
            xdo.side_effect = OSError()
            self.assertEqual(driver.foreground(), (None, 12))
            with self.assertRaises(Stop):
                driver.current()

    def test_mac_bundle_path_and_window_must_both_match(self):
        from agent.platforms.macos.driver import Mac

        driver = Mac("/Applications/Editor.app")
        app = Mock()
        driver.foreground_app = Mock(return_value=app)
        app.processIdentifier.return_value = 7
        app.bundleURL.return_value.path.return_value = "/Applications/Other.app"
        with self.assertRaises(AppMissing):
            driver.current()
        app.bundleURL.return_value.path.return_value = driver.bundle
        listing = self.quartz.CGWindowListCopyWindowInfo
        listing.return_value = []
        with self.assertRaises(AppMissing):
            driver.current()
        listing.return_value = [
            dict(
                kCGWindowOwnerPID=7,
                kCGWindowNumber=3,
                kCGWindowLayer=0,
                kCGWindowBounds=dict(X=10, Y=20, Width=100, Height=100),
            )
        ]
        window = driver.current()
        driver.check_point(10, 20, window)
        with self.assertRaises(Stop):
            driver.check_point(110, 120, window)

    def test_windows_incomplete_session_metadata_stops_before_capture(self):
        win = import_module("agent.platforms.windows.driver")
        driver = win.Windows("")
        win.session_info.side_effect = [False, True]
        for message in ["determine", "Invalid"]:
            with self.assertRaisesRegex(Stop, message):
                driver.check_session()
        win.free_session.assert_called_once()
        win.input_desktop.assert_not_called()
        self.pil.ImageGrab.grab.assert_not_called()
