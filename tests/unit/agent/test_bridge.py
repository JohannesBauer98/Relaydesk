"""Private-pipe tests with no real desktop, vault or console."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent import bridge
from agent.release import VERSION
from agent.profile import Profile, StopSignal
from agent.runtime.options import ExecutionMode
from relaydesk_client.errors import ApiError, Unauthorized


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.get_password.return_value = None
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        for context in (
            patch.object(Path, "home", return_value=Path(home.name)),
            patch("agent.profile.vault", return_value=self.store),
            patch("agent.bridge.os.geteuid", return_value=501, create=True),
            patch("agent.platforms.windows.standard_user", return_value=True),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.data = {
            "url": "https://console.example.com",
            "token": "fixture-secret",
            "mode": "managed",
        }

    def invoke(self, command, data=None, code=0):
        events = []
        raw = json.dumps(data).encode() + b"\r\n" if data else b""

        def send(status, **fields):
            events.append(dict(status=status, **fields))

        result = bridge.main([command], io.BytesIO(raw), send)
        self.assertEqual(result, code, events)
        self.assertNotIn("fixture-secret", json.dumps(events))
        return events[-1]

    @patch("agent.profile.Api.post", return_value={"verified": True})
    def test_verify_load_reuse_forget(self, post):
        self.assertIsNone(self.invoke("load")["profile"])
        saved = self.invoke("verify", self.data)
        self.assertIn("did not confirm", saved["status"])
        self.assertEqual(
            saved["profile"], {k: v for k, v in self.data.items() if k != "token"}
        )
        post.assert_called_once_with("verify", {"platform": bridge.PLATFORM, "agent_version": VERSION})
        self.store.get_password.return_value = self.store.set_password.call_args.args[
            -1
        ]
        self.assertEqual(self.invoke("load")["profile"], saved["profile"])
        self.invoke("verify", dict(self.data, token=""))
        self.invoke(
            "verify", dict(self.data, token="", url="https://elsewhere.example.com"), 1
        )
        self.assertEqual(post.call_count, 2)
        self.invoke("forget")
        self.store.delete_password.assert_called_once()

    @patch("agent.profile.Api.post")
    def test_failed_registration_never_overwrites(self, post):
        post.side_effect = [
            Unauthorized("fixture-secret"),
            ApiError("fixture-secret"),
            {"verified": False},
            {"verified": True, "compatible": False},
            {"verified": True, "compatible": "yes"},
        ]
        for _ in range(5):
            self.invoke("verify", self.data, 1)
        self.store.set_password.assert_not_called()
        self.store.get_password.side_effect = RuntimeError("fixture-secret")
        self.invoke("load", code=1)

    @patch("agent.profile.Api.post")
    def test_invalid_profiles_do_not_call_console(self, post):
        for change in (
            {"mode": "other"},
            {"url": "http://remote.example"},
            {"url": "https://user@host"},
            {"url": "https://host:99999"},
            {"token": "bad\nvalue"},
            {"token": "x" * 17000},
        ):
            self.invoke("verify", dict(self.data, **change), 1)
        self.invoke("other", code=1)
        post.assert_not_called()

    def test_parent_disconnect_stops_polling(self):
        self.store.get_password.return_value = json.dumps(dict(self.data, revision="fixture"))

        def run(profile, stop, send):
            self.assertTrue(stop.wait(2))
            self.assertTrue(stop.exists())
            return 0

        with patch.object(Profile, "run", run):
            self.assertEqual(bridge.main(["start", "managed", "fixture"], io.BytesIO(), Mock()), 0)

    @patch("builtins.print")
    @patch("agent.runtime.polling.random.uniform", side_effect=lambda low, high: high)
    @patch("agent.discovery.discover", return_value={})
    @patch("agent.profile.Api.post")
    def test_backoff_resets_and_revocation_stops(self, post, *_):
        post.side_effect = [ApiError("offline")] * 6 + [
            {"job": None},
            ApiError("offline"),
            Unauthorized("revoked"),
        ]
        stop = StopSignal()
        stop.wait = Mock()
        with patch.object(stop, "exists", return_value=False):
            self.assertEqual(Profile(**self.data).run(stop, Mock()), 1)
        self.assertEqual(
            [call.args[0] for call in stop.wait.call_args_list],
            [6, 12, 24, 48, 60, 60, 3, 6],
        )

    def test_start_reuses_managed_worker(self):
        stop = StopSignal()
        notify = Mock()
        with patch("agent.runtime.polling.poll_jobs", return_value=0) as poll:
            Profile(**self.data).run(stop, notify)
            api, opts, platform, callback, wait = poll.call_args.args
            self.assertIs(opts.mode, ExecutionMode.MANAGED_APPS)
            self.assertIs(opts.stop_file, stop)
            self.assertIs(callback, notify)
            self.assertEqual(wait, stop.wait)
            self.assertEqual(api.token, self.data["token"])
            self.assertEqual(platform, bridge.PLATFORM)

    @patch("agent.bridge.PLATFORM", "macos")
    def test_mac_permissions_independent(self):
        quartz, ax = Mock(), Mock()
        quartz.CGPreflightScreenCaptureAccess.return_value = False
        quartz.CGPreflightPostEventAccess.return_value = True
        ax.AXIsProcessTrusted.return_value = False
        quartz.CGSessionCopyCurrentDictionary.return_value = {}
        with patch.dict(sys.modules, {"Quartz": quartz, "ApplicationServices": ax}):
            checks = self.invoke("checks")["checks"]
        self.assertEqual(list(checks.values()), [False, False, True, False])
        self.store.get_password.assert_not_called()
