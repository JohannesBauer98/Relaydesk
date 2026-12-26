"""Platform adapter contracts using synthetic OS handles and pixel buffers."""

import ctypes
from importlib import import_module
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from agent.desktop import AppMissing, Window
from agent.workspace import Workspace
from relaydesk_client.errors import FocusChanged, Stop


class PlatformIO(unittest.TestCase):
    def setUp(self):
        self.pil = MagicMock()
        self.quartz = MagicMock()
        self.modules = {
            "PIL": self.pil,
            "Quartz": self.quartz,
            "ApplicationServices": Mock(),
            "objc": Mock(),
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
        self.assertEqual(driver.app_path((42, 10)), "editor.exe")
        self.assertIsNone(driver.app_path((44, 10)))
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
        for key, code in (("w", 13), ("f", 3), ("z", 6)):
            driver.shortcut(key)
            self.assertEqual(q.CGEventCreateKeyboardEvent.call_args.args[1], code)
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
        driver.handles = Mock(return_value={12})
        driver.windows[exe] = 12
        with patch.object(linux, "xdo", return_value="42") as xdo:
            readlink.return_value = "/bin/other"
            with self.assertRaises(AppMissing):
                driver.activate(exe)
            xdo.assert_called_once_with("getwindowpid", 12)
            readlink.return_value = exe
            driver.activate(exe)
            xdo.assert_called_with("windowactivate", 12)
            driver.handles.return_value = set()
            driver.activate(exe)
            self.assertNotIn(exe, driver.windows)
            self.assertEqual(launch.call_count, 2)
            readlink.side_effect = OSError()
            self.assertIsNone(driver.app_path((42, 12)))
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

    def test_windows_capture_releases_dc_on_allocation_failures(self):
        win = import_module("agent.platforms.windows.driver")
        driver = win.Windows("")
        win.client_rect.return_value = False
        with self.assertRaisesRegex(Stop, "bounds"):
            driver.capture(10)

        def rect(_, out):
            out._obj.right = out._obj.bottom = 8
            return True

        win.client_rect.side_effect = rect
        win.create_dc.side_effect = [None, 12]
        win.create_bitmap.return_value = None
        for reason in ["capture", "bitmap"]:
            with self.assertRaisesRegex(Stop, reason):
                driver.capture(10)
        win.delete_dc.assert_called_once_with(12)
        win.delete_object.assert_not_called()
        win.print_window.assert_not_called()

    def test_windows_desktop_identity_requires_readable_name(self):
        win = import_module("agent.platforms.windows.driver")
        driver = win.Windows("")
        active = ctypes.c_int(0)

        def session(_, session_id, kind, result, size):
            result._obj.value = ctypes.addressof(active)
            size._obj.value = ctypes.sizeof(active)
            return True

        win.session_info.side_effect = session
        win.input_desktop.side_effect = [None, 8]
        win.object_info.return_value = False
        for message in ["accessible", "identify"]:
            with self.assertRaisesRegex(Stop, message):
                driver.check_session()
        win.close_desktop.assert_called_once_with(8)

    def test_windows_visibility_and_input(self):
        win = import_module("agent.platforms.windows.driver")
        driver = win.Windows("editor.exe")
        driver.check_session = Mock()
        driver.check_apps([])
        self.assertEqual(driver.screen()[0], self.pil.ImageGrab.grab.return_value)
        win.foreground.return_value = 12
        win.get_pid.return_value = False
        with self.assertRaises(AppMissing):
            driver.foreground()
        win.callback = lambda fn: fn
        win.visible.side_effect = [False, True, True]
        win.enumerate_windows.side_effect = lambda visit, _: (
            visit(11, 0) and visit(12, 0)
        )
        driver.verify = Mock(return_value=4)
        win.minimized.return_value = False
        with patch("subprocess.Popen") as launch:
            driver.activate("editor.exe")
            launch.assert_not_called()
        win.restore.assert_not_called()
        win.activate_window.assert_called_once_with(12)
        win.client_rect.return_value = False
        with self.assertRaisesRegex(Stop, "bounds"):
            driver.current()
        win.ancestor.return_value = 12
        driver.check_point(10, 20, SimpleNamespace(handle=12))
        driver.move(10, 20)
        win.u.SetCursorPos.assert_called_once_with(10, 20)
        driver.scroll(0, 0)
        win.u.mouse_event.assert_not_called()
        win.u.SendInput.side_effect = [4, 0]
        driver.shortcut("a")
        with self.assertRaises(Stop):
            driver.shortcut("a")
        self.assertEqual(win.u.SendInput.call_count, 2)

    def mac_window_fixture(self, bundle="org.example.Reader"):
        mac = import_module("agent.platforms.macos.driver")
        driver = mac.Mac(bundle)
        app = Mock()
        app.bundleIdentifier.return_value = driver.bundle
        app.bundleURL.return_value.path.return_value = driver.bundle
        app.processIdentifier.return_value = 41
        driver.foreground_app = Mock(return_value=app)
        focused = Mock()
        mac.AX.AXUIElementCopyAttributeValue.return_value = (0, focused)
        mac.AX.AXValueGetValue.return_value = (
            True,
            Mock(x=0, y=30, width=1920, height=1050),
        )
        mac.AX.__bundle__ = Mock()
        read_id = Mock()

        def bind(bundle, functions, signatures):
            functions["_AXUIElementGetWindow"] = read_id

        self.modules["objc"].loadBundleFunctions.side_effect = bind
        old = dict(
            kCGWindowOwnerPID=41,
            kCGWindowNumber=17,
            kCGWindowLayer=0,
            kCGWindowBounds=dict(X=0, Y=30, Width=1920, Height=1050),
        )
        driver.windows = Mock(return_value=[old, dict(old, kCGWindowNumber=19)])
        return driver, focused, read_id

    @patch("sys.platform", "darwin")
    def test_mac_command_n_distinguishes_identical_windows(self):
        driver, focused, read_id = self.mac_window_fixture("com.apple.Safari")
        old, new = driver.windows.return_value
        driver.windows.return_value = [old]
        driver.handles = Mock(return_value={17})
        driver.shortcut = Mock(
            side_effect=lambda _: driver.windows.return_value.append(new)
        )
        target = Workspace({"Safari": driver.bundle}, driver, Mock(), restricted=True)
        target.window = Window(41, 17, 0, 30, 1920, 1050)
        target.active = "Safari"
        # A stale focus sample between observations must restart verification.
        read_id.side_effect = [(0, handle) for handle in (19, 17, 19, 19, 19)]
        with patch("agent.desktop.time.monotonic", side_effect=range(6)):
            target.act({"type": "keypress", "keys": ["cmd", "n"]})
        driver.shortcut.assert_called_once_with("n")
        self.assertEqual(read_id.call_args_list, [call(focused, None)] * 5)
        self.assertEqual(target.focus, (41, 19))
        self.assertEqual(target.owned, {(41, 19)})
        with self.assertRaisesRegex(Stop, "obscured"):
            driver.check_point(10, 40, target.window)
        read_id.side_effect = None
        read_id.return_value = (0, 17)
        with self.assertRaises(FocusChanged):
            target.shortcut("w")
        driver.shortcut.assert_called_once_with("n")
        self.quartz.CGEventPost.assert_not_called()

    def test_mac_identical_windows_in_an_app_selected_by_path(self):
        path = str(Path.cwd() / "Fixture Editor.app")
        driver, _, read_id = self.mac_window_fixture(path)
        for handle in (19, 17, 19):
            read_id.return_value = (0, handle)
            self.assertEqual(driver.current(), Window(41, handle, 0, 30, 1920, 1050))
            self.assertEqual(driver.foreground(), (41, handle))
        app = driver.foreground_app.return_value
        app.bundleURL.return_value.path.return_value = str(Path.cwd() / "Other.app")
        with self.assertRaisesRegex(AppMissing, "path"):
            driver.current()
        self.quartz.CGEventPost.assert_not_called()

    def test_mac_window_id_must_be_visible_and_belong_to_foreground_process(self):
        driver, _, read_id = self.mac_window_fixture()
        old, new = driver.windows.return_value
        driver.windows.return_value = [
            old,
            new,
            dict(old, kCGWindowNumber=20, kCGWindowOwnerPID=42),
            dict(old, kCGWindowNumber=21, kCGWindowLayer=1),
        ]
        for result in ((1, 17), (0, 0), (0, 20), (0, 21), (0, 99)):
            with self.subTest(result=result), self.assertRaises(AppMissing):
                read_id.return_value = result
                driver.current()
        ax = self.modules["ApplicationServices"]
        ax.AXValueGetValue.assert_not_called()
        ax.AXUIElementCopyAttributeValue.return_value = (1, None)
        read_id.reset_mock()
        with self.assertRaises(AppMissing):
            driver.foreground()
        read_id.assert_not_called()
        self.quartz.CGEventPost.assert_not_called()

    def test_mac_missing_app_and_unavailable_accessibility_geometry(self):
        mac = import_module("agent.platforms.macos.driver")
        driver = mac.Mac("org.example.Editor")
        driver.check_session = Mock()
        url = mac.NSWorkspace.sharedWorkspace.return_value.URLForApplicationWithBundleIdentifier_.return_value
        url.path.return_value = str(mac.Path.cwd())
        driver.check_apps(["org.example.Editor", str(mac.Path.cwd())])
        with (
            patch.object(mac.Path, "is_dir", return_value=False),
            self.assertRaises(AppMissing),
        ):
            driver.check_apps(["org.example.Editor"])
        driver.foreground_app = Mock()
        driver.foreground_app.return_value.bundleIdentifier.return_value = "other"
        with self.assertRaises(AppMissing):
            driver.current()
        mac.AX.AXUIElementCopyAttributeValue.return_value = (0, Mock())
        mac.AX.AXValueGetValue.return_value = (False, None)
        with self.assertRaisesRegex(AppMissing, "geometry"):
            driver.focused_bounds(7)

    def test_linux_missing_prerequisites_and_cyclic_window_tree(self):
        linux = import_module("agent.platforms.linux.driver")
        driver = linux.Linux("")
        with (
            patch("subprocess.run") as run,
            patch("os.access", side_effect=[False, True, False]),
        ):
            run.return_value.stdout = "Active=yes\nLockedHint=no"
            with self.assertRaisesRegex(Stop, "xdotool"):
                driver.check_session()
            with self.assertRaises(AppMissing):
                driver.check_apps(["/missing"])
        driver.display.close.assert_called_once()
        driver = linux.Linux("")
        driver.check_session = Mock()
        driver.identity = Mock(return_value=5)
        driver.exe = "sample"
        focus = driver.display.get_input_focus.return_value.focus
        focus.query_tree.return_value.parent = focus
        with patch.object(linux, "xdo", return_value="12") as xdo:
            with self.assertRaisesRegex(Stop, "keyboard focus"):
                driver.current()
            driver.scroll(0, 0)
            xdo.assert_called_once_with("getactivewindow")
        root = driver.display.screen.return_value.root
        root.id = 9
        root.query_pointer.return_value = SimpleNamespace(
            root_x=1, root_y=2, child=root
        )
        with self.assertRaisesRegex(Stop, "obscured"):
            driver.check_point(1, 2, SimpleNamespace(handle=10))
        self.assertEqual(root.query_pointer.call_count, 32)
        self.assertEqual(driver.screen()[0], self.pil.ImageGrab.grab.return_value)
