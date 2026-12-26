"""Verify site navigation and downloadable worker archives offline."""

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile

from scripts.build import package_agents


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.language = None
        self.canonicals = []
        self.alternates = []
        self.descriptions = []
        self.titles = []
        self.schemas = []
        self.capture = None
        self.ids = []
        self.links = []
        self.fields = set()
        self.examples = {}
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "html":
            self.language = values["lang"]
        elif tag == "link" and values.get("rel") == "canonical":
            self.canonicals.append(values["href"])
        elif tag == "link" and values.get("rel") == "alternate":
            self.alternates.append((values["hreflang"], values["href"]))
        elif tag == "meta" and values.get("name") == "description":
            self.descriptions.append(values["content"].strip())
        elif tag == "title":
            self.capture = self.titles
        elif tag == "script" and values.get("type") == "application/ld+json":
            self.capture = self.schemas
        if "id" in values:
            self.ids.append(values["id"])
        if "data-field" in values:
            self.fields.add(values["data-field"])
        if "data-example" in values:
            self.examples[values["data-example"]] = values
        for attr in ("href", "src"):
            if values.get(attr):
                self.links.append(values[attr])

    def handle_data(self, data):
        if self.capture is not None:
            self.capture.append(data.strip())

    def handle_endtag(self, tag):
        if tag in ("title", "script"):
            self.capture = None


class DistributionTests(unittest.TestCase):
    def test_homepage_examples_supply_every_preview_field(self):
        root = Path("apps/website")
        for language, prefix in (("de", ""), ("en", "en")):
            with self.subTest(language=language):
                page = Page(root / prefix / "index.html")
                self.assertEqual(
                    list(page.examples), ["invoice", "address", "report", "shipment"]
                )
                self.assertTrue(
                    {"task", "status", "receipt", "pool", "original"} <= page.fields
                )
                for name, button in page.examples.items():
                    self.assertIn(button["aria-controls"], page.ids)
                    selected = name == "invoice"
                    self.assertEqual(button["aria-pressed"], str(selected).lower())
                    # The invoice uses the static markup as its source.
                    if not selected:
                        for field in page.fields:
                            self.assertTrue(button[f"data-{field}"].strip(), field)

    def test_search_metadata_and_sitemap(self):
        root = Path("apps/website")
        origin = "https://www.relaydesk.johannes-bauer.dev"
        pages = {}
        for path in root.rglob("index.html"):
            route = path.relative_to(root).as_posix().removesuffix("index.html")
            if route in ("demo/", "en/demo/"):
                home = "/" if route == "demo/" else "/en/"
                self.assertIn(f'content="0;url={home}#workflow"', path.read_text())
                continue
            pages[f"{origin}/{route}"] = Page(path)
        sitemap = ET.parse(root / "sitemap.xml")
        ns = {"": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locations = [loc.text for loc in sitemap.findall("url/loc", ns)]
        self.assertCountEqual(locations, pages.keys())
        robots = RobotFileParser()
        robots.parse((root / "robots.txt").read_text().splitlines())
        self.assertEqual(robots.site_maps(), [f"{origin}/sitemap.xml"])
        titles, descriptions = set(), set()
        for url, page in pages.items():
            with self.subTest(url=url):
                self.assertTrue(robots.can_fetch("Googlebot", url))
                self.assertEqual(page.canonicals, [url])
                self.assertEqual(len(page.titles), 1)
                self.assertEqual(len(page.descriptions), 1)
                for value, seen in (
                    (page.titles[0], titles),
                    (page.descriptions[0], descriptions),
                ):
                    self.assertTrue(value)
                    self.assertNotIn(value, seen)
                    seen.add(value)
                self.assertCountEqual(
                    [lang for lang, _ in page.alternates], ["de", "en", "x-default"]
                )
                links = dict(page.alternates)
                self.assertEqual(links[page.language], url)
                self.assertEqual(links["x-default"], links["de"])
                for lang in ("de", "en"):
                    other = pages[links[lang]]
                    self.assertEqual(other.language, lang)
                    self.assertCountEqual(other.alternates, page.alternates)
                if url in (origin + "/", origin + "/en/"):
                    self.assertEqual(len(page.schemas), 1)
                    app = json.loads(page.schemas[0])
                    self.assertEqual(app["@type"], "SoftwareApplication")
                    self.assertEqual(app["url"], url)
                    self.assertEqual(app["inLanguage"], page.language)
                else:
                    self.assertFalse(page.schemas)

    def test_local_website_assets_routes_and_fragments(self):
        root = Path("apps/website")
        pages = {path: Page(path) for ext in ("*.html", "*.svg") for path in root.rglob(ext)}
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
