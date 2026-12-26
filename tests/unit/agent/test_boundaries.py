"""Simulate broken replies without a desktop, credentials or network."""

import json
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch

from agent.permissions.actions import validate
from agent.runtime.execution import reported
from agent.runtime.lease import Lease
from relaydesk_client.api import Api
from relaydesk_client.errors import ApiError, Stop


class BoundaryTests(unittest.TestCase):
    def test_action_contract(self):
        fixtures = (
            Path(__file__).resolve().parents[3] / "contracts/examples/actions.json"
        )
        for allowed, action, *modifier in json.loads(fixtures.read_text()):
            with self.subTest(action=action):
                if allowed:
                    validate(action, 20, 20, *modifier)
                else:
                    with self.assertRaises(Stop):
                        validate(action, 20, 20, *modifier)

    def test_start_requires_positive_acknowledgement(self):
        for response in ({}, {"ok": False}, {"ok": 1}, None):
            with self.subTest(response=response):
                api, stop = self.api, Mock()
                stop.exists.return_value = False
                self.read.return_value = json.dumps(response).encode()
                lease = Lease(
                    api,
                    dict(id=1, lease="sample", timeout=60, trace_actions=True),
                    stop,
                )
                with self.assertRaises(Stop):
                    with reported(lease, step=1, index=1):
                        self.fail("Action entered without acknowledgement")

    def setUp(self):
        self.api = Api("https://example.invalid", "sample")
        opener = patch("urllib.request.build_opener")
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)
        self.read = self.open.return_value.__enter__.return_value.read

    def test_invalid_claim_is_retryable(self):
        for raw in (b"", b"[]", b"{}", b'{"job":{}}'):
            with self.subTest(body=raw), self.assertRaises(ApiError):
                self.read.return_value = raw
                self.api.claim({})

    def test_interrupted_read(self):
        self.read.side_effect = IncompleteRead(b"partial")
        with self.assertRaises(ApiError):
            self.api.claim({})

    def test_finish_fits_wire_limit(self):
        self.read.return_value = b'{"status":"succeeded"}'
        payload = dict(id=1, lease="sample", result="日" * 12000, error="")
        self.api.finish(payload)
        body = self.open.call_args.args[0].data
        self.assertEqual(json.loads(body), payload)
        self.assertLessEqual(len(body), 65536)

    def test_strict_reply_types_and_no_automatic_replay(self):
        for method, reply in (
            (self.api.heartbeat, {"cancel": 0}),
            (self.api.step, {"result": None, "actions": []}),
            (self.api.finish, {"status": "running"}),
            (self.api.report_action, {"ok": 1}),
        ):
            with self.subTest(method=method.__name__):
                self.read.return_value = json.dumps(reply).encode()
                self.open.reset_mock()
                with self.assertRaises(ApiError):
                    method({})
                self.open.assert_called_once()

    def test_host_batch_validated_before_dispatch(self):
        command = {"target": "one", "action": "start", "id": "sample"}
        for bad in (
            command,
            dict(command, target="unknown"),
            dict(command, action="shutdown"),
        ):
            self.read.return_value = json.dumps({"commands": [command, bad]}).encode()
            with self.assertRaises(ApiError):
                self.api.poll_host([{"key": "one", "actions": ["start"]}], [])
