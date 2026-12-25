"""Use temporary local telemetry only. No desktop, profile or live API."""

import base64
import io
import json
import os
import queue
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import relaydesk_diagnostics as diag
from relaydesk_diagnostics.export import bundle, local, pack, save

from agent import bridge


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

    def test_strict_schema_before_write_and_export(self):
        secret = "private@example.invalid"
        data = dict(
            self.row,
            path=secret,
            request_id=secret,
            token=secret,
            phase=secret,
            kind=secret,
            line=secret,
        )
        self.assertEqual(diag.clean(data), self.row)
        lines = [
            json.dumps(data),
            b"broken",
            b"[]",
            json.dumps(dict(data, code=secret)),
            json.dumps(dict(data, source="app")),
            json.dumps(dict(data, utc=diag.utc(self.now - 700), level="INFO")),
        ]
        name, files = bundle(lines, {"agent"}, self.now)
        contents = "".join(files.values())
        self.assertNotIn(secret, contents)
        self.assertNotIn('"run": 89172', contents)
        self.assertEqual(json.loads(files["timeline.jsonl"])["run"], "run-1")
        counts = json.loads(files["manifest.json"])["counts"]
        self.assertEqual(counts["invalid"], 4)
        self.assertEqual(counts["outside_window"], 1)
        data = pack(files)
        self.assertLess(len(data), 5 * 1024 * 1024)
        path = save(name, data, self.root)
        with self.assertRaises(FileExistsError):
            save(name, data, self.root)
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), set(files))

    def test_native_preview_and_cli_share_offline_snapshot(self):
        marker = self.root / ".relaydesk-helper-failure"
        marker.write_text("255")
        reply = {}

        def send(status, **fields):
            reply.update(fields)

        with (
            patch.object(bridge.Profile, "load", side_effect=AssertionError),
            patch.object(bridge.Profile, "run", side_effect=AssertionError),
        ):
            self.assertEqual(bridge.main(["diagnostics"], None, send), 0)
        with ZipFile(io.BytesIO(base64.b64decode(reply["archive"]))) as archive:
            timeline = archive.read("timeline.jsonl").decode()
            self.assertEqual(timeline, local("agent")[1]["timeline.jsonl"])
            self.assertEqual(json.loads(timeline)["code"], "HELPER_FAILED")

    def test_rotation_age_and_interruption(self):
        old = self.root / "old.jsonl"
        old.write_text("old")
        os.utime(old, (0, 0))
        diag.prune(self.root, self.now)
        self.assertFalse(old.exists())
        folder = diag.directory("agent")
        diag.write(folder, dict(self.row, code="START", session="a" * 32))
        self.assertEqual(
            json.loads(local("agent")[1]["manifest.json"])["sessions_without_stop"], 1
        )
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

    def test_keep_version_and_group_repeated_failures(self):
        line = json.dumps(dict(self.row, version="0.1.0", mode="full"))
        _, files = bundle([line, line], {"agent"}, self.now)
        self.assertEqual(json.loads(files["timeline.jsonl"])["count"], 2)
        env = json.loads(files["environment.json"])
        self.assertEqual(env["observed_versions"], ["0.1.0"])
        self.assertEqual(env["modes"], ["full"])

    def test_cli_export_without_gui_or_profile(self):
        import subprocess
        import sys

        for package in ("agent", "host"):
            target = self.root / package
            target.mkdir()
            result = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-S",
                    "-m",
                    package,
                    "diagnostics",
                    "export",
                    "--output",
                    str(target),
                ],
                env={
                    **os.environ,
                    "HOME": str(self.root),
                    "USERPROFILE": str(self.root),
                },
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            (archive,) = target.glob("*.zip")
            with ZipFile(archive) as report:
                self.assertEqual(
                    set(report.namelist()),
                    {
                        "summary.txt",
                        "manifest.json",
                        "timeline.jsonl",
                        "environment.json",
                    },
                )
