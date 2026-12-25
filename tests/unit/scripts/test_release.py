"""Release verification uses fixture git and container responses only."""

import io
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.build import package_agents


def archive(name="source", data="fixture"):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as out:
        out.writestr(name, data)
    stream.seek(0)
    return stream


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = Path.cwd()
        self.addCleanup(os.chdir, self.root)
        self.script = str(self.root / "scripts/release/sync.py")
        with patch.object(sys, "path", sys.path.copy()):
            self.sync = runpy.run_path(self.script)
        self.version = self.sync["VERSION"]

    def cli(self, *args):
        with (
            patch.object(sys, "argv", [self.script, *args]),
            patch.object(sys, "path", sys.path.copy()),
            redirect_stdout(io.StringIO()) as output,
        ):
            runpy.run_path(self.script, run_name="__main__")
        self.assertIn("Checked Relaydesk", output.getvalue())

    def test_website_detects_invalid_versions_stale_links_and_missing_guidance(self):
        website = self.sync["website"]
        with (
            patch.dict(website.__globals__, VERSION="invalid"),
            self.assertRaisesRegex(ValueError, "Invalid VERSION"),
        ):
            website()
        for page in Path("apps/website").rglob("*.html"):
            dest = self.folder / page
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(page.read_bytes())
        os.chdir(self.folder)
        home = Path("apps/website/index.html")
        original = home.read_text()
        for old, new, error in [
            ("v" + self.version, "v999.999.999", "stale"),
            ("Aktuelle Version", "Older", "download links"),
            ("Selected apps", "Unavailable", "setup guidance"),
        ]:
            home.write_text(original.replace(old, new))
            with self.assertRaisesRegex(ValueError, error):
                website()
        home.write_text(original + "\n/blob/v" + self.version + "/src/agent/README.md")
        Path("README.md").write_text("wrong")
        with (
            patch.dict(website.__globals__, VERSION="99.0.0"),
            self.assertRaisesRegex(ValueError, "README title"),
        ):
            website(write=True)
        self.assertIn("/apps/agent/README.md", home.read_text())

    def test_source_packaging_rejects_missing_sources_and_links(self):
        with self.assertRaises(FileNotFoundError):
            package_agents.build(self.folder, set())
        os.chdir(self.folder)
        Path("VERSION").write_text(self.version)
        Path("LICENSE").symlink_to("VERSION")
        with self.assertRaisesRegex(ValueError, "LICENSE"):
            runpy.run_path(
                str(self.root / "scripts/build/package_agents.py"), run_name="__main__"
            )

    def test_container_requires_matching_marker_and_downloads(self):
        check = self.sync["check_container"]
        with (
            patch(
                "subprocess.check_output",
                side_effect=subprocess.CalledProcessError(1, "docker"),
            ),
            self.assertRaisesRegex(SystemExit, "Cannot read"),
        ):
            check("fixture")
        with (
            patch("subprocess.check_output", return_value=b"old"),
            self.assertRaisesRegex(SystemExit, "expected"),
        ):
            check("fixture")
        version = self.version.encode()
        with (
            patch(
                "subprocess.check_output", side_effect=[version, archive().getvalue()]
            ),
            self.assertRaisesRegex(SystemExit, "Unexpected file list"),
        ):
            check("fixture")
        package_agents.build(self.folder)

        def read(cmd):
            self.assertEqual(cmd[:4], ["docker", "exec", "fixture", "cat"])
            return (
                version
                if cmd[-1] == "/app/VERSION"
                else (self.folder / Path(cmd[-1]).name).read_bytes()
            )

        with patch("subprocess.check_output", side_effect=read):
            self.cli("--container", "fixture")

    def test_archive_roundtrip_rejects_modified_content_and_manifest(self):
        with self.assertRaisesRegex(ValueError, "Different content"):
            self.sync["compare"](archive(data="changed"), archive())
        release = self.folder / "assets"
        with (
            patch("subprocess.check_output", return_value=b" M VERSION"),
            self.assertRaisesRegex(SystemExit, "clean checkout"),
        ):
            self.cli("--build", str(release))
        self.assertFalse(release.exists())
        patterns = [*package_agents.COMMON, *package_agents.DESKTOP]
        for names in package_agents.NATIVE.values():
            patterns.extend("apps/agent/native/" + name for name in names)
        tracked = "\0".join(
            str(p) for pattern in patterns for p in Path().glob(pattern)
        ).encode()

        def git(command):
            if command[1] == "status":
                return b""
            self.assertEqual(command[1:], ["ls-files", "-z"])
            return tracked

        def export(command, check):
            self.assertTrue(check)
            self.assertEqual(command[1], "archive")
            Path(command[-2]).write_bytes(archive().getvalue())

        with (
            patch("subprocess.check_output", side_effect=git),
            patch("subprocess.run", side_effect=export),
        ):
            self.cli("--build", str(release))
            self.cli("--verify", str(release))
            (release / "SHA256SUMS").write_text("bad")
            with self.assertRaisesRegex(ValueError, "Incorrect SHA256SUMS"):
                self.cli("--verify", str(release))
