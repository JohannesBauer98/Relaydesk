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
        # Model protected system directories even on a group-writable checkout.
        self.addCleanup(os.umask, os.umask(0o077))
        system = patch.multiple(
            discovery, _LINUX_ROOT=self.root, _LINUX_UID=self.root.stat().st_uid
        )
        system.start()
        self.addCleanup(system.stop)

    def binary(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        file.chmod(0o755)
        return file

    def desktop(self, name, command, *, category="Viewer", flags="", prefix="usr"):
        return self.binary(
            f"{prefix}/share/applications/{name}.desktop",
            (
                f"[Desktop Entry]\nType=Application\nName={name}\n"
                f"Categories={category};\nExec={command}\n{flags}"
            ).encode(),
        )

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_registered_apps_only(self):
        app = self.binary("usr/bin/sample-viewer", b"\x7fELF")
        self.binary("usr/bin/sample-terminal", b"\x7fELF")
        self.binary("usr/bin/script", b"#!/bin/sh")
        (self.root / "usr/bin/link").symlink_to(app)
        for label, command in [
            ("New Viewer", "sample-viewer %U"),
            ("Arg", "sample-viewer --eval hi"),
            ("Shell", "sample-terminal"),
            ("Script", "script"),
            ("Link", "link"),
            ("Invalid", ""),
        ]:
            self.desktop(label, command)
        self.assertEqual(discovery.discover(), {"New Viewer": str(app)})

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_desktop_entries_select_exact_native_package_paths(self):
        expected = {}
        for label, relative in (
            ("Firefox ESR", "usr/lib/firefox-esr/firefox-esr"),
            ("Editor", "usr/bin/editor"),
            ("Multiarch", "usr/lib/aarch64-linux-gnu/reader/viewer"),
            ("Viewer", "usr/lib64/viewer/bin/viewer"),
            ("Player", "usr/lib32/player/run"),
            ("Mail", "usr/libexec/mail"),
            ("Vendor", "opt/Example Suite/bin/editor"),
            ("Local", "usr/local/lib/reader/reader"),
            ("Local Helper", "usr/local/libexec/viewer"),
        ):
            path = self.binary(relative, b"\x7fELF")
            self.desktop(label, f'"{path}" %u', category="Network;WebBrowser")
            expected[label] = str(path)
        self.binary("usr/lib/firefox-esr/unregistered", b"\x7fELF")
        self.desktop("Unregistered", "unregistered")
        self.desktop("Missing", "missing")
        self.desktop("Z Alias", expected["Viewer"])
        with patch.object(discovery.subprocess, "run") as run:
            self.assertEqual(discovery.discover(), expected)
            self.assertEqual(discovery.discover(managed=True), expected)
            self.assertEqual(
                discovery.discover(managed=True, target=expected["Viewer"]),
                {"Viewer": expected["Viewer"]},
            )
            run.assert_not_called()

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_fixed_search_order_and_desktop_overrides(self):
        app = self.binary("usr/bin/viewer", b"\x7fELF")
        self.binary("usr/local/bin/viewer", b"\x7fELF")
        local = self.binary("usr/local/bin/editor", b"\x7fELF")
        game = self.binary("usr/games/puzzle", b"\x7fELF")
        self.desktop("Viewer", "viewer %F")
        self.desktop("Editor", "editor", prefix="usr/local")
        self.desktop("Puzzle", "puzzle", category="Game")
        self.desktop("Hidden", "viewer")
        self.desktop("Hidden", "viewer", prefix="usr/local", flags="Hidden=true")
        self.desktop("Spoof", "viewer", prefix="home/user/.local")
        self.binary("usr/bin/blocked", b"#!/bin/sh")
        self.binary("usr/local/bin/blocked", b"\x7fELF")
        self.desktop("Blocked", "blocked")
        with patch.dict(
            os.environ, PATH=str(local.parent),
            XDG_DATA_DIRS=str(self.root / "home/user/.local/share"),
        ):
            self.assertEqual(
                discovery.discover(managed=True),
                {"Viewer": str(app), "Editor": str(local), "Puzzle": str(game)},
            )
        (self.root / "usr/local/share/applications").chmod(0o777)
        self.assertEqual(dict(discovery.linux_apps())["Hidden"], app)
        self.assertNotIn("Editor", dict(discovery.linux_apps()))

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_rejects_untrusted_paths_wrappers_and_unsafe_packages(self):
        app = self.binary("opt/reader/bin/viewer", b"\x7fELF")
        (app.parent / "alias").symlink_to(app)
        (self.root / "opt/linked").symlink_to(app.parent, target_is_directory=True)
        self.binary("opt/reader/bin/wrapper", b"#!/bin/sh")
        self.binary("opt/terminal/bin/viewer", b"\x7fELF")
        self.binary("usr/lib-other/viewer", b"\x7fELF")
        self.binary("home/user/viewer", b"\x7fELF")
        self.binary("usr/lib/privileged", b"\x7fELF").chmod(0o4755)
        for name in ("flatpak", "snap", "bash", "libviewer.so.1"):
            self.desktop(name, self.binary(f"usr/lib/{name}", b"\x7fELF"))
        rejected = (
            "opt/linked/viewer",
            "opt/reader/bin/alias",
            "opt/reader/bin/wrapper",
            "opt/reader/bin/../bin/viewer",
            "opt/terminal/bin/viewer",
            "usr/lib-other/viewer",
            "home/user/viewer",
            "usr/lib/privileged",
        )
        for i, program in enumerate(rejected):
            self.desktop(f"Rejected{i}", self.root / program)
        self.desktop("Extra options", f"{app} --private-window %u")
        self.desktop("Settings", app, category="Viewer;Settings")
        self.desktop("Flatpak launcher", "/usr/bin/flatpak run example.Reader")
        self.desktop("Relative", "opt/reader/bin/viewer")
        self.desktop("Writable", app).chmod(0o666)
        self.assertEqual(discovery.discover(managed=True), {})
        self.desktop("Reader", app)
        with patch.object(discovery, "_LINUX_UID", -1):
            self.assertEqual(discovery.discover(managed=True), {})
        for part in (app, app.parent, app.parent.parent):
            part.chmod(0o775)
            self.assertEqual(discovery.discover(managed=True), {})
            part.chmod(0o755)
        self.assertEqual(discovery.discover(managed=True), {"Reader": str(app)})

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
        self.binary("usr/bin/reader", b"\x7fELF")
        for index, (category, command, flags) in enumerate([
            ("Viewer", "reader", "NoDisplay=true"),
            ("Viewer", "reader", "Terminal=true"),
            ("System;Viewer", "reader", ""),
            ("Other", "reader", ""),
            ("Viewer", "../reader", ""),
        ]):
            self.desktop(f"entry{index}", command, category=category, flags=flags)
        self.assertEqual(list(discovery.linux_apps()), [])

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
            self.binary("usr/share/applications/large.desktop", b"x" * (256 * 1024 + 1))
            self.assertEqual(list(discovery.linux_apps()), [])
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
        app = self.binary("usr/bin/reader", b"\x7fELF")
        for category in ("Science", "Science;RemoteAccess", "Science;IDE"):
            self.desktop(category, "reader", category=category)
        self.assertEqual(list(discovery.linux_apps()), [("Science", app)])

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_linux_desktop_utilities_require_both_registration_and_executable(self):
        expected = {}
        for program in ("xfce4-about", "galculator", "gucharmap"):
            path = self.binary(f"usr/bin/{program}", b"\x7fELF")
            self.desktop(program, program, category="GTK;Utility")
            expected[program] = str(path)
        categorized = {}
        for category in (
            "Clock", "Dictionary", "Chart", "FlowChart", "ContactManagement", "ProjectManagement",
        ):
            name = category.lower()
            path = self.binary(f"usr/bin/{name}", b"\x7fELF")
            self.desktop(name, path, category=f"Utility;{category}")
            categorized[name] = str(path)
        self.assertEqual(discovery.discover(managed=True), {**expected, **categorized})
        self.desktop("xfce4-about", self.binary("opt/example/xfce4-about", b"\x7fELF"), category="Utility")
        self.desktop("galculator", "galculator", category="Utility;Settings")
        self.desktop("gucharmap", "gucharmap --edit", category="Utility")
        self.desktop("Another", "xfce4-about", category="Utility")
        self.desktop("Galculator", "galculator", category="Utility", prefix="home/tester")
        with patch.dict(os.environ, XDG_DATA_HOME=str(self.root / "home/tester/share")):
            catalog = discovery.LocalCatalog(managed=True)
        self.assertEqual(catalog.apps, categorized)
        self.assertNotIn(expected["galculator"], catalog.details)

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_restricted_tools_have_reasons_even_with_supported_categories(self):
        expected = {}
        for program, category, reason in (
            ("xfce4-appfinder", "Utility", "Can run commands"),
            ("xfce4-screenshooter", "Graphics", "Can capture other apps"),
            ("exo-open", "WebBrowser", "Opens a default app"),
            ("files", "Filesystem", "File management"),
            ("prefs", "HardwareSettings", "Settings panel"),
            ("secrets", "Security", "System tool"),
            ("remote", "RemoteAccess", "Remote access tool"),
            ("debug", "Development", "Developer tool"),
            ("term", "ConsoleOnly", "Can run commands"),
        ):
            path = self.binary(f"usr/bin/{program}", b"\x7fELF")
            self.desktop(program, path, category=f"Clock;{category}")
            expected[program] = reason
        self.assertEqual(discovery.discover(managed=True), {})
        catalog = discovery.LocalCatalog(managed=True)
        self.assertEqual({row["name"]: row["reason"] for row in catalog.unavailable}, expected)
        self.assertTrue(all("path" not in row for row in catalog.unavailable))

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_catalog_lists_all_visible_registrations_without_expanding_grants(self):
        binary = self.binary("usr/bin/reader", b"\x7fELF")
        self.desktop("Reader", "reader", flags="Icon=org.sample.Reader")
        self.desktop("Terminal", "reader", flags="Terminal=true")
        self.desktop("Tool", "reader", category="Utility")
        self.desktop("Settings", "reader", category="Settings;Viewer")
        self.desktop("Link", "reader --open private-value", flags="Icon=/tmp/logo.svg")
        self.desktop("Missing", "missing")
        self.desktop("Broken", '"')
        self.desktop("Hidden", "reader", flags="Hidden=true")
        self.desktop("No menu", "reader", flags="NoDisplay=true")
        self.desktop("Service", "", flags="DBusActivatable=true")
        self.desktop("Writable", "reader").chmod(0o666)
        self.desktop("Personal", "reader", prefix="home/tester/.local")
        self.binary("var/lib/snapd/desktop/applications/example.desktop",
                    b"[Desktop Entry]\nType=Application\nName=Snap\nExec=/snap/bin/example")
        exported = self.desktop("Flatpak", "flatpak run example.Reader", prefix="var/lib/flatpak/app/test")
        link = self.root / "var/lib/flatpak/exports/share/applications/example.Reader.desktop"
        link.parent.mkdir(parents=True)
        link.symlink_to(exported)
        self.desktop("User Flatpak", "flatpak run example.Photo", prefix="home/tester/.local/share/flatpak/exports")
        with (
            patch.object(Path, "home", return_value=self.root / "home/tester"),
            patch.dict(os.environ, {"XDG_DATA_HOME": "relative", "XDG_DATA_DIRS": "relative"}),
            patch.object(discovery.subprocess, "run") as run,
        ):
            catalog = discovery.LocalCatalog(managed=True)
            self.assertEqual(catalog.apps, {"Reader": str(binary)})
            self.assertEqual(catalog.details[str(binary)], dict(
                desktop_id="Reader.desktop", icon="org.sample.Reader"
            ))
            unavailable = {app["name"]: app for app in catalog.unavailable}
            self.assertEqual(list(unavailable), [
                "Flatpak", "Link", "Missing", "Personal", "Service", "Settings", "Snap",
                "Terminal", "Tool", "User Flatpak", "Writable",
            ])
            self.assertEqual(unavailable["Snap"]["reason"], "Snap launcher")
            self.assertEqual(unavailable["Flatpak"]["reason"], "Flatpak launcher")
            self.assertNotIn("icon", unavailable["Link"])
            self.assertNotIn("private-value", repr(unavailable))
            self.assertTrue(all("path" not in app for app in catalog.unavailable))
            with patch.object(discovery.linux_entries, "extra_directories", side_effect=AssertionError):
                self.assertEqual(discovery.discover(managed=True), catalog.apps)
                self.assertEqual(discovery.discover(managed=True, target=str(link)), {})
            run.assert_not_called()

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    @patch("sys.platform", "linux")
    def test_catalog_xdg_precedence_nested_ids_and_invalid_files(self):
        binary = self.binary("usr/bin/viewer", b"\x7fELF")
        self.desktop("Viewer", "viewer").rename(self.root / "usr/share/applications/viewer.desktop")
        self.desktop("Spoof", "viewer", prefix="personal").rename(
            self.root / "personal/share/applications/viewer.desktop"
        )
        self.desktop("Vendor", "viewer", prefix="vendor")
        self.desktop("Local", "viewer", prefix="personal")
        self.desktop("Vendor", "viewer", prefix="personal", flags="Hidden=true")
        self.desktop("XDG", "viewer", prefix="vendor")
        self.desktop("Nested", "viewer", prefix="personal").rename(
            self.root / "personal/share/applications/foo-bar.desktop"
        )
        folder = self.root / "vendor/share/applications"
        (folder / "foo").mkdir()
        self.desktop("Lower", "viewer", prefix="vendor").rename(folder / "foo/bar.desktop")
        (folder / "loop").symlink_to(folder)
        (folder / "bad.desktop").symlink_to(binary)
        (folder / "mimeinfo.cache").touch()
        os.mkfifo(folder / "pipe.desktop")
        self.binary("vendor/share/applications/broken.desktop", b"\xff")
        self.binary("vendor/share/applications/invalid.desktop", b"[Desktop Entry]\nName=bad")
        self.desktop("Missing name", "viewer", prefix="vendor", flags="Name=")
        self.desktop("Bad\tName", "viewer", prefix="vendor")
        self.desktop("Z" * 100, "viewer", prefix="vendor", flags="Name=" + "Z" * 256)
        with patch.dict(os.environ, XDG_DATA_HOME=str(self.root / "personal/share"),
                        XDG_DATA_DIRS=f"{folder.parent}:{folder.parent}:{self.root}/usr/share"):
            catalog = discovery.LocalCatalog(managed=True)
        self.assertEqual(catalog.apps, {"Viewer": str(binary)})
        self.assertEqual([app["name"] for app in catalog.unavailable], ["Local", "Nested", "XDG"])

    @unittest.skipIf(os.name == "nt", "POSIX desktop entry fixture")
    def test_desktop_metadata_is_bounded_even_when_file_changes(self):
        entry = self.desktop("Reader", "reader")
        # A check of the filename alone cannot protect against replacement by a pipe.
        with patch("os.fstat", return_value=os.stat_result((0,) * 10)):
            self.assertIsNone(discovery.linux_entries.read_entry(entry))
        self.assertEqual(
            discovery.linux_entries.display_details({"Icon": "file:///tmp/icon"}, "bad\nid"),
            {},
        )

    def test_registry_entry_removed_during_enumeration(self):
        registry = MagicMock()
        registry.QueryInfoKey.return_value = (1, 0, 0)
        registry.EnumKey.side_effect = OSError()
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(list(discovery.windows_apps()), [])
        self.assertEqual(registry.EnumKey.call_count, 2)
