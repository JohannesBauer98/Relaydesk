"""Exercise the shared worker and broker client without network access."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from relaydesk_client.api import Api
from relaydesk_client.errors import ApiError, StepStopped, Unauthorized


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.api = Api("https://console.example/", "fixture")
        opener = patch("relaydesk_client.transport.request.build_opener")
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)
        record = patch("relaydesk_client.transport.event")
        self.record = record.start()
        self.addCleanup(record.stop)

    def reply(self, body, size=None):
        response = io.BytesIO(body)
        response.headers = {
            "Content-Length": str(len(body) if size is None else size),
            "X-Request-ID": "a" * 32,
        }
        self.open.return_value = response
        return response

    def test_wire_and_trace(self):
        for endpoint, timeout, level in [("claim", 7, "DEBUG"), ("step", 70, "INFO")]:
            payload = {"id": 9, "input": "Zürich"}
            response = self.reply(b'{"ok":true}')
            self.assertEqual(self.api.post(endpoint, payload), {"ok": True})
            self.assertTrue(response.closed)
            req = self.open.call_args.args[0]
            self.assertEqual(
                req.full_url, f"https://console.example/api/agent/{endpoint}"
            )
            self.assertEqual(req.get_header("Authorization"), "Bearer fixture")
            self.assertEqual(json.loads(req.data), payload)
            self.assertEqual(self.open.call_args.kwargs["timeout"], timeout)
            self.assertEqual(self.record.call_args.args, ("REQUEST_OK", level))
            self.assertEqual(self.record.call_args.kwargs["request_id"], "a" * 32)
            self.assertNotIn("Zürich", str(self.record.call_args))

    def test_bad_responses_are_closed(self):
        for body, size in [
            (b"{}", 3),
            (b"{}", "bad"),
            (b"[", None),
            (b"null", None),
            (b"{}" + b" " * 999999, None),
        ]:
            response = self.reply(body, size)
            with self.assertRaises(ApiError):
                self.api.post("claim", {})
            self.assertTrue(response.closed)

    def test_refusals_close_response_and_control_retries(self):
        for endpoint, code, kind in [
            ("heartbeat", 403, Unauthorized),
            ("claim", 401, Unauthorized),
            ("verify", 422, Unauthorized),
            ("step", 409, StepStopped),
            ("step", 502, StepStopped),
            ("host", 502, ApiError),
            ("finish", 409, ApiError),
        ]:
            with self.subTest(endpoint=endpoint, code=code):
                body = io.BytesIO(b'{"detail":"private"}')
                self.open.side_effect = HTTPError(
                    "https://console.example", code, "", {}, body
                )
                with self.assertRaises(kind) as caught:
                    self.api.post(endpoint, {})
                self.assertIs(type(caught.exception), kind)
                self.assertNotIn("private", str(caught.exception))
                self.assertTrue(body.closed)
        self.open.side_effect = URLError(TimeoutError("private"))
        with self.assertRaises(ApiError):
            self.api.post("claim", {})
        self.assertEqual(self.record.call_args.args, ("NETWORK_TIMEOUT", "WARN"))

    def test_claim_and_step_boundaries(self):
        job = dict(
            id=1, kind="computer", lease="a" * 100, timeout=1800, app_paths=["/app"]
        )
        with patch.object(self.api, "post") as post:
            post.return_value = dict(job=job)
            self.assertEqual(self.api.claim({})["job"], job)
            for change in [
                dict(id=True),
                dict(lease=""),
                dict(timeout=1801),
                dict(trace_actions=1),
                dict(app_paths=[""]),
                dict(app_paths=["a"] * 65),
            ]:
                post.return_value = dict(job=dict(job, **change))
                with self.assertRaises(ApiError):
                    self.api.claim({})
            for actions, result in [
                ([], None),
                ([{}] * 9, None),
                ([1], None),
                ([], " "),
                ([], "x" * 12001),
                ([{}], "done"),
            ]:
                post.return_value = dict(actions=actions, result=result)
                with self.assertRaises(ApiError):
                    self.api.step({})
            for actions, result in [([{}] * 8, None), ([], "x" * 12000)]:
                post.return_value = dict(actions=actions, result=result)
                self.assertEqual(self.api.step({}), post.return_value)

    def test_broker_rejects_entire_invalid_batch(self):
        targets = [dict(key=k, actions=["start"]) for k in ("one", "two")]
        first = dict(target="one", action="start", id="a")
        second = dict(first, target="two", id="b")
        with patch.object(self.api, "post") as post:
            post.return_value = dict(commands=[first, second])
            self.assertEqual(self.api.poll_host(targets, []), [first, second])
            for change in [
                dict(target="one"),
                dict(target="other"),
                dict(id="a"),
                dict(id=""),
                dict(id="x" * 65),
                dict(action="stop"),
            ]:
                post.return_value = dict(commands=[first, dict(second, **change)])
                with self.assertRaises(ApiError):
                    self.api.poll_host(targets, [])

    def test_heartbeat_requires_explicit_boolean(self):
        for value in (True, False):
            self.reply(json.dumps({"cancel": value}).encode())
            self.assertIs(self.api.heartbeat({}), value)
        for value in (None, 0, "false"):
            self.reply(json.dumps({"cancel": value}).encode())
            with self.assertRaises(ApiError):
                self.api.heartbeat({})
