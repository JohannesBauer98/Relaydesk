"""Launch the local agent package without installation or site packages."""

import importlib
import runpy
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root / "apps/agent"), str(root / "packages")]

if __name__ == "__main__":
    runpy.run_module("agent", run_name="__main__", alter_sys=True)
else:
    # Imports from the checkout must see the package, including its submodules.
    del sys.modules[__name__]
    importlib.import_module(__name__)
