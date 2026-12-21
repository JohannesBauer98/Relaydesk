"""X11 diagnostics and login registration without a real display or home directory."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent.platforms import linux
from native.linux import login


class NativeLinuxTests(unittest.TestCase):
    def setUp(self):
        module = Mock()
        self.driver = module.Linux.return_value
        self.display = self.driver.display
        self.display.has_extension.return_value = True
        self.display.intern_atom.side_effect = {
            "_NET_SUPPORTED": 7,
            "_NET_ACTIVE_WINDOW": 8,
        }.get
        self.supported = self.display.screen().root.get_full_property.return_value
        self.supported.value = [8]
        for context in (
            patch.dict(sys.modules, {"agent.platforms.linux.driver": module}),
            patch.dict(os.environ, {"DISPLAY": ":0.0"}, clear=True),
            patch("os.access", return_value=True),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_x11_session(self):
        linux.request_permissions()
        self.driver.check_apps.assert_called_once_with(())
        self.driver.capture.assert_not_called()
        self.driver.click.assert_not_called()
        self.supported.value = []
        self.display.has_extension.side_effect = lambda name: name != "XTEST"
        with self.assertRaisesRegex(RuntimeError, "window activation.*XTEST"):
            linux.request_permissions()

    def test_unsupported_sessions_do_not_open_display(self):
        for env in (
            {"DISPLAY": "remote:0"},
            {"DISPLAY": ""},
            {"WAYLAND_DISPLAY": "wayland-0"},
            {"XDG_SESSION_TYPE": "wayland"},
        ):
            with (
                patch.dict(os.environ, env),
                self.assertRaisesRegex(RuntimeError, "X11"),
            ):
                linux.request_permissions()
        self.display.has_extension.assert_not_called()

    def test_failed_checks(self):
        self.display.has_extension.side_effect = OSError("private")
        self.assertFalse(all(linux.checks().values()))
        self.driver.check_apps.assert_called_once_with(())
        self.display.has_extension.side_effect = None
        self.driver.check_apps.side_effect = OSError("private")
        with self.assertRaisesRegex(RuntimeError, "Unlocked session"):
            linux.request_permissions()


class LoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.exe = str(self.root / "Relaydesk Agent")
        self.path = self.root / "autostart" / "relaydesk-agent.desktop"
        for context in (
            patch.dict(os.environ, {"XDG_CONFIG_HOME": folder.name}),
            patch.object(login, "LAUNCHER", self.exe),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_enable_update_disable(self):
        self.assertFalse(login.autostart_enabled())
        login.set_autostart(True)
        self.assertTrue(login.autostart_enabled())
        expected = self.exe.replace("\\", "\\\\\\\\")
        self.assertIn(f'Exec="{expected}"\n', self.path.read_text(encoding="utf-8"))
        with patch.object(login, "LAUNCHER", self.exe + " 2"):
            self.assertFalse(login.autostart_enabled())
            login.set_autostart(True)
            self.assertTrue(login.autostart_enabled())
        login.set_autostart(False)
        login.set_autostart(False)
        self.assertFalse(self.path.exists())

    def test_unsafe_path(self):
        for suffix in ("\nExec=unexpected", "%f", "=value"):
            with (
                patch.object(login, "LAUNCHER", self.exe + suffix),
                self.assertRaises(RuntimeError),
            ):
                login.set_autostart(True)
        self.assertFalse(self.path.exists())

    def test_preserve_foreign_file_and_failed_write(self):
        self.path.parent.mkdir()
        self.path.write_text("foreign")
        for enabled in (True, False):
            with self.assertRaises(RuntimeError):
                login.set_autostart(enabled)
        self.assertEqual(self.path.read_text(), "foreign")
        self.path.unlink()
        with (
            patch.object(Path, "replace", side_effect=OSError()),
            self.assertRaises(RuntimeError),
        ):
            login.set_autostart(True)
        self.assertEqual(list(self.path.parent.iterdir()), [])
