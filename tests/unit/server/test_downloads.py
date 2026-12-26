import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import HTTPException

from server.agents import downloads
from server.agents.release import VERSION, compatible


class AgentPackages(unittest.TestCase):
    def test_macos_release_mount_tracks_server_and_checks_downloads(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(downloads, "PACKAGES", Path(temp)),
        ):
            root = Path(temp)
            flat = root / "macos.zip"
            with ZipFile(flat, "w") as archive:
                archive.writestr("Relaydesk Agent.app/Contents/MacOS/Relaydesk", b"fixture")
                archive.writestr("relaydesk.json", json.dumps(dict(target="macos", version=VERSION)))
            self.assertEqual(downloads.download("macos", False).path, flat)
            release = root / "macos-releases" / VERSION / "arm64" / "macos.zip"
            release.parent.mkdir(parents=True)
            self.assertEqual(downloads.available(), [])
            release.write_bytes(flat.read_bytes())
            self.assertEqual(downloads.available(), ["macos"])
            self.assertEqual(downloads.download("macos", False).path, release)
            self.assertEqual(downloads.download("macos", True).path.name, "macos-source.zip")
            with patch.object(downloads, "VERSION", "999.0.0"):
                self.assertEqual(downloads.available(), [])
                with self.assertRaises(HTTPException):
                    downloads.download("macos", False)
            with patch.object(downloads.controls, "signing_key", "a" * 64):
                self.assertEqual(downloads.available(), [])
                with self.assertRaises(HTTPException):
                    downloads.download("macos", False)
            release.write_bytes(b"invalid")
            self.assertEqual(downloads.available(), [])
            with self.assertRaises(HTTPException):
                downloads.download("macos", False)

    def test_patch_compatibility(self):
        line = VERSION.rsplit(".", 1)[0]
        self.assertTrue(compatible(line + ".999"))
        self.assertFalse(compatible("999.0.0"))
        self.assertIsNone(compatible(None))

    def test_recheck_on_download_and_fallback(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(downloads, "PACKAGES", Path(temp)),
        ):
            path = Path(temp) / "windows.zip"
            path.write_bytes(b"invalid")
            self.assertEqual(downloads.available(), [])
            valid = dict(version=VERSION, target="windows")
            for metadata in [
                valid,
                None,
                "invalid",
                "x" * 4100,
                dict(valid, source=True),
                dict(valid, version="999.0.0"),
                dict(valid, target="linux"),
            ]:
                with ZipFile(path, "w") as archive:
                    archive.writestr("Relaydesk.exe", b"fixture")
                    if metadata is not None:
                        archive.writestr("relaydesk.json", json.dumps(metadata))
                if metadata == valid:
                    self.assertEqual(downloads.available(), ["windows"])
                    self.assertEqual(downloads.download("windows", False).path, path)
                else:
                    self.assertEqual(downloads.available(), [])
                    with self.assertRaises(HTTPException) as error:
                        downloads.download("windows", False)
                    self.assertEqual(error.exception.status_code, 404)
                    self.assertEqual(
                        downloads.download("windows", True).path.name,
                        "windows-source.zip",
                    )

    def test_removed_package_never_silently_switches_to_source(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(downloads, "PACKAGES", Path(folder)):
                archive = Path(folder) / "windows.zip"
                with ZipFile(archive, "w") as package:
                    package.writestr(
                        "relaydesk.json",
                        json.dumps(dict(target="windows", version=VERSION)),
                    )
                    package.writestr("Relaydesk.exe", b"fixture")
                (Path(folder) / "private.zip").touch()
                self.assertEqual(downloads.available(), ["windows"])
                response = downloads.download("windows", source=False)
                self.assertEqual(response.path, archive)
                archive.unlink()
                self.assertEqual(downloads.available(), [])
                with self.assertRaises(HTTPException) as error:
                    downloads.download("windows", source=False)
                self.assertEqual(error.exception.status_code, 404)

    def test_signed_build(self):
        import hashlib
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes_raw().hex()
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(downloads, "PACKAGES", Path(temp)),
            patch.object(downloads.controls, "signing_key", public),
        ):
            path = Path(temp) / "linux.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("worker", b"fixture")
                archive.writestr("relaydesk.json", json.dumps(dict(version=VERSION, target="linux")))
            self.assertEqual(downloads.available(), [])
            data = path.read_bytes()
            message = f"Relaydesk:{VERSION}:linux:{hashlib.sha256(data).hexdigest()}".encode()
            path.with_suffix(".zip.sig").write_bytes(key.sign(message))
            self.assertEqual(downloads.available(), ["linux"])
            response = downloads.download("linux", False)

            async def collect():
                return b"".join([part async for part in response.body_iterator])

            with downloads.verified_copy(path, "linux") as snapshot:
                path.write_bytes(data + b"extra")
                self.assertEqual(snapshot.read(), data)
            self.assertEqual(asyncio.run(collect()), data)
            with self.assertRaises(HTTPException):
                downloads.download("linux", False)

    def test_metadata_only_package_is_closed_even_if_signature_passes(self):
        import io

        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(downloads, "PACKAGES", Path(temp)),
            patch.object(downloads.controls, "signing_key", "a" * 64),
        ):
            path = Path(temp) / "linux.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr(
                    "relaydesk.json", json.dumps(dict(target="linux", version=VERSION))
                )
            stream = io.BytesIO(path.read_bytes())
            with (
                patch.object(downloads, "verified_copy", return_value=stream),
                self.assertRaises(HTTPException) as error,
            ):
                downloads.download("linux", False)
            self.assertEqual(error.exception.status_code, 404)
            self.assertTrue(stream.closed)
