"""Rehearse release preparation and publication gates without a live release."""

import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.release import local


class LocalReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.addCleanup(os.chdir, Path.cwd())

    def test_prepare_both_languages_and_preserve_history(self):
        for name in ("VERSION", "README.md", "CHANGELOG.md", "CHANGELOG.de.md"):
            shutil.copyfile(name, self.root / name)
        shutil.copytree(local.SITE, self.root / local.SITE)
        os.chdir(self.root)
        extra = local.SITE / "unrelated/index.html"
        extra.parent.mkdir()
        extra.write_text("Old news")
        before = extra.stat().st_mtime_ns
        data = {
            "version": "99.1.0",
            "date": "2030-01-02",
            "changes": [{"en": "New feature", "de": "Neue Funktion"}],
            "upgrade": {"en": "[Guide](README.md)", "de": "[Anleitung](README.md)"},
        }
        old = Path("VERSION").read_text().strip()
        for bad in [
            {"version": "latest"},
            {"changes": [{"en": "New", "de": " "}]},
            {"upgrade": {"en": "Two\nlines"}},
        ]:
            with self.assertRaises(ValueError):
                local.prepare({**data, **bad})
        with (
            self.assertRaises(subprocess.CalledProcessError),
            patch(
                "subprocess.run", side_effect=subprocess.CalledProcessError(1, "sync")
            ),
        ):
            local.prepare({k: v for k, v in data.items() if k != "upgrade"})
        self.assertEqual(Path("VERSION").read_text().strip(), old)
        with (
            patch.object(sys, "argv", ["local", "prepare"]),
            patch.object(sys, "stdin", io.StringIO(json.dumps(data))),
        ):
            runpy.run_path(local.__file__, run_name="__main__")
        self.assertEqual(extra.stat().st_mtime_ns, before)
        self.assertIn("git switch --detach v99.1.0", Path("README.md").read_text())
        for lang, prefix in [("de", ""), ("en", "en")]:
            html = (local.SITE / prefix / "changelog/index.html").read_text()
            self.assertIn(data["changes"][0][lang], html)
            self.assertIn(f'id="v{old}"', html)
            self.assertEqual(html.count('id="v99.1.0"'), 1)
            guide = (local.SITE / prefix / "docs/index.html").read_text()
            self.assertIn("v99.1.0/Relaydesk-v99.1.0-cli-source.zip", guide)
            self.assertNotIn(f"download/v{old}/", guide)
            downloads = (local.SITE / prefix / "downloads/index.html").read_text()
            self.assertEqual(downloads.count("/releases/download/v99.1.0/"), 7)
            self.assertIn("changelog/#v99.1.0", downloads)
            self.assertNotIn(f"download/v{old}/", downloads)
            demo = (local.SITE / prefix / "demo/index.html").read_text()
            self.assertIn("/blob/v99.1.0/LICENSE", demo)
        with self.assertRaisesRegex(ValueError, "newer"):
            local.prepare(data)

    def test_only_current_verified_release_can_proceed(self):
        stable = dict(tagName=local.sync.TAG, isDraft=False, isPrerelease=False)
        with (
            patch("subprocess.run") as download,
            patch.object(local.sync, "assets") as verify,
        ):
            for responses, message in [
                ([b" M VERSION"], "clean"),
                ([b"", json.dumps(dict(stable, isDraft=True))], "stable"),
                ([b"", json.dumps(dict(stable, isPrerelease=True))], "stable"),
                ([b"", json.dumps(dict(stable, tagName="v0.0.0"))], "stable"),
                ([b"", json.dumps(stable), "head", "different"], "HEAD"),
            ]:
                with (
                    patch("subprocess.check_output", side_effect=responses),
                    self.assertRaisesRegex(ValueError, message),
                ):
                    local.verify_live_release()
            download.assert_not_called()
            verify.assert_not_called()
            responses = [b"", json.dumps(stable), "head", "head"]
            with (
                patch("subprocess.check_output", side_effect=responses),
                patch.object(sys, "argv", ["local", "verify-live"]),
            ):
                local.main()
            args = download.call_args.args[0]
            self.assertEqual(args.count("--pattern"), 7)
            folder = Path(args[args.index("--dir") + 1])
            verify.assert_called_once_with(folder, create=False)
            self.assertFalse(folder.exists())
            download.side_effect = subprocess.CalledProcessError(1, "gh")
            with (
                patch("subprocess.check_output", side_effect=responses),
                self.assertRaises(subprocess.CalledProcessError),
            ):
                local.verify_live_release()
            verify.assert_called_once()
