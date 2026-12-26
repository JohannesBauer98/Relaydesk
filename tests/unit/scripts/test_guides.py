"""Keep translations, operator commands and the public configuration reference aligned."""

import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from scripts.release import guides


class GuideTests(unittest.TestCase):
    def test_examples_are_unambiguous(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "guide.md"
            fixture.write_text("```sh\nrun one\n```\n\n```sh\nrun two\n```\n")
            for key in ("missing", "run"):
                with self.assertRaisesRegex(ValueError, "Check guide example"):
                    guides.commands(fixture, key)
            self.assertEqual(guides.commands(fixture, "run one"), "run one")

    def test_docker_reference_matches_compose_defaults(self):
        compose = Path("compose.yaml").read_text()
        defaults = dict(re.findall(r"\$\{([A-Z_]+):-([^}]*)\}", compose))
        self.assertEqual(defaults["RELAYDESK_PORT"], "8787")
        for language, empty in (("de", "Leer"), ("en", "Empty")):
            root = ET.parse(f"docs/website/{language}.html")
            docker = root.find(".//article[@id='docker']")
            definitions = {
                term.text: value
                for group in docker.iter("dl")
                for term, value in zip(group.findall("dt"), group.findall("dd"))
            }
            for name, default in defaults.items():
                with self.subTest(language=language, variable=name):
                    self.assertEqual(definitions[name].findtext("b"), default or empty)

    def test_reference_covers_agent_options_and_versioned_links(self):
        cli = Path("apps/agent/agent/cli/commands.py").read_text()
        flags = set(re.findall(r'"(--[a-z-]+)"', cli))
        snippets = guides.examples()
        for prefix in ("", "en/"):
            html, _ = guides.guide(prefix, "99.1.0", snippets)
            for name in flags:
                self.assertIn(name, html)
            self.assertIn("v99.1.0/Relaydesk-v99.1.0-source.zip", html)
            self.assertIn("/blob/v99.1.0/apps/agent/README.md", html)
            self.assertIn('id="ref-RELAYDESK_PORT"', html)
            self.assertNotIn("{source}", html)
            self.assertNotIn("{package}", html)
            self.assertNotIn("{home}", html)

    def test_agent_links_pin_translated_guides_and_keep_previous_versions(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(guides, "SITE", Path(folder)),
        ):
            root = Path(folder)
            guides.sync_guides("1.0.0", write=True)
            guides.sync_guides("2.0.0", write=True)
            index = (root / "llms.txt").read_text()
            for lang, page in (("", "en/docs"), ("de/", "docs")):
                html = (root / page / "index.html").read_text()
                for topic in guides.agent_guides.TOPICS:
                    name = f"{topic}.md"
                    base = root / "agents" / lang
                    pinned = f"agents/{lang}v2.0.0/{name}"
                    self.assertIn(pinned, index)
                    self.assertIn(pinned, html)
                    content = (root / pinned).read_text()
                    self.assertEqual(content, (base / name).read_text())
                    self.assertIn("v2.0.0", content)
                    self.assertIn("v1.0.0", (base / "v1.0.0" / name).read_text())
                    for link in re.findall(r"/agents/([^)]*)", content):
                        self.assertTrue((root / "agents" / link).is_file(), link)
            (root / "agents/server.md").write_text("stale")
            with self.assertRaisesRegex(ValueError, "stale"):
                guides.sync_guides("2.0.0")

    def test_missing_stale_and_untranslated_guides(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(guides, "SITE", Path(folder)),
        ):
            (Path(folder) / "en").mkdir()
            with self.assertRaisesRegex(ValueError, "stale"):
                guides.sync_guides("1.0.0")
            guides.sync_guides("1.0.0", write=True)
            guides.sync_guides("1.0.0")
            (Path(folder) / "en/docs/index.html").write_text("stale")
            with self.assertRaisesRegex(ValueError, "stale"):
                guides.sync_guides("1.0.0")
            with (
                patch.object(
                    guides, "guide", side_effect=[("", ["agent"]), ("", ["server"])]
                ),
                self.assertRaisesRegex(ValueError, "translation"),
            ):
                guides.sync_guides("1.0.0", write=True)
