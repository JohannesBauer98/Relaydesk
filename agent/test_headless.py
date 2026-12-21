"""Public entry points must work without site packages or a live desktop."""

import subprocess
import sys
import unittest


class HeadlessTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-S", "-m", "agent", *args],
            capture_output=True, text=True, timeout=10,
        )

    def test_help_without_gui_packages(self):
        result = self.run_cli("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in ("--desktop", "--managed-apps", "--token-file", "--once"):
            self.assertIn(flag, result.stdout)

    def test_unknown_option_keeps_usage_exit_code(self):
        result = self.run_cli("--invalid-option")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("usage:", result.stderr)
