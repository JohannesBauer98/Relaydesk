"""Exercise local GUI discovery without launching apps or contacting a server."""

import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent import discovery
from agent.__main__ import main


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def binary(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        file.chmod(0o755)
        return file

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_registered_apps_only(self):
        app = self.binary("sample-viewer", b"\x7fELF")
        self.binary("sample-terminal", b"\x7fELF")
        self.binary("script", b"#!/bin/sh")
        (self.root / "link").symlink_to(app)
        for label, command in [
            ("New Viewer", "sample-viewer %U"),
            ("Arg", "sample-viewer --eval hi"),
            ("Shell", "sample-terminal"),
            ("Script", "script"),
            ("Link", "link"),
            ("Invalid", ""),
        ]:
            self.binary(
                label + ".desktop",
                (
                    f"[Desktop Entry]\nType=Application\nName={label}\nCategories=Viewer;\nExec={command}\n"
                ).encode(),
            )
        with patch.object(
            discovery,
            "linux_apps",
            return_value=discovery.linux_apps(self.root, self.root),
        ):
            self.assertEqual(discovery.discover(), {"New Viewer": str(app)})

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_signed_app_without_static_entry(self):
        self.binary(
            "Editor.app/Contents/Info.plist",
            plistlib.dumps(
                {
                    "CFBundlePackageType": "APPL",
                    "CFBundleExecutable": "Editor",
                    "CFBundleIdentifier": "example.Editor",
                }
            ),
        )
        with patch.object(discovery, "signed_bundle", return_value=True) as verify:
            self.assertEqual(list(discovery.mac_apps(self.root)), [])
            self.binary("Editor.app/Contents/MacOS/Editor", b"fixture")
            self.assertEqual(
                dict(discovery.mac_apps(self.root)),
                {"Editor": self.root / "Editor.app"},
            )
            verify.return_value = False
            self.assertEqual(list(discovery.mac_apps(self.root)), [])
            (self.root / "Linked.app").symlink_to(self.root / "Editor.app")
            self.assertEqual(list(discovery.mac_apps(self.root)), [])

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_managed_does_not_send_third_party_inventory(self):
        def scan(folder, system=False):
            label = "Public" if system else "Private"
            return [(label, folder / (label + ".app"))]

        with patch.object(discovery, "mac_apps", side_effect=scan):
            self.assertEqual(set(discovery.discover()), {"Private", "Public"})
            self.assertEqual(set(discovery.discover(managed=True)), {"Public"})

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_manual_macos_bundles(self):
        info = {
            "CFBundlePackageType": "APPL",
            "CFBundleExecutable": "Reader",
            "CFBundleIdentifier": "example.Reader",
            "LSApplicationCategoryType": "public.app-category.productivity",
        }
        file = self.binary("Reader.app/Contents/Info.plist", plistlib.dumps(info))
        self.binary("Reader.app/Contents/MacOS/Reader", b"fixture")
        path = self.root / "Reader.app"
        with patch.object(discovery, "signed_bundle", return_value=True) as verify:
            self.assertTrue(discovery.trusted_bundle(path))
            verify.return_value = False
            self.assertFalse(discovery.trusted_bundle(path))
            verify.reset_mock()
            for fields in [
                {"CFBundleIdentifier": "example.Password"},
                {"LSApplicationCategoryType": "public.app-category.developer-tools"},
            ]:
                file.write_bytes(plistlib.dumps(dict(info, **fields)))
                self.assertFalse(discovery.trusted_bundle(path))
            verify.assert_not_called()
        requested = [
            "/Applications/Reader.app",
            "/tmp/Reader.app",
            "/Applications/../Reader.app",
        ]
        with (
            patch.object(Path, "glob", return_value=[Path(requested[0])]),
            patch.object(discovery, "trusted_bundle", return_value=True),
        ):
            apps, checked = discovery.manual_bundles({}, requested)
            self.assertEqual(apps, {"Reader": requested[0]})
            self.assertEqual(list(filter(checked.get, requested)), requested[:1])

    @patch("sys.platform", "win32")
    def test_windows_only_registered_gui_binaries_in_protected_roots(self):
        data = bytearray(160)
        data[:2] = b"MZ"
        data[60] = 64
        data[64:68] = b"PE\0\0"
        data[156] = 2
        app = self.binary("Reader.exe", data)
        self.assertTrue(discovery.windows_gui(app, [self.root]))
        self.assertFalse(discovery.windows_gui(app, [self.root / "other"]))
        registry = MagicMock()
        registry.QueryInfoKey.return_value = (4, 0, 0)
        registry.EnumKey.side_effect = lambda key, i: [
            "Reader.exe", "Wrong.exe", "Proxy.exe", "Invalid.exe"
        ][i]
        registry.QueryValue.side_effect = lambda key, name: {
            "Reader.exe": f'"{app}"',
            "Wrong.exe": str(app),
            "Proxy.exe": str(app) + " --arg",
            "Invalid.exe": None,
        }[name]
        with (
            patch.dict(sys.modules, winreg=registry),
            patch.dict(os.environ, {"ProgramFiles": str(self.root)}, clear=True),
        ):
            self.assertEqual(discovery.discover(), {"Reader": str(app)})
            self.assertEqual(registry.OpenKey.call_count, 2)
        data[156] = 3
        app.write_bytes(data)
        self.assertFalse(discovery.windows_gui(app, [self.root]))

    @patch("sys.platform", "linux")
    def test_managed_wire_limit_does_not_limit_desktop(self):
        entries = [(f"App{i}", Path(f"/bin/app{i}")) for i in range(90)]
        with patch.object(discovery, "linux_apps", return_value=entries):
            self.assertEqual(len(discovery.discover()), 90)
            self.assertEqual(len(discovery.discover(managed=True)), 64)

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_only_matching_system_cryptex_link_is_accepted(self):
        link = self.root / "Safari.app"
        link.symlink_to(self.root / "Other.app")
        with patch.object(discovery, "installed", return_value=False) as validate:
            for dest, allowed in [
                ("/tmp/Safari.app", False),
                (
                    "/System/Volumes/Preboot/Cryptexes/App/System/Applications/Other.app",
                    False,
                ),
                (
                    "/System/Volumes/Preboot/Cryptexes/App/System/Applications/Safari.app",
                    True,
                ),
            ]:
                validate.reset_mock()
                with patch.object(Path, "resolve", return_value=Path(dest)):
                    self.assertEqual(list(discovery.mac_apps(self.root)), [])
                self.assertEqual(validate.called, allowed)

    @patch("sys.argv", ["agent", "--list-desktop-apps"])
    @patch("agent.cli.commands.Api")
    def test_preview_stays_local(self, api):
        with (
            patch.object(discovery, "discover", return_value={"Test": "example"}),
            patch("builtins.print"),
        ):
            self.assertEqual(main(), 0)
        api.assert_not_called()

    @patch("sys.argv", ["agent", "--desktop"])
    @patch("agent.cli.commands.Api")
    def test_empty_discovery_cannot_claim(self, api):
        with (
            patch.object(discovery, "discover", return_value={}),
            patch("sys.stderr"),
            self.assertRaises(SystemExit),
        ):
            main()
        api.assert_not_called()
