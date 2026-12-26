"""Run from the repository root using a clean Python 3.12 build environment."""

import os
import sys
from pathlib import Path

from PyInstaller.__main__ import run

output = Path(os.environ.get("RELAYDESK_BUILD_DIR", "dist"))
args = [
    "--noconfirm",
    "--clean",
    "--onedir",
    "--console",
    "--name",
    "relaydesk-worker",
    "--add-data",
    f"{Path(__file__).resolve().parents[2] / 'VERSION'}:.",
    "--paths",
    "apps/agent",
    "--paths",
    "packages",
    "--workpath",
    str(output / "build"),
    "--specpath",
    str(output),
    "--distpath",
    str(output),
]
if sys.platform == "linux":
    args.extend(["--collect-submodules", "Xlib"])
if sys.platform == "darwin" and os.getenv("CODESIGN_IDENTITY"):
    args.extend(["--codesign-identity", os.environ["CODESIGN_IDENTITY"]])
run([*args, "apps/agent/agent/bridge.py"])
