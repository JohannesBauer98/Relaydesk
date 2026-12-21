"""Offline local policy and broker failure checks."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from relaydesk_client.errors import ApiError

from .__main__ import Target, load, poll
from .test_providers import EC2


class HostTests(unittest.TestCase):
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / "host.json"
            config.write_text('{"targets":{"same":{},"same":{}}}')
            with self.assertRaises(ValueError):
                load(config)
            config.write_text(json.dumps({"targets": {"vm": EC2, "duplicate": EC2}}))
            with self.assertRaises(ValueError):
                load(config)
            config.write_text(json.dumps({"targets": {"vm": EC2}}))
            self.assertNotIn(EC2["instance"], str(load(config)["vm"].report))

    def test_local_policy(self):
        with self.assertRaises(ValueError):
            Target("vm", dict(EC2, actions=["suspend"]))
        t = Target("vm", dict(EC2, actions=["start"]))
        with ThreadPoolExecutor(1) as executor, patch("host.providers.base.run") as cli:
            with self.assertRaises(ValueError):
                t.submit(executor, {"id": "1", "action": "shutdown"})
            cli.assert_not_called()

    def test_receipt_survives_disconnection(self):
        api = Mock()
        api.post.side_effect = [
            {"commands": [{"target": "vm", "action": "start", "id": "cmd"}]},
            ApiError("offline"),
            {"commands": []},
        ]
        t = Target("vm", EC2)
        receipts = []
        with (
            ThreadPoolExecutor(1) as executor,
            patch.object(t.machine, "status", return_value="off"),
            patch.object(
                t.machine, "perform", side_effect=RuntimeError("private")
            ) as perform,
            patch("builtins.print") as log,
        ):

            def tick():
                poll(api, {"vm": t}, executor, receipts)

            tick()
            with self.assertRaises(RuntimeError):
                t.pending.result(timeout=3)
            with self.assertRaises(ApiError):
                tick()
            self.assertEqual(receipts, [{"id": "cmd", "ok": False}])
            self.assertNotIn("private", str(log.call_args))
            tick()
            self.assertEqual(receipts, [])
            perform.assert_called_once_with("start")

    def test_bad_reply_keeps_receipts(self):
        from relaydesk_client.api import Api

        receipts = [{"id": "sample", "ok": True}]
        with patch("urllib.request.build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = b"{}"
            with self.assertRaises(ApiError):
                poll(Api("https://example.invalid", "sample"), {}, None, receipts)
        self.assertEqual(receipts, [{"id": "sample", "ok": True}])
