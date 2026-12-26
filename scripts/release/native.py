"""Local, native builds and offline assembly of a signed Relaydesk release."""

import argparse
import getpass
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

NATIVE = Path("apps/agent/native")
WINDOWS = ("Relaydesk.exe", "Relaydesk.dll", "worker/relaydesk-worker.exe")
REQUIRED = {
    "windows": WINDOWS,
    "linux": ("relaydesk-agent", "login.py", "worker/relaydesk-worker"),
    "macos": (
        "Relaydesk Agent.app/Contents/MacOS/Relaydesk",
        "Relaydesk Agent.app/Contents/Resources/worker/relaydesk-worker",
    ),
}


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def setting(name, pattern):
    value = os.environ.get(name, "")
    if not re.fullmatch(pattern, value):
        raise SystemExit(f"Missing or invalid {name}")
    return value


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def windows(stage):
    thumbprint = setting("WINDOWS_CERT_SHA1", "[a-fA-F0-9]{40}")
    timestamp = setting("WINDOWS_TIMESTAMP_URL", r"https?://[^\s]+")
    run(
        "dotnet",
        "publish",
        NATIVE / "windows/Relaydesk.csproj",
        "-c",
        "Release",
        "-r",
        "win-x64",
        "--self-contained",
        "true",
        "-o",
        stage,
    )
    for name in WINDOWS:
        run(
            "signtool",
            "sign",
            "/sha1",
            thumbprint,
            "/fd",
            "SHA256",
            "/tr",
            timestamp,
            "/td",
            "SHA256",
            stage / name,
        )
        run("signtool", "verify", "/pa", "/all", "/tw", stage / name)


def build(target, version, work):
    archive = work / f"{target}.zip"
    if target == "macos":
        run(
            "bash",
            NATIVE / "macos/release.sh",
            "--release",
            env={**os.environ, "RELAYDESK_PYTHON": sys.executable},
        )
        return Path("dist/releases") / version / platform.machine() / archive.name

    stage = work / "Relaydesk"
    stage.mkdir()
    run(
        sys.executable,
        "scripts/build/build_worker.py",
        env={**os.environ, "RELAYDESK_BUILD_DIR": str(work.resolve())},
    )
    (work / "relaydesk-worker").rename(stage / "worker")
    if (stage / "worker/_internal/VERSION").read_text().strip() != version:
        raise SystemExit("Worker version mismatch")
    if target == "windows":
        windows(stage)
    else:
        for name in ("relaydesk-agent", "login.py"):
            shutil.copy(NATIVE / "linux" / name, stage)
        branding = stage / "branding"
        branding.mkdir()
        shutil.copy(NATIVE / "branding/waypoints.png", branding)
        shutil.copy("apps/console/vendor/LUCIDE-LICENSE.txt", branding)
    with ZipFile(archive, "x", ZIP_DEFLATED) as output:
        output.writestr(
            "relaydesk.json", json.dumps(dict(version=version, target=target))
        )
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(stage))
    return archive


def validate(path, target, version):
    with ZipFile(path) as archive:
        names = archive.namelist()
        if (
            len(names) != len(set(names))
            or json.loads(archive.read("relaydesk.json"))
            != dict(version=version, target=target)
            or not all(archive.getinfo(name).file_size for name in REQUIRED[target])
            or (
                target == "linux"
                and any(
                    not (archive.getinfo(name).external_attr >> 16) & 0o100
                    for name in ("relaydesk-agent", "worker/relaydesk-worker")
                )
            )
            or archive.testzip() is not None
        ):
            raise SystemExit(f"Invalid {target} package")


def candidate(version, folder):
    target = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}.get(
        platform.system()
    )
    if not target or (
        target == "windows" and platform.machine().lower() not in ("amd64", "x86_64")
    ):
        raise SystemExit("Unsupported native build platform")
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{target}.zip"
    if dest.exists():
        raise SystemExit(f"Already built: {dest}")
    with TemporaryDirectory(dir=folder) as temp:
        path = build(target, version, Path(temp))
        validate(path, target, version)
        os.link(path, dest)
    print(f"{dest} ({platform.machine()})\n{target.upper()}_SHA256={digest(dest)}")


def keychain_password(account):
    from keyring.backends.macOS import Keyring

    value = Keyring().get_password("Relaydesk Release Signing", account)
    if not value or "\n" in value or "\r" in value:
        raise SystemExit(f"Missing or invalid Keychain entry for {account}")
    return value.encode()


def linux_signature(folder, sign):
    fingerprint = setting("LINUX_GPG_FINGERPRINT", "[a-fA-F0-9]{40}").upper()
    archive = folder / "linux.zip"
    signature = folder / "linux.zip.asc"
    if sign:
        options = []
        password = None
        if os.environ.get("RELAYDESK_MACOS_KEYCHAIN") == "1":
            options = ["--batch", "--pinentry-mode", "loopback", "--passphrase-fd", "0"]
            password = keychain_password("linux-openpgp") + b"\n"
        run(
            "gpg",
            *options,
            "--armor",
            "--detach-sign",
            "--local-user",
            fingerprint + "!",
            "--output",
            signature,
            archive,
            input=password,
        )
    status = subprocess.check_output(
        ["gpg", "--batch", "--status-fd=1", "--verify", signature, archive], text=True
    )
    if not any(
        line.startswith(f"[GNUPG:] VALIDSIG {fingerprint} ")
        for line in status.splitlines()
    ):
        raise SystemExit("Unexpected Linux signer")


def packages(folder, version, sign):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    public = Ed25519PublicKey.from_public_bytes(
        bytes.fromhex(setting("RELAYDESK_SIGNING_PUBLIC", "[a-fA-F0-9]{64}"))
    )
    messages = {}
    for target in REQUIRED:
        path = folder / f"{target}.zip"
        sha = digest(path)
        if sha != setting(f"{target.upper()}_SHA256", "[a-f0-9]{64}"):
            raise SystemExit(f"Unexpected {target} SHA-256")
        validate(path, target, version)
        messages[path.with_suffix(".zip.sig")] = (
            f"Relaydesk:{version}:{target}:{sha}".encode()
        )
    linux_signature(folder, sign)
    if sign:
        key = Path(os.environ["RELAYDESK_SIGNING_KEY"]).resolve()
        if key.is_relative_to(Path.cwd()):
            raise SystemExit("Keep the signing key outside the checkout")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            private = load_pem_private_key(
                key.read_bytes(),
                password=(
                    keychain_password("packages-ed25519")
                    if os.environ.get("RELAYDESK_MACOS_KEYCHAIN") == "1"
                    else getpass.getpass("Ed25519 key password: ").encode()
                ),
            )
    for path, message in messages.items():
        if sign:
            with path.open("xb") as stream:
                stream.write(private.sign(message))
        public.verify(path.read_bytes(), message)


def release(version, candidates, output, sign):
    sync = [sys.executable, "scripts/release/sync.py"]
    if not sign:
        run(*sync, "--verify", output)
        packages(output, version, False)
        return
    if output.exists():
        raise SystemExit(f"Release already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "assets"
        run(*sync, "--build", stage)
        for target in REQUIRED:
            shutil.copyfile(candidates / f"{target}.zip", stage / f"{target}.zip")
        packages(stage, version, True)
        run(*sync, "--verify", stage)
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "sign", "verify"])
    action = parser.parse_args().action
    version = Path("VERSION").read_text().strip()
    if not re.fullmatch(
        r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version
    ) or subprocess.check_output(["git", "status", "--porcelain"]):
        raise SystemExit("Use a clean release commit and a numeric VERSION")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    tag = f"refs/tags/v{version}"
    if subprocess.check_output(["git", "tag", "--list", f"v{version}"]) and (
        subprocess.check_output(
            ["git", "rev-parse", tag + "^{commit}"], text=True
        ).strip()
        != commit
    ):
        raise SystemExit("Version already tagged at another commit")
    candidates = Path("dist/candidates") / commit
    if action == "build":
        candidate(version, candidates)
    else:
        output = Path("dist/signed") / version
        release(version, candidates, output, action == "sign")
        print(f"Verified {output} for {commit}")


if __name__ == "__main__":
    main()
