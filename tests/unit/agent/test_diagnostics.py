"""Use temporary local telemetry only. No desktop, profile or live API."""

import json
import os
import queue
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import relaydesk_diagnostics as diag


class Diagnostics(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        home = patch.object(Path, "home", return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        self.now = time.time()
        self.row = dict(
            schema=1,
            source="agent",
            code="NETWORK_TIMEOUT",
            level="WARN",
            utc=diag.utc(self.now),
            run=89172,
        )

    def test_log_schema_and_private_file(self):
        secret = "private@example.invalid"
        data = dict(
            self.row,
            token=secret,
            request_id=secret,
            kind=secret,
            phase=secret,
            run_event=secret,
            line=secret,
            path=secret,
        )
        self.assertEqual(diag.clean(data), self.row)
        with self.assertRaises(ValueError):
            diag.clean(dict(data, code=secret))
        folder = diag.directory("agent")
        diag.write(folder, diag.clean(data))
        (path,) = folder.glob("*.jsonl")
        self.assertEqual(json.loads(path.read_text()), self.row)
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_rotation_age_and_interruption(self):
        old = self.root / "old.jsonl"
        old.write_text("old")
        os.utime(old, (0, 0))
        diag.prune(self.root, self.now)
        self.assertFalse(old.exists())
        folder = diag.directory("agent")
        diag.write(folder, dict(self.row, code="START", session="a" * 32))
        with patch.object(diag, "LIMIT", 1):
            diag.prune(folder, self.now)
        self.assertFalse(list(folder.glob("*.jsonl")))

    def test_failed_sink_and_queue_overflow_do_not_block(self):
        pending = queue.Queue(1)
        with patch.multiple(
            diag, _source="agent", _pending=pending, _debug_until=0, _lost=0
        ):
            diag.event("REQUEST_OK", "DEBUG")
            self.assertTrue(pending.empty())
            diag.event("READY", token="never-write")
            diag.event("LOCKED")
            self.assertEqual(diag._lost, 1)
            self.assertNotIn("never-write", str(pending.get_nowait()))
        pending = queue.Queue()
        pending.put(self.row)
        pending.put(None)
        with (
            patch.multiple(diag, _pending=pending, _lost=0),
            patch.object(diag, "write", side_effect=OSError),
        ):
            diag._writer(self.root)
            self.assertEqual(diag._lost, 1)

    def test_interrupted_poll_advisory_and_clean_shutdown(self):
        folder = diag.directory("agent")
        with patch.object(diag, "_source", "agent"):
            diag.write(folder, dict(self.row, code="STARTED", phase="poll"))
            self.assertFalse(diag.interrupted())
            with patch.object(diag, "SESSION", "other"):
                self.assertTrue(diag.interrupted())
            diag.write(folder, dict(self.row, code="STOP"))
            self.assertFalse(list(folder.glob("*.active")))

    def test_real_background_writer_and_shutdown_without_network(self):
        import subprocess
        import sys

        for source in ("agent", "host"):
            result = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-S",
                    "-c",
                    "import sys; sys.path.insert(0,'packages'); "
                    "from relaydesk_diagnostics import start,event; start(sys.argv[1]); "
                    "event('NETWORK_TIMEOUT','WARN',token='test-secret',request_id='a'*32)",
                    source,
                ],
                env={
                    **os.environ,
                    "HOME": str(self.root),
                    "USERPROFILE": str(self.root),
                    "RELAYDESK_DIAGNOSTICS": "on",
                },
                capture_output=True,
                timeout=10,
                check=True,
            )
            self.assertEqual(result.stdout, b"")
            (path,) = diag.directory(source).glob("*.jsonl")
            self.assertNotIn("test-secret", path.read_text())
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(
                [r["code"] for r in rows], ["START", "NETWORK_TIMEOUT", "STOP"]
            )
            self.assertEqual(rows[1]["version"], Path("VERSION").read_text().strip())
            self.assertEqual(rows[1]["request_id"], "a" * 32)
