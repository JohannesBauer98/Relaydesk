import json
import zlib
from pathlib import Path
from typing import Literal, get_args
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from fastapi.responses import FileResponse

from .release import VERSION

Target = Literal["windows", "macos", "linux", "cli"]
ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "packages"
SOURCES = ROOT / "downloads"


def matching_package(path: Path, target: Target) -> bool:
    """Check trusted operator packages without extracting their contents."""
    if not path.is_file():
        return False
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


def available():
    return [
        target
        for target in get_args(Target)
        if matching_package(PACKAGES / f"{target}.zip", target)
    ]


def download(target: Target, source: bool):
    folder = SOURCES if source else PACKAGES
    name = f"{target}-source.zip" if source else f"{target}.zip"
    path = folder / name
    if not path.is_file() or (not source and not matching_package(path, target)):
        raise HTTPException(404, "Agent package unavailable")
    return FileResponse(
        path, filename=f"Relaydesk-{name}", media_type="application/zip"
    )
