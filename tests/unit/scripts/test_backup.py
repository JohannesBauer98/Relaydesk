"""Verify publication and cleanup using fake Compose streams."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "posix", "Backup runs under Bash")
class Backup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.destination = root / "backup"
        self.destination.mkdir()
        docker = root / "docker"
        docker.write_text("""#!/bin/sh
set -eu
case "$4" in
    db)
        if [ "$5" = pg_dump ]; then
            printf fixture
            [ "$FAIL" != dump ]
        else
            [ "$5" = pg_restore ]
            [ "$(cat)" = fixture ]
            [ "$FAIL" != restore ]
        fi ;;
    app)
        [ "$FAIL" != export ] || exit 1
        [ "$FAIL" = empty ] || echo '{"id":7}' ;;
    *) exit 2 ;;
esac
""")
        docker.chmod(0o700)

    def backup(self, fail="", destination=None):
        env = dict(os.environ, FAIL=fail, BACKUP_DIR=str(destination or self.destination),
                   PATH=str(self.destination.parent) + os.pathsep + os.environ["PATH"])
        return subprocess.run(["bash", "scripts/backup.sh"], capture_output=True,
                              env=env, timeout=10, text=True)

    def test_partial_or_empty_outputs_never_replace_a_completed_backup(self):
        result = self.backup()
        self.assertEqual(result.returncode, 0, result.stderr)
        (saved,) = self.destination.iterdir()
        self.assertFalse(saved.name.startswith("."))
        self.assertEqual((saved / "VERSION").read_bytes(), Path("VERSION").read_bytes())
        for failure in ("dump", "restore", "export", "empty"):
            with self.subTest(failure=failure):
                self.assertNotEqual(self.backup(failure).returncode, 0)
                self.assertEqual(list(self.destination.iterdir()), [saved])
                self.assertEqual((saved / "database.dump").read_text(), "fixture")
                self.assertEqual((saved / "audit.jsonl").read_text().strip(), '{"id":7}')
                self.assertEqual(saved.stat().st_mode & 0o077, 0)

    def test_relative_or_missing_destination_is_rejected(self):
        for path in ("relative", self.destination / "missing"):
            self.assertEqual(self.backup(destination=path).returncode, 2)
