"""Verify site navigation and downloadable worker archives offline."""

import json
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from scripts.build import package_agents


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids = []
        self.links = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.append(values["id"])
        for attr in ("href", "src"):
            if values.get(attr):
                self.links.append(values[attr])


class DistributionTests(unittest.TestCase):
    def test_local_website_assets_routes_and_fragments(self):
        root = Path("apps/website")
        pages = {path: Page(path) for path in root.rglob("*.html")}
        self.assertIn(root / "index.html", pages)
        for path, page in pages.items():
            self.assertEqual(len(page.ids), len(set(page.ids)), path)
            for link in page.links:
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                target = path
                if url.path:
                    base = root if url.path.startswith("/") else path.parent
                    target = base / url.path.lstrip("/")
                    if target.is_dir():
                        target /= "index.html"
                with self.subTest(page=path, link=link):
                    self.assertTrue(target.is_file())
                    if url.fragment:
                        self.assertIn(url.fragment, pages[target].ids)

    def test_each_download_includes_shared_code_and_only_its_native_shell(self):
        version = Path("VERSION").read_text().strip()
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            package_agents.build(folder)
            for target in ("macos", "linux", "windows", "cli"):
                with (
                    self.subTest(target=target),
                    ZipFile(folder / f"{target}-source.zip") as archive,
                ):
                    checkout = folder / target
                    archive.extractall(checkout)
                    result = subprocess.run(
                        [sys.executable, "-E", "-S", "-m", "agent", "--help"],
                        cwd=checkout, capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("--token-file", result.stdout)
                    names = archive.namelist()
                    self.assertEqual(len(names), len(set(names)))
                    self.assertEqual(
                        json.loads(archive.read("relaydesk.json")),
                        dict(version=version, source=True, target=target),
                    )
                    for file in (
                        "agent.py",
                        "packages/relaydesk_client/api.py",
                        "packages/relaydesk_diagnostics/__init__.py",
                        "apps/agent/agent/runtime/worker.py",
                    ):
                        self.assertEqual(archive.read(file), Path(file).read_bytes())
                    for platform in package_agents.NATIVE:
                        self.assertEqual(
                            any(
                                n.startswith(f"apps/agent/native/{platform}/")
                                for n in names
                            ),
                            platform == target,
                        )
                    self.assertFalse(
                        any(n.endswith((".env", ".sqlite3", ".log")) for n in names)
                    )
