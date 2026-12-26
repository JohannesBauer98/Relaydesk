"""Broker startup, retries and command lifetime without a real provider."""

import io
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from host import __main__ as broker
from relaydesk_client.errors import ApiError, Unauthorized
from .test_providers import EC2


class BrokerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.token = Path(temp.name) / "token"
        self.token.write_text("fixture-secret")
        self.token.chmod(0o600)
        self.config = Path(temp.name) / "config.json"
        self.config.write_text(json.dumps({"targets": {"vm": EC2}}))
        args = [
            "host",
            "--url",
            "https://console.example",
            "--config",
            str(self.config),
            "--token-file",
            str(self.token),
        ]
        self.stderr = io.StringIO()
        for context in [
            patch("sys.argv", args),
            patch.object(broker, "start"),
            patch("sys.stderr", self.stderr),
        ]:
            context.start()
            self.addCleanup(context.stop)

    def test_startup_rejects_bad_token_and_config_before_poll(self):
        with patch.object(broker, "poll") as poll:
            if os.name == "posix":
                self.token.chmod(0o644)
                with self.assertRaises(SystemExit):
                    broker.main()
                self.token.chmod(0o600)
            self.token.write_text("")
            with self.assertRaises(SystemExit):
                broker.main()
            self.token.write_text("fixture-secret")
            with patch("sys.argv", [*sys.argv, "--url", "https://console.example:0"]):
                with self.assertRaises(SystemExit):
                    broker.main()
            for targets in [{}, {"bad key": EC2}]:
                self.config.write_text(json.dumps({"targets": targets}))
                with self.assertRaises(SystemExit):
                    broker.main()
            poll.assert_not_called()
            self.assertNotIn("fixture-secret", self.stderr.getvalue())

    def test_transient_error_retries_once_then_denial_exits(self):
        with (
            patch.object(
                broker,
                "poll",
                side_effect=[ApiError("offline"), Unauthorized("refused")],
            ) as poll,
            patch.object(broker.time, "sleep") as sleep,
            patch("builtins.print"),
            self.assertRaisesRegex(SystemExit, "refused"),
        ):
            broker.main()
        sleep.assert_called_once_with(5)
        self.assertEqual(poll.call_count, 2)

    def test_stale_command_has_one_negative_receipt(self):
        target = broker.Target("vm", EC2)
        receipts = []
        with (
            ThreadPoolExecutor(1) as executor,
            patch.object(target.machine, "perform") as perform,
            patch.object(target.machine, "status", return_value="off"),
            patch.object(broker, "time") as clock,
            patch("builtins.print"),
        ):
            clock.monotonic.side_effect = [0, 16]
            target.submit(executor, dict(id="old", action="start"))
            with self.assertRaises(TimeoutError):
                target.pending.result(timeout=2)
            target.refresh(executor, receipts)
            target.pending.result(timeout=2)
            target.refresh(executor, receipts)
            target.pending.result(timeout=2)
            perform.assert_not_called()
            self.assertEqual(receipts, [dict(id="old", ok=False)])

    def test_busy_target_prevents_dispatch_of_whole_batch(self):
        targets = {key: Mock(command=None) for key in ("first", "busy")}
        targets["busy"].command = "pending"
        api = Mock()
        api.poll_host.return_value = [
            dict(target=key, id=key, action="start") for key in targets
        ]
        receipts = [dict(id="previous", ok=True)]
        with self.assertRaises(ApiError):
            broker.poll(api, targets, Mock(), receipts)
        for target in targets.values():
            target.submit.assert_not_called()
        self.assertEqual(receipts, [dict(id="previous", ok=True)])

    def test_successful_command_waits_for_inventory_confirmation(self):
        target = broker.Target("vm", EC2)
        with (
            patch.object(target.machine, "perform") as perform,
            patch.object(broker, "event") as record,
        ):
            self.assertEqual(target.perform("start"), "transitioning")
            perform.assert_called_once_with("start")
            record.assert_called_once_with("PROVIDER_OK", phase="power", provider="aws")

    def test_keyboard_interrupt_at_startup_exits_quietly(self):
        import runpy
        import sys

        with (
            patch.dict(sys.modules),
            patch("relaydesk_diagnostics.start", side_effect=KeyboardInterrupt),
        ):
            sys.modules.pop("host.__main__", None)
            result = runpy.run_module("host.__main__", run_name="__main__")
        self.assertEqual(result["__name__"], "__main__")
