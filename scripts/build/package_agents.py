"""Build offline download archives from the console checkout, without operator data."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

COMMON = [
    "LICENSE",
    "docs/operations/diagnostics.md",
    "VERSION",
    "agent/__main__.py",
    "apps/agent/agent/**/*.py",
    "apps/agent/requirements/*.txt",
    "apps/agent/README.md",
    "packages/relaydesk_client/**/*.py",
    "packages/relaydesk_diagnostics/**/*.py",
]
DESKTOP = [
    "scripts/build/build_worker.py",
    "apps/console/vendor/LUCIDE-LICENSE.txt",
    "apps/agent/native/README.md",
    "apps/agent/native/branding/waypoints.png",
]
NATIVE = {
    "windows": [
        "branding/Agent.ico", "windows/*.cs", "windows/*.xaml",
        "windows/Relaydesk.csproj", "windows/README.md",
        "windows/tests/*.cs", "windows/tests/ProtocolTests.csproj",
    ],
    "macos": [
        "branding/Agent.icns", "macos/*.swift", "macos/*.sh",
        "macos/Info.plist", "macos/tests/*.swift",
    ],
    "linux": ["linux/relaydesk-agent", "linux/login.py", "linux/test_*.py"],
}


def build(output=Path("downloads"), tracked=None):
    version = Path("VERSION").read_text().strip()
    output.mkdir(exist_ok=True)
    for target in [*NATIVE, "cli"]:
        patterns = COMMON.copy()
        guide = "apps/agent/README.md"
        if target != "cli":
            patterns.extend(DESKTOP)
            patterns.extend("apps/agent/native/" + item for item in NATIVE[target])
            guide = "apps/agent/native/README.md"
        with ZipFile(output / f"{target}-source.zip", "w", ZIP_DEFLATED) as archive:
            archive.writestr("relaydesk.json", json.dumps(dict(target=target, version=version, source=True)))
            archive.writestr(
                "README.md",
                f"# Relaydesk Agent {version} ({target})\n\n"
                f"Extract the complete archive. Follow [{guide}]({guide}) for "
                "your platform, running commands from this directory. "
                "This source package contains no credentials. Register the target "
                "computer in Relaydesk to obtain its token.\n",
            )
            for pattern in patterns:
                paths = sorted(Path().glob(pattern))
                if tracked is not None:
                    paths = [path for path in paths if path.as_posix() in tracked]
                if not paths:
                    raise FileNotFoundError(pattern)
                for path in paths:
                    if path.is_symlink() or not path.is_file():
                        raise ValueError(path)
                    archive.write(path)


if __name__ == "__main__":
    build()
