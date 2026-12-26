import hashlib
import json
import zlib
from pathlib import Path
from tempfile import TemporaryFile
from typing import Literal, get_args
from zipfile import BadZipFile, ZipFile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from server.core.controls import controls

from .release import VERSION

Target = Literal["windows", "macos", "linux", "cli"]
ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "packages"
SOURCES = ROOT / "downloads"


def verified_copy(path, target):
    # Return the exact bytes verified, even if an operator replaces the archive.
    result = TemporaryFile()
    try:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                result.write(chunk)
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(controls.signing_key))
        message = f"Relaydesk:{VERSION}:{target}:{digest.hexdigest()}".encode()
        key.verify(path.with_suffix(".zip.sig").read_bytes(), message)
        result.seek(0)
        return result
    except (OSError, InvalidSignature, ValueError):
        result.close()
        return None


def matching_package(path: Path, target: Target) -> bool:
    """Check trusted operator packages without extracting their contents."""
    if not path.is_file():
        return False
    if controls.signing_key:
        copy = verified_copy(path, target)
        if copy is None:
            return False
        with copy:
            return valid_archive(copy, target)
    return valid_archive(path, target)


def valid_archive(path, target):
    try:
        with ZipFile(path) as archive:
            entries = [
                item for item in archive.infolist() if item.filename == "relaydesk.json"
            ]
            if len(entries) != 1 or entries[0].file_size > 4096:
                return False
            if not any(
                not i.is_dir() and i.file_size and i != entries[0]
                for i in archive.infolist()
            ):
                return False
            with archive.open(entries[0]) as stream:
                metadata = json.loads(stream.read(4097))
            return (
                isinstance(metadata, dict)
                and metadata.get("source", False) is False
                and metadata.get("version") == VERSION
                and metadata.get("target") == target
            )
    except (
        OSError,
        ValueError,
        RuntimeError,
        BadZipFile,
        EOFError,
        zlib.error,
        RecursionError,
    ):
        return False


def package_path(target: Target) -> Path:
    # The optional read-only release mount follows server upgrades and rollbacks.
    if target == "macos" and (PACKAGES / "macos-releases").is_dir():
        return PACKAGES / "macos-releases" / VERSION / "arm64" / "macos.zip"
    return PACKAGES / f"{target}.zip"


def available():
    return [
        target
        for target in get_args(Target)
        if matching_package(package_path(target), target)
    ]


def download(target: Target, source: bool):
    name = f"{target}-source.zip" if source else f"{target}.zip"
    path = SOURCES / name if source else package_path(target)
    if not path.is_file() or (
        not source and not controls.signing_key and not matching_package(path, target)
    ):
        raise HTTPException(404, "Agent package unavailable")
    if controls.signing_key and not source:
        copy = verified_copy(path, target)
        if copy is None:
            raise HTTPException(404, "Agent package unavailable")

        if not valid_archive(copy, target):
            copy.close()
            raise HTTPException(404, "Agent package unavailable")
        copy.seek(0)

        def stream():
            with copy:
                yield from iter(lambda: copy.read(65536), b"")

        return StreamingResponse(
            stream(),
            headers={"Content-Disposition": f'attachment; filename="Relaydesk-{name}"'},
            media_type="application/zip",
        )
    return FileResponse(
        path, filename=f"Relaydesk-{name}", media_type="application/zip"
    )
