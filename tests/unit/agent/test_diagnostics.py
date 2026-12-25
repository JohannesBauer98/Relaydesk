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

    def test_expired_markers_and_daily_file_rollover(self):
        marker = self.root / "stale.active"
        marker.touch()
        os.utime(marker, (0, 0))
        diag.write(self.root, self.row)
        (current,) = self.root.glob("*.jsonl")
        with current.open("ab") as stream:
            stream.truncate(1024 * 1024)
        diag.write(self.root, self.row)
        self.assertFalse(marker.exists())
        self.assertEqual(len(list(self.root.glob("*.jsonl"))), 2)
        self.assertEqual(json.loads(current.read_text()), self.row)

    @unittest.skipUnless(os.name == "posix", "POSIX symlink fixture")
    def test_linked_folder_and_log_file_are_refused(self):
        link = self.root / "linked"
        link.symlink_to(self.root)
        with self.assertRaises(OSError):
            diag.write(link, self.row)
        original = self.root / "original"
        original.write_text("unchanged")
        path = self.root / (self.row["utc"][:10] + "-" + diag.SESSION + ".jsonl")
        path.symlink_to(original)
        with self.assertRaises(OSError):
            diag.write(self.root, self.row)
        self.assertEqual(original.read_text(), "unchanged")

    def test_debug_expires_and_queue_reports_drops_before_next_event(self):
        pending = queue.Queue()
        with (
            patch.multiple(diag, _source=None, _pending=pending, _lost=0, _debug_until=0, _version=None),
            patch.dict(os.environ, RELAYDESK_DIAGNOSTICS="debug"),
            patch.object(diag.threading, "Thread") as thread,
            patch.object(diag.atexit, "register"),
            patch.object(diag.time, "monotonic", return_value=100) as now,
        ):
            diag.start("agent")
            diag.start("host")
            thread.return_value.start.assert_called_once()
            self.assertEqual(pending.get_nowait()["code"], "START")
            now.return_value = 999
            diag.event("REQUEST_OK", "DEBUG")
            self.assertEqual(pending.get_nowait()["level"], "DEBUG")
            now.return_value = 1000
            diag.event("REQUEST_OK", "DEBUG")
            self.assertTrue(pending.empty())
            diag._lost = 3
            try:
                raise LookupError("private")
            except LookupError as exc:
                diag.event("INTERNAL_ERROR", "ERROR", exc=exc)
            warning = pending.get_nowait()
            self.assertEqual((warning["code"], warning["count"]), ("DROPPED", 3))
            failure = pending.get_nowait()
            self.assertEqual(failure["kind"], "Other")
            self.assertNotIn("private", str(failure))
            self.assertEqual(diag._lost, 0)

    def test_disabled_or_failed_writer_does_not_activate_logging(self):
        with (
            patch.object(diag, "_source", None),
            patch.dict(os.environ, RELAYDESK_DIAGNOSTICS="off"),
            patch.object(diag.threading, "Thread", side_effect=RuntimeError) as thread,
        ):
            diag.start("host")
            thread.assert_not_called()
            os.environ["RELAYDESK_DIAGNOSTICS"] = "on"
            diag.start("host")
            thread.assert_called_once()
            self.assertIsNone(diag._source)

    def test_schema_version_fallbacks_and_aged_markers(self):
        from importlib.metadata import PackageNotFoundError

        for item in [None, dict(schema=True), dict(schema=1)]:
            with self.assertRaises(ValueError):
                diag.clean(item)
        active = self.root / "fresh.active"
        active.touch()
        diag.prune(self.root, time.time())
        self.assertTrue(active.exists())
        with (
            patch.object(diag, "_source", "agent"),
            patch.object(diag, "directory", side_effect=OSError),
        ):
            self.assertFalse(diag.interrupted())
        with (
            patch.object(Path, "is_file", return_value=True),
            patch.object(Path, "read_text", return_value="invalid"),
            patch(
                "importlib.metadata.version",
                side_effect=["1.2.3", PackageNotFoundError()],
            ),
        ):
            self.assertEqual(diag.version(), "1.2.3")
            self.assertEqual(diag.version(), "unknown")

    def test_local_log_survives_broken_stdout_and_shutdown_queue_pressure(self):
        with patch("builtins.print", side_effect=BrokenPipeError):
            diag.write(self.root, dict(self.row, source="app"))
        self.assertEqual(len(list(self.root.glob("*.jsonl"))), 1)
        with patch.object(diag, "_pending") as pending, patch.object(diag, "event"):
            pending.put.side_effect = queue.Full
            diag.stop(None)

    def test_exception_location_without_message(self):
        from relaydesk_client.transport import origin

        pending = queue.Queue()
        with patch.multiple(diag, _source="agent", _pending=pending, _lost=0):
            diag.event("INTERNAL_ERROR", exc=ValueError("private"))
            self.assertNotIn("line", pending.get_nowait())
            try:
                origin("private")
            except ValueError as exc:
                diag.event("INTERNAL_ERROR", exc=exc)
            row = pending.get_nowait()
            self.assertEqual(row["module"], "transport")
            self.assertGreater(row["line"], 0)
            self.assertNotIn("private", str(row))
