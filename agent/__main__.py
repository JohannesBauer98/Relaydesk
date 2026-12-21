"""Keep python -m agent working in an uninstalled checkout, even with -S."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
# Resolve the real package instead of this checkout's namespace package.
del sys.modules["agent"]
runpy.run_module("agent", run_name="__main__", alter_sys=True)
