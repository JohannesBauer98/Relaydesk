"""Keep python -m host working in an uninstalled checkout, even with -S."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
# Resolve the real package instead of this checkout's namespace package.
del sys.modules["host"]
runpy.run_module("host", run_name="__main__", alter_sys=True)
