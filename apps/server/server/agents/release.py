"""Deployment version and desktop protocol compatibility."""

from importlib.metadata import version
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
_file = (_root.parent.parent if _root.parent.name == "apps" else _root) / "VERSION"
VERSION = _file.read_text().strip() if _file.is_file() else version("relaydesk")


def compatible(reported: str | None) -> bool | None:
    if reported is None:
        return None  # Legacy clients remain eligible during rolling upgrades.
    return reported.split(".")[:2] == VERSION.split(".")[:2]
