"""Offline checks for setup, operator alerts and webhook delivery."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import trigger


class OperatorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def init(self):
        return subprocess.run(
            [sys.executable, "scripts/init.py"],
            env={**os.environ, "RELAYDESK_CONFIG": str(self.root)},
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_setup_idempotent_and_partial_pair_preserved(self):
        first = self.init()
        self.assertEqual(first.returncode, 0)
        files = {path: path.read_text() for path in self.root.iterdir()}
        self.assertEqual(
            {p.name for p in files}, {"app.env", "database.env", "runtime.env"}
        )
        for path, data in files.items():
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            for line in data.splitlines():
                if "PASSWORD=" in line or "KEY=" in line or "MASTER=" in line:
                    self.assertNotIn(line.split("=", 1)[1], first.stdout + first.stderr)
        self.assertEqual(self.init().returncode, 0)
        self.assertTrue(all(path.read_text() == value for path, value in files.items()))
        app = self.root / "app.env"
        app.unlink()
        self.assertNotEqual(self.init().returncode, 0)
        self.assertFalse(app.exists())
        db = self.root / "database.env"
        self.assertTrue(db.read_text() == files[db])

    def test_upgrade_adds_storage_key_once(self):
        runtime = self.root / "runtime.env"
        runtime.write_text("APP_DB_PASSWORD=fixture")
        for _ in range(2):
            self.assertEqual(self.init().returncode, 0)
        self.assertTrue(runtime.read_text().startswith("APP_DB_PASSWORD=fixture\n"))
        self.assertEqual(runtime.read_text().count("OPENAI_STORAGE_KEY="), 1)

    @unittest.skipUnless(os.name == "posix", "Shell monitor runs under Bash")
    def test_monitor_requires_complete_fresh_loop_metrics(self):
        docker = self.root / "docker"
        docker.write_text('#!/bin/sh\nprintf "%s" "$FIXTURE"\nexit "$CODE"\n')
        docker.chmod(0o700)

        def monitor(values, code=0):
            report = "".join(
                f"relaydesk_{key} {value}\n" for key, value in values.items()
            )
            return subprocess.run(
                ["bash", "scripts/checks/monitor.sh"],
                env={
                    "PATH": str(self.root) + ":/usr/bin:/bin",
                    "MAX_QUEUE_SECONDS": "30",
                    "FIXTURE": report,
                    "CODE": str(code),
                },
                capture_output=True,
                text=True,
                timeout=10,
            )

        loops = ["cleanup", "expire", "dispatch_schedules", "poll_mail"]
        healthy = {name + "_age_seconds": 120 for name in loops}
        healthy["oldest_seconds"] = 30
        result = monitor(healthy)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("relaydesk_cleanup_age_seconds 120", result.stdout)
        self.assertNotEqual(monitor(healthy, code=1).returncode, 0)
        for values in [
            {},
            {k: v for k, v in healthy.items() if k != "expire_age_seconds"},
            dict(healthy, cleanup_age_seconds=-1),
            dict(healthy, poll_mail_age_seconds=121),
            dict(healthy, expire_age_seconds="unknown"),
            dict(healthy, oldest_seconds=31),
            dict(healthy, budget_warning=1),
            dict(healthy, emergency_failed_15m=1),
        ]:
            with self.subTest(values=values):
                self.assertNotEqual(monitor(values).returncode, 0)

    @patch.dict(os.environ, RELAYDESK_WEBHOOK_SECRET="fixture-secret")
    @patch.object(trigger.request, "build_opener")
    def test_trigger_delivery_and_sanitized_refusal(self, build):
        url = "https://console.example/hook"
        send = build.return_value.open
        send.return_value.__enter__.return_value = io.BytesIO(
            b'{"id":7,"status":"queued"}'
        )
        with (
            patch("sys.argv", ["trigger", url, "sample", "--key", "stable"]),
            patch("builtins.print") as log,
        ):
            trigger.main()
            req = send.call_args.args[0]
            self.assertEqual(req.get_header("Idempotency-key"), "stable")
            self.assertEqual(req.data, b'{"input": "sample"}')
            self.assertIsNone(trigger.NoRedirect().redirect_request(req))
            send.side_effect = HTTPError(url, 403, "private", {}, None)
            with self.assertRaises(SystemExit) as caught:
                trigger.main()
            self.assertIn("403", str(caught.exception))
            self.assertNotIn("private", str(caught.exception))
            self.assertNotIn("fixture-secret", str(log.call_args_list))
