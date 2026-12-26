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
        home.write_text(original.replace("v" + self.version, "v999.999.999"))
        Path("README.md").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "README title"):
            website(write=True)
        self.assertEqual(home.read_text(), original)

    def test_website_preserves_paths_for_published_layouts(self):
        update = self.sync["versioned_links"]
        old = "/blob/v0.2.3/src/agent/README.md"
        self.assertEqual(update(old, "0.2.3"), old)
        new = "/blob/v0.2.4/apps/agent/README.md"
        self.assertEqual(update(old, "0.2.4"), new)
        self.assertEqual(update(new, "0.2.4"), new)

    def test_generated_downloads_detect_drift_and_missing_assets(self):
        sync = self.sync["sync_pages"]
        for page in ("index.html", "en/index.html"):
            source = Path("apps/website") / page
            target = self.folder / source
            target.parent.mkdir(parents=True)
            target.write_bytes(source.read_bytes())
        os.chdir(self.folder)
        sync(write=True)
        sync()
        for name in ("downloads", "en/downloads"):
            page = Path("apps/website") / name / "index.html"
            page.write_text("stale")
            with self.assertRaisesRegex(ValueError, "stale"):
                sync()
            sync(write=True)
        with (
            patch.dict(sync.__globals__, SERVER="missing.zip"),
            self.assertRaisesRegex(ValueError, "Incorrect version or download links"),
        ):
            sync()

    def test_other_pages_render_without_download_links(self):
        sync = self.sync["sync_pages"]
        site = self.folder / "apps/website"
        site.mkdir(parents=True)
        (site / "index.html").write_bytes(Path("apps/website/index.html").read_bytes())
        source = self.folder / "docs/website"
        source.mkdir(parents=True)
        (source / "help.de.html").write_text("<main>Help for {tag}</main>")
        os.chdir(self.folder)
        with patch.dict(
            sync.__globals__,
            __file__=str(self.folder / "scripts/release/sync.py"),
            PAGES={("", "help"): ("Help", "Getting started")},
        ):
            sync(write=True)
            sync()
        page = (site / "help/index.html").read_text()
        self.assertIn(f"<main>Help for v{self.version}</main>", page)
        self.assertIn("<title>Help</title>", page)

    def test_changelog_release_rollover_and_drift(self):
        for name in ("CHANGELOG.md", "CHANGELOG.de.md", "README.md"):
            (self.folder / name).write_bytes(Path(name).read_bytes())
        for page in Path("apps/website").rglob("*.html"):
            dest = self.folder / page
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(page.read_bytes())
        os.chdir(self.folder)
        website = self.sync["website"]
        home = Path("apps/website/index.html")
        original = home.read_text()
        home.write_text(original.replace("/changelog/", "/missing/"))
        with self.assertRaisesRegex(ValueError, "Missing changelog links"):
            website()
        home.write_text(original)
        readme = Path("README.md")
        title = readme.read_text()
        readme.write_text(title + "\n## What's new in 1.0.0\n")
        with self.assertRaisesRegex(ValueError, "release notes"):
            website()
        readme.write_text(title)
        sync = self.sync["sync_changelog"]
        en, de = Path("CHANGELOG.md"), Path("CHANGELOG.de.md")
        release = "https://github.com/JohannesBauer98/Relaydesk/releases/tag/v99.0.0"
        heading = f"## [99.0.0]({release}) — 2027-01-01"
        en.write_text(
            en.read_text().replace("## [", f"{heading}\n\n- A & <B>\n\n## [", 1)
        )
        with self.assertRaisesRegex(ValueError, "Missing changelog translation"):
            sync("99.0.0")
        de.write_text(de.read_text().replace("## ", "## 99.0.0\n\n- Neu\n\n## ", 1))
        with self.assertRaisesRegex(ValueError, "stale"):
            sync("99.0.0")
        sync("99.0.0", write=True)
        sync("99.0.0")
        html = Path("apps/website/en/changelog/index.html").read_text()
        for prefix in ("", "en"):
            page = (Path("apps/website") / prefix / "changelog/index.html").read_text()
            self.assertIn('<details id="v99.0.0" open>', page)
            self.assertIn(f'<details id="v{self.version}">', page)
            self.assertEqual(page.count(" open>"), 1)
        self.assertIn("A &amp; &lt;B&gt;", html)
        self.assertIn(f"/releases/tag/v{self.version}", html)
        self.assertEqual(html.count("<small>Latest</small>"), 1)
        self.assertIn('href="/changelog/"', html)
        good = en.read_text()
        for old, new, error in [
            ("# Changelog", "History", "structure"),
            (heading, "## Next", "heading"),
            ("- A & <B>", "No bullet", "bullets"),
            ("- A & <B>", "- One\n\n- Two", "upgrade note"),
            (release, release + "1", "release link"),
            ("- A & <B>", "- More\n- Items", "translation"),
            ("- A & <B>", "- [Bad](javascript:alert)", "Unsupported"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                en.write_text(good.replace(old, new))
                sync("99.0.0")
        en.write_text(good)
        with self.assertRaisesRegex(ValueError, "newest"):
            sync(self.version)
        with self.assertRaisesRegex(ValueError, "Invalid changelog link"):
            sync.__globals__["inline"]("[Outside](../secret)")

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
            extra = release / "extra.zip"
            extra.touch()
            with self.assertRaisesRegex(ValueError, "inventory"):
                self.cli("--verify", str(release))
            extra.unlink()
            (release / "SHA256SUMS").write_text("bad")
            with self.assertRaisesRegex(ValueError, "Incorrect SHA256SUMS"):
                self.cli("--verify", str(release))
