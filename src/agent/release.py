"""Read the same version from a checkout, frozen helper or installed wheel."""

import sys
from importlib.metadata import version
from pathlib import Path

_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
_file = _root / "VERSION"
VERSION = _file.read_text().strip() if _file.is_file() else version("relaydesk")
