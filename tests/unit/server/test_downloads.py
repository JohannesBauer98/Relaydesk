import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from server.agents import downloads


class AgentPackages(unittest.TestCase):
    def test_removed_package_never_silently_switches_to_source(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(downloads, "PACKAGES", Path(folder)):
                archive = Path(folder) / "windows.zip"
                archive.write_bytes(b"fixture")
                (Path(folder) / "private.zip").touch()
                self.assertEqual(downloads.available(), ["windows"])
                response = downloads.download("windows", source=False)
                self.assertEqual(response.path, archive)
                archive.unlink()
                self.assertEqual(downloads.available(), [])
                with self.assertRaises(HTTPException) as error:
                    downloads.download("windows", source=False)
                self.assertEqual(error.exception.status_code, 404)
