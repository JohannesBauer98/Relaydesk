"""Optional local Chrome checks. These pages and responses are fixtures."""

import os
import unittest
from unittest.mock import Mock

from agent.browser import BrowserTarget, google
from agent.worker import Stop, computer


@unittest.skipUnless(
    os.environ.get("RELAYDESK_TEST_CHROME") == "1", "opt-in local Chrome check"
)
class BrowserSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def fixture(self, url, html):
        ctx = self.browser.new_context(service_workers="block")
        self.addCleanup(ctx.close)
        ctx.route(
            "**/*", lambda route: route.fulfill(content_type="text/html", body=html)
        )
        page = ctx.new_page()
        page.goto(url)
        return page

    def test_computer_loop_with_local_html_and_mock_model(self):
        page = self.fixture(
            "https://test.invalid/",
            """
          <input style="position:absolute;top:0;left:0;height:40px;width:200px">
        """,
        )
        lease = Mock()
        lease.auth = {"id": 1, "lease": "mock"}
        lease.api.post.side_effect = [
            {
                "actions": [
                    {"type": "click", "x": 20, "y": 20, "button": "left"},
                    {"type": "type", "text": "Entered locally"},
                ],
                "result": None,
            },
            {"actions": [], "result": "Fixture complete"},
        ]
        self.assertEqual(
            computer(BrowserTarget(page, {"test.invalid"}), lease), "Fixture complete"
        )
        self.assertEqual(page.locator("input").input_value(), "Entered locally")
        self.assertTrue(lease.api.post.call_args.args[1]["image"].startswith("iVBOR"))

    def test_only_opt_in_can_reject_on_fixture(self):
        page = self.fixture(
            "https://www.google.com/search?q=fixture",
            """
          <div role="dialog" id="consent-bump">
            <button onclick="document.body.innerText='bad'">Accept all</button>
            <button onclick="this.parentNode.remove()">Reject all</button>
          </div>
          <div id="search"><a href="https://test.invalid/"><h3>Example fixture</h3></a></div>
        """,
        )
        with self.assertRaises(Stop):
            google(page, Mock(), True)
        self.assertEqual(
            google(page, Mock(), True, True), "Example fixture\nhttps://test.invalid/"
        )
        self.assertFalse(page.locator("#consent-bump").is_visible())
