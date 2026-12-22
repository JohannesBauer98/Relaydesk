from pathlib import Path
from typing import Literal, get_args

from fastapi import HTTPException
from fastapi.responses import FileResponse

Target = Literal["windows", "macos", "linux", "cli"]
ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "packages"
SOURCES = ROOT / "downloads"


def available():
    return [
        target for target in get_args(Target)
        if (PACKAGES / f"{target}.zip").is_file()
    ]


def download(target: Target, source: bool):
    folder = SOURCES if source else PACKAGES
    name = f"{target}-source.zip" if source else f"{target}.zip"
    path = folder / name
    if not path.is_file():
        raise HTTPException(404, "Agent package unavailable")
    return FileResponse(path, filename=f"Relaydesk-{name}", media_type="application/zip")
