"""Local desktop discovery uses only catalog paths, without launching apps."""

import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import catalog
from agent.__main__ import main


class CatalogTests(unittest.TestCase):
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

    @patch("sys.platform", "linux")
    def test_known_binary_only(self):
        app = self.binary("mousepad", b"\x7fELF")
        self.binary("galculator", b"#!/bin/sh")
        other = self.binary("unknown", b"\x7fELF")
        (self.root / "gedit").symlink_to(other)
        with patch.object(
            catalog, "locations", return_value=[(self.root, catalog.LINUX)]
        ):
            self.assertEqual(catalog.discover(), {"Mousepad": str(app)})

    @patch("sys.platform", "darwin")
    def test_bundle_requires_installed_executable(self):
        self.binary(
            "Editor.app/Contents/Info.plist",
            plistlib.dumps(
                {"CFBundlePackageType": "APPL", "CFBundleExecutable": "Editor"}
            ),
        )
        with patch.object(
            catalog, "locations", return_value=[(self.root, {"Editor": "Editor.app"})]
        ):
            self.assertEqual(catalog.discover(), {})
            self.binary("Editor.app/Contents/MacOS/Editor", b"fixture")
            self.assertEqual(
                catalog.discover(), {"Editor": str(self.root / "Editor.app")}
            )

    @patch("sys.platform", "darwin")
    def test_manual_macos_bundles(self):
        info = {"CFBundlePackageType": "APPL", "CFBundleExecutable": "Reader",
                "CFBundleIdentifier": "example.Reader",
                "LSApplicationCategoryType": "public.app-category.productivity"}
        file = self.binary("Reader.app/Contents/Info.plist", plistlib.dumps(info))
        self.binary("Reader.app/Contents/MacOS/Reader", b"fixture")
        path = self.root / "Reader.app"
        with patch.object(catalog, "signed_bundle", return_value=True) as verify:
            self.assertTrue(catalog.trusted_bundle(path))
            verify.return_value = False
            self.assertFalse(catalog.trusted_bundle(path))
            verify.reset_mock()
            for fields in [{"CFBundleIdentifier": "example.Password"},
                           {"LSApplicationCategoryType": "public.app-category.developer-tools"}]:
                file.write_bytes(plistlib.dumps(dict(info, **fields)))
                self.assertFalse(catalog.trusted_bundle(path))
            verify.assert_not_called()
        requested = ["/Applications/Reader.app", "/tmp/Reader.app", "/Applications/../Reader.app"]
        with patch.object(Path, "glob", return_value=[Path(requested[0])]), patch.object(
            catalog, "trusted_bundle", return_value=True
        ):
            apps, checked = catalog.manual_bundles({}, requested)
            self.assertEqual(apps, {"Reader": requested[0]})
            self.assertEqual(list(filter(checked.get, requested)), requested[:1])

    @patch("sys.platform", "win32")
    def test_windows_binary(self):
        app = self.binary("notepad.exe", b"MZ")
        with patch.object(
            catalog, "locations", return_value=[(self.root, catalog.SYSTEM32)]
        ):
            self.assertEqual(catalog.discover(), {"Notepad": str(app)})

    @patch("sys.argv", ["agent", "--list-desktop-apps"])
    @patch("agent.__main__.Api")
    def test_preview_stays_local(self, api):
        with (
            patch.object(catalog, "discover", return_value={"Test": "example"}),
            patch("builtins.print"),
        ):
            self.assertEqual(main(), 0)
        api.assert_not_called()

    @patch("sys.argv", ["agent", "--desktop"])
    @patch("agent.__main__.Api")
    def test_empty_catalog_cannot_claim(self, api):
        with (
            patch.object(catalog, "discover", return_value={}),
            patch("sys.stderr"),
            self.assertRaises(SystemExit),
        ):
            main()
        api.assert_not_called()
