"""Offline release tests. Never call a signing service or a real keychain."""

import importlib.util
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.release import native

VERSION = "1.2.3"
FINGERPRINT = "A" * 40


class NativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(
            os.environ,
            RELAYDESK_MACOS_KEYCHAIN="0",
            WINDOWS_CERT_SHA1=FINGERPRINT,
            WINDOWS_TIMESTAMP_URL="https://timestamp.invalid",
            LINUX_GPG_FINGERPRINT=FINGERPRINT,
        )
        env.start()
        self.addCleanup(env.stop)

    def test_build_and_verify_windows(self):
        def simulate(args, **kwargs):
            if args[0] == sys.executable:
                worker = Path(kwargs["env"]["RELAYDESK_BUILD_DIR"]) / "relaydesk-worker"
                (worker / "_internal").mkdir(parents=True)
                (worker / "_internal/VERSION").write_text(VERSION)
                (worker / "relaydesk-worker.exe").write_bytes(b"fixture")
                (worker / "relaydesk-worker").write_bytes(b"fixture")
                (worker / "relaydesk-worker").chmod(0o755)
            elif args[0] == "dotnet":
                for name in native.WINDOWS[:2]:
                    (args[-1] / name).write_bytes(b"fixture")

        with patch("subprocess.run", side_effect=simulate) as calls:
            archive = native.build("windows", VERSION, self.root)
            native.validate(archive, "windows", VERSION)
            commands = [c.args[0] for c in calls.call_args_list][2:]
            self.assertEqual([cmd[1] for cmd in commands], ["sign", "verify"] * 3)
            for name, cmd in zip(native.WINDOWS, commands[::2]):
                self.assertEqual(cmd[-1], self.root / "Relaydesk" / name)
                self.assertIn(FINGERPRINT, cmd)
                self.assertEqual(cmd.count("SHA256"), 2)
            with self.assertRaisesRegex(SystemExit, "Invalid"):
                native.validate(archive, "windows", "1.2.4")
            self.assertEqual(
                native.build("macos", VERSION, self.root).name, "macos.zip"
            )
            with patch("platform.system", return_value="Linux"):
                native.candidate(VERSION, self.root)
                with self.assertRaisesRegex(SystemExit, "Already built"):
                    native.candidate(VERSION, self.root)
                with self.assertRaisesRegex(SystemExit, "Worker version"):
                    native.candidate("2.0.0", self.root / "other")
        with (
            patch("platform.system", return_value="unknown"),
            self.assertRaises(SystemExit),
        ):
            native.candidate(VERSION, self.root)

    def test_signing_stops_at_first_denial(self):
        with (
            patch(
                "subprocess.run",
                side_effect=[None, subprocess.CalledProcessError(1, "sign")],
            ) as call,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            native.windows(self.root)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.args[0][:2], ("signtool", "sign"))
        with (
            patch.dict(os.environ, WINDOWS_CERT_SHA1=""),
            self.assertRaises(SystemExit),
        ):
            native.windows(self.root)
        with (
            patch("subprocess.check_output", return_value="[GNUPG:] VALIDSIG OTHER 0"),
            self.assertRaisesRegex(SystemExit, "Unexpected Linux"),
        ):
            native.linux_signature(self.root, False)

    def test_keychain_signing(self):
        from unittest.mock import Mock

        backend = Mock()
        with (
            patch.dict(os.environ, RELAYDESK_MACOS_KEYCHAIN="1"),
            patch.dict(sys.modules, {"keyring.backends.macOS": backend}),
            patch("subprocess.run") as sign,
            patch(
                "subprocess.check_output",
                return_value=f"[GNUPG:] VALIDSIG {FINGERPRINT} 0",
            ),
        ):
            lookup = backend.Keyring.return_value.get_password
            lookup.return_value = None
            with self.assertRaisesRegex(SystemExit, "Keychain"):
                native.linux_signature(self.root, True)
            sign.assert_not_called()
            lookup.return_value = "fixture-secret"
            native.linux_signature(self.root, True)
            lookup.assert_called_with("Relaydesk Release Signing", "linux-openpgp")
            self.assertNotIn("fixture-secret", str(sign.call_args.args))
            self.assertEqual(sign.call_args.kwargs["input"], b"fixture-secret\n")
            lookup.reset_mock()
            native.linux_signature(self.root, False)
            lookup.assert_not_called()

    def test_entry_points(self):
        with (
            patch.object(sys, "argv", ["native", "build"]),
            patch("subprocess.check_output", return_value=b"dirty"),
            self.assertRaises(SystemExit),
        ):
            runpy.run_path("scripts/release/native.py", run_name="__main__")
        with (
            patch("subprocess.check_output", return_value=b"dirty"),
            patch.object(sys, "argv", ["native", "sign"]),
            self.assertRaises(SystemExit),
        ):
            native.main()
        with (
            patch.object(sys, "argv", ["native", "build"]),
            patch(
                "subprocess.check_output", side_effect=[b"", "commit", b"tag", "other"]
            ),
            self.assertRaisesRegex(SystemExit, "tagged"),
        ):
            native.main()
        for action in ("build", "sign", "verify"):
            with (
                patch.object(sys, "argv", ["native", action]),
                patch("subprocess.check_output", side_effect=[b"", "commit", b""]),
                patch.object(native, "candidate") as build,
                patch.object(native, "release") as release,
            ):
                native.main()
                self.assertEqual(build.called, action == "build")
                self.assertEqual(release.called, action != "build")

    @unittest.skipUnless(
        importlib.util.find_spec("cryptography"), "requires release dependencies"
    )
    def test_package_roundtrip_and_interruption(self):
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            PrivateFormat,
            PublicFormat,
            BestAvailableEncryption,
        )

        key = Ed25519PrivateKey.generate()
        pem = self.root / "fixture.pem"
        pem.write_bytes(
            key.private_bytes(
                Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(b"fixture")
            )
        )
        os.environ["RELAYDESK_SIGNING_KEY"] = str(pem)
        os.environ["RELAYDESK_SIGNING_PUBLIC"] = (
            key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        )
        for target, names in native.REQUIRED.items():
            path = self.root / f"{target}.zip"
            binary = self.root / "fixture"
            binary.write_bytes(b"fixture")
            binary.chmod(0o755)
            with ZipFile(path, "w") as archive:
                archive.writestr(
                    "relaydesk.json", json.dumps(dict(target=target, version=VERSION))
                )
                for name in names:
                    archive.write(binary, name)
            os.environ[target.upper() + "_SHA256"] = native.digest(path)

        def fake(*args, **kwargs):
            if "--build" in args:
                args[-1].mkdir()
            elif args[0] == "gpg":
                args[-2].write_text("fixture")

        output = self.root / "signed"
        with (
            patch.object(native, "run", side_effect=fake),
            patch(
                "subprocess.check_output",
                return_value=f"[GNUPG:] VALIDSIG {FINGERPRINT} 0",
            ),
            patch("getpass.getpass", return_value="fixture"),
        ):
            with (
                patch("getpass.getpass", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                native.release(VERSION, self.root, output, True)
            self.assertFalse(output.exists())
            with (
                patch.dict(os.environ, RELAYDESK_SIGNING_KEY="inside.key"),
                self.assertRaises(SystemExit),
            ):
                native.release(VERSION, self.root, output, True)
            native.release(VERSION, self.root, output, True)
            native.release(VERSION, self.root, output, False)
            with self.assertRaisesRegex(SystemExit, "already exists"):
                native.release(VERSION, self.root, output, True)
            for target in native.REQUIRED:
                key.public_key().verify(
                    (output / f"{target}.zip.sig").read_bytes(),
                    f"Relaydesk:{VERSION}:{target}:{native.digest(output / (target + '.zip'))}".encode(),
                )
            (output / "linux.zip.sig").write_bytes(b"x" * 64)
            with self.assertRaises(InvalidSignature):
                native.packages(output, VERSION, False)
            (output / "linux.zip").write_bytes(b"tamper")
            with self.assertRaisesRegex(SystemExit, "SHA-256"):
                native.packages(output, VERSION, False)
