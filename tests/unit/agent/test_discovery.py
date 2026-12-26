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
    def test_managed_macos_bundles(self):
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
            self.assertEqual(list(discovery.mac_apps(self.root, managed=True, target="/other")), [])
            verify.assert_not_called()
            self.assertEqual(list(discovery.mac_apps(self.root, managed=True, target=str(path))), [("Reader", path)])
            self.assertTrue(discovery.trusted_bundle(path))
            verify.return_value = False
            self.assertFalse(discovery.trusted_bundle(path))
            verify.reset_mock()
            for fields in [
                {"CFBundleIdentifier": "example.Password"},
                {"CFBundleIdentifier": ""},
                {"LSApplicationCategoryType": "public.app-category.developer-tools"},
            ]:
                file.write_bytes(plistlib.dumps(dict(info, **fields)))
                self.assertFalse(discovery.trusted_bundle(path))
            verify.assert_not_called()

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
    def test_selection_limit_does_not_truncate_discovery(self):
        entries = [(f"App{i}", Path(f"/bin/app{i}")) for i in range(90)]
        with patch.object(discovery, "linux_apps", return_value=entries):
            self.assertEqual(len(discovery.discover()), 90)
            self.assertEqual(len(discovery.discover(managed=True)), 90)

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_only_matching_system_cryptex_link_is_accepted(self):
        link = self.root / "Safari.app"
        link.symlink_to(self.root / "Other.app")
        with patch.object(discovery, "trusted_bundle", return_value=False) as validate:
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

    def test_signature_cache_invalidates_when_bundle_changes(self):
        path = self.root / "Fixture.app"
        self.addCleanup(discovery.signed_bundle.cache_clear)
        with patch.object(discovery.subprocess, "run") as verify:
            verify.return_value.returncode = 0
            self.assertTrue(discovery.signed_bundle(path, (1,)))
            self.assertTrue(discovery.signed_bundle(path, (1,)))
            verify.assert_called_once()
            verify.return_value.returncode = 1
            self.assertFalse(discovery.signed_bundle(path, (2,)))
            verify.side_effect = OSError()
            self.assertFalse(discovery.signed_bundle(path, (3,)))

    @patch("sys.platform", "darwin")
    def test_system_and_local_inventory_filters_target_and_duplicates(self):
        first = self.root / "Viewer.app"
        second = self.root / "Other.app"
        with patch.object(discovery, "mac_apps") as apps:
            apps.side_effect = [
                [("Viewer", first)], [("Alias", first), ("Viewer", second)],
                [], [("Viewer", first), ("Other", second)],
            ]
            self.assertEqual(
                discovery.discover(), {"Viewer": str(first), "Viewer (2)": str(second)}
            )
            self.assertEqual(discovery.discover(target=str(second)), {"Other": str(second)})

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_hidden_and_non_gui_registrations_do_not_enter_launcher(self):
        self.binary("reader", b"\x7fELF")
        for index, (category, command, flags) in enumerate([
            ("Viewer", "reader", "NoDisplay=true"),
            ("Viewer", "reader", "Terminal=true"),
            ("System;Viewer", "reader", ""),
            ("Other", "reader", ""),
            ("Viewer", "../reader", ""),
        ]):
            self.binary(
                f"entry{index}.desktop",
                f"[Desktop Entry]\nType=Application\nName=Reader\nCategories={category};\nExec={command}\n{flags}".encode(),
            )
        self.assertEqual(list(discovery.linux_apps(self.root, self.root)), [])

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_managed_inventory_ignores_invalid_and_background_bundles(self):
        info = dict(CFBundlePackageType="APPL", CFBundleExecutable="Reader",
                    CFBundleIdentifier="example.Reader")
        file = self.binary("Reader.app/Contents/Info.plist", b"invalid")
        self.binary("Reader.app/Contents/MacOS/Reader", b"fixture")
        self.binary(".Hidden.app/Contents/Info.plist", b"invalid")
        self.assertEqual(list(discovery.mac_apps(self.root, managed=True)), [])
        for change in [
            dict(CFBundleIdentifier=""), dict(LSBackgroundOnly=True),
            dict(LSUIElement=True), dict(CFBundleIdentifier="example.Terminal"),
            dict(LSApplicationCategoryType="public.app-category.utilities"),
            dict(LSApplicationCategoryType="unknown"),
        ]:
            file.write_bytes(plistlib.dumps(dict(info, **change)))
            with self.subTest(change=change), patch.object(discovery, "signed_bundle") as verify:
                self.assertEqual(list(discovery.mac_apps(self.root, managed=True)), [])
                verify.assert_not_called()
        file.write_bytes(plistlib.dumps(info))
        self.assertEqual(list(discovery.mac_apps(self.root, system=True)), [
            ("Reader", self.root / "Reader.app")
        ])

    def test_malformed_windows_binaries_and_missing_registry(self):
        path = self.binary("Reader.exe", b"bad")
        with patch("sys.platform", "win32"):
            self.assertFalse(discovery.windows_gui(path, [self.root]))
            path.write_bytes(b"MZ" + bytes(100))
            self.assertFalse(discovery.windows_gui(path, [self.root]))
            registry = MagicMock()
            registry.OpenKey.side_effect = OSError()
            with patch.dict(sys.modules, {"winreg": registry}):
                self.assertEqual(discovery.discover(), {})

    def test_incomplete_registration_cannot_be_trusted(self):
        with patch("sys.platform", "unsupported"):
            self.assertEqual(discovery.discover(), {})
        with patch("sys.platform", "linux"):
            self.assertFalse(discovery.installed(self.root))
            self.binary("large.desktop", b"x" * (256 * 1024 + 1))
            self.assertEqual(list(discovery.linux_apps(self.root, self.root)), [])
        with patch("sys.platform", "darwin"):
            path = self.root / "Example.app"
            self.assertFalse(discovery.trusted_bundle(path))
            info = dict(
                CFBundleExecutable="Reader",
                LSApplicationCategoryType="public.app-category.business",
            )
            self.binary("Example.app/Contents/Info.plist", plistlib.dumps(info))
            self.assertFalse(discovery.trusted_bundle(path))
            for bad_info in [
                [],
                dict(info, CFBundlePackageType="APPL", CFBundleExecutable="../Reader"),
                dict(info, CFBundlePackageType="APPL"),
            ]:
                (path / "Contents/Info.plist").write_bytes(plistlib.dumps(bad_info))
                self.assertFalse(discovery.installed(path))

    def test_substrings_do_not_hide_unrelated_apps(self):
        for name in ("Vimeo", "Transcript", "Newt.exe", "Description Reader"):
            self.assertIsNone(discovery._UNSAFE.search(name), name)
        for name in ("iTerm2", "AppleScript Editor", "nvim", "MacVim", "cmd.exe",
                     "gvim", "VimR", "wscript.exe", "cscript.exe", "osascript",
                     "gnome-terminal", "PowerShell", "wt.exe", "wsl.exe", "node.exe"):
            self.assertIsNotNone(discovery._UNSAFE.search(name), name)

    @unittest.skipIf(os.name == "nt", "POSIX bundle fixture")
    @patch("sys.platform", "darwin")
    def test_managed_signed_categories_read_metadata_once(self):
        info = dict(CFBundlePackageType="APPL", CFBundleExecutable="Reader",
                    CFBundleIdentifier="example.Reader",
                    LSApplicationCategoryType="public.app-category.books")
        self.binary("Reader.app/Contents/Info.plist", plistlib.dumps(info))
        self.binary("Reader.app/Contents/MacOS/Reader", b"fixture")
        with (
            patch.object(discovery, "signed_bundle", return_value=True) as signed,
            patch.object(plistlib, "load", wraps=plistlib.load) as read,
        ):
            self.assertEqual(list(discovery.mac_apps(self.root, managed=True)), [
                ("Reader", self.root / "Reader.app")
            ])
            read.assert_called_once()
            signed.assert_called_once()

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_additional_categories_preserve_explicit_denials(self):
        app = self.binary("reader", b"\x7fELF")
        for category in ("Science", "Science;RemoteAccess", "Science;IDE"):
            self.binary(
                category + ".desktop",
                f"[Desktop Entry]\nType=Application\nName={category}\nCategories={category};\nExec=reader\n".encode(),
            )
        self.assertEqual(list(discovery.linux_apps(self.root, self.root)), [("Science", app)])

    def test_registry_entry_removed_during_enumeration(self):
        registry = MagicMock()
        registry.QueryInfoKey.return_value = (1, 0, 0)
        registry.EnumKey.side_effect = OSError()
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(list(discovery.windows_apps()), [])
        self.assertEqual(registry.EnumKey.call_count, 2)
