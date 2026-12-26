"""Simulate packaging tools in a disposable directory. Never use a signing key."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "posix", "Packaging scripts use Bash")
class ShellGuards(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])

    def tool(self, name, body):
        path = self.root / name
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def test_build_selects_hardened_signing_and_refuses_overwrite(self):
        self.tool("xcrun", 'test "$1" = swiftc')
        self.tool("ditto", 'test -d "$1"')
        self.tool("plutil", 'test "$1" = -insert')
        self.tool("codesign", 'echo "$@" >> "$SIGN_CALLS"')
        calls = self.root / "calls"
        env = dict(self.env, SIGN_CALLS=str(calls), CODESIGN_IDENTITY="Fixture")
        command = ["bash", "apps/agent/native/macos/build.sh", self.root, self.root]

        def build():
            return subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)

        self.assertIn("Worker executable missing", build().stderr)
        self.tool("relaydesk-worker", "exit 1")
        result = build()
        self.assertEqual(result.returncode, 0, result.stderr)
        sign, verify = calls.read_text().splitlines()
        self.assertIn("--options runtime --timestamp --sign Fixture", sign)
        self.assertIn("--verify --strict", verify)
        self.assertIn("clean output directory", build().stderr)
        self.assertEqual(len(calls.read_text().splitlines()), 2)

    def test_image_math_import_invalidates_existing_audit_exception(self):
        self.tool("docker", 'test "$2" = --rm')
        self.tool("git", """
test "$1" = checkout-index
root=${3#--prefix=}
mkdir -p "$root/apps" "$root/packages"
echo 'from PIL import ImageMath' > "$root/apps/example.py"
""")
        result = subprocess.run(["bash", "scripts/checks/security.sh"], env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Remove the Pillow advisory exception", result.stderr)
