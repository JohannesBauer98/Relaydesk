"""Exercise local release gates with fake credentials, builds and Apple tools."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile


@unittest.skipUnless(shutil.which("bash"), "requires bash")
class MacReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        native = Path("apps/agent/native/macos")
        (self.root / native).mkdir(parents=True)
        self.script = shutil.copy(native / "release.sh", self.root / native)
        (self.root / "VERSION").write_text("1.2.3")
        (self.root / native / "build.sh").write_text(
            'mkdir -p "$2/Relaydesk Agent.app"\n'
            'echo "$CODESIGN_IDENTITY" > "$2/Relaydesk Agent.app/identity"\n'
        )
        self.output = self.root / "dist/releases/1.2.3/arm64/macos.zip"
        for name, body in {
            "uname": 'if [ "$1" = -s ]; then echo Darwin; else echo arm64; fi',
            "security": """echo '1) ABC "Developer ID Application: Example (TEAM)"'""",
            "python": "exit 0",
            "codesign": "exit 0",
            "xcrun": """
                echo "$*" >> calls
                if [ "$2" = submit ]; then
                    if [ "$RESULT" = interrupted ]; then exit 130; fi
                    echo '{}'
                fi
                """,
            "plutil": 'echo "$RESULT"',
            "ditto": """
                if [ "$1" = -x ]; then
                    "$PYTHON" -m zipfile -e "$3" "$4"
                elif [ "$3" = --keepParent ]; then
                    "$PYTHON" -m zipfile -c "$5" "$4"
                else
                    cd "$4" && "$PYTHON" -m zipfile -c "$5" ./*
                fi
                """,
            "spctl": 'test "$GATEKEEPER" = allow',
            "shasum": "exit 0",
        }.items():
            tool = self.root / name
            tool.write_text("#!/bin/sh\n" + body + "\n")
            tool.chmod(0o755)

    def release(self, result, gatekeeper="allow"):
        return subprocess.run(
            ["bash", self.script, "--release"],
            env=dict(
                PATH=f"{self.root}:/usr/bin:/bin",
                RELAYDESK_PYTHON="python",
                PYTHON=sys.executable,
                RESULT=result,
                GATEKEEPER=gatekeeper,
            ),
            capture_output=True,
            text=True,
        )

    def test_release_requires_acceptance_and_gatekeeper(self):
        for result, gate in [("Invalid", "allow"), ("interrupted", "allow"), ("Accepted", "deny")]:
            with self.subTest(result=result, gate=gate):
                self.assertNotEqual(self.release(result, gate).returncode, 0)
                self.assertFalse(self.output.exists())
                self.assertFalse(list((self.root / "dist").glob("macos.*")))
        calls = (self.root / "calls").read_text()
        self.assertEqual(calls.count("stapler staple "), 1)
        self.assertEqual(calls.count("stapler validate "), 1)

    def test_release_uses_developer_id_and_preserves_existing_output(self):
        run = self.release("Accepted")
        self.assertEqual(run.returncode, 0, run.stderr)
        with ZipFile(self.output) as archive:
            self.assertEqual(archive.read("Relaydesk Agent.app/identity"), b"ABC\n")
        self.assertNotEqual(self.release("Accepted").returncode, 0)
        self.assertEqual((self.root / "calls").read_text().count("notarytool submit "), 1)
