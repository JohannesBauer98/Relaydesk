"""Read-only runner smoke test. Never open an app, capture a screen or claim work."""

import contextlib
import io
import sys
from pathlib import Path
from unittest.mock import patch

from agent.__main__ import main
from agent.discovery import installed


def check():
    output = io.StringIO()
    with (
        contextlib.redirect_stdout(output),
        patch.object(sys, "argv", ["agent", "--list-desktop-apps"]),
        patch("agent.cli.commands.Api") as api,
    ):
        assert main() == 0
        api.assert_not_called()
    paths = [Path(row.split(" = ", 1)[1]) for row in output.getvalue().splitlines()[1:]]
    assert paths and all(installed(path) for path in paths)
    assert len(set(paths)) == len(paths)
    if sys.platform == "darwin":
        assert Path("/Applications/Safari.app").resolve() in paths
    if sys.platform == "linux":
        assert Path("/usr/bin/gnome-calculator") in paths
    print(f"{sys.platform}: verified {len(paths)} GUI applications")


if __name__ == "__main__":
    check()
