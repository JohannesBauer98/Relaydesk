"""Synchronize static pages and verify release assets against the tagged tree."""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from package_agents import NATIVE, build

VERSION = Path("VERSION").read_text().strip()
TAG = f"v{VERSION}"
PREFIX = f"Relaydesk-{TAG}"
BASE = f"https://github.com/JohannesBauer98/Relaydesk/releases/download/{TAG}/"
SERVER = f"{PREFIX}-source.zip"
AGENTS = {f"{PREFIX}-{t}-source.zip": t for t in [*NATIVE, "cli"]}
GROUPS = {"SHA256SUMS": [SERVER], "SHA256SUMS-agents": sorted(AGENTS)}


def website(write=False):
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", VERSION):
        raise ValueError("Invalid VERSION")
    for route in ["", "en", "rechtliches", "en/legal"]:
        path = Path("src/website") / route / "index.html"
        html = path.read_text()
        updated = re.sub(r"v\d+\.\d+\.\d+", TAG, html)
        if write:
            path.write_text(updated)
        elif html != updated:
            raise ValueError(f"{path} is stale. Run make sync-release")
        if route in ("", "en"):
            links = re.findall(r'href="([^"]+/releases/download/[^"]+)"', updated)
            expected = [BASE + name for name in [SERVER, *AGENTS, *GROUPS]]
            if (
                sorted(links) != sorted(expected)
                or f">{TAG} · Public Beta" not in updated
            ):
                raise ValueError(f"Incorrect version or download links in {path}")
            for label in (
                "Selected apps",
                "Verify and save",
                "Start agent",
                "--managed-apps",
            ):
                if label not in updated:
                    raise ValueError(f"Missing setup guidance in {path}: {label}")
    if Path("README.md").read_text().splitlines()[0] != f"# Relaydesk {VERSION}":
        raise ValueError("Update the README title")


def compare(actual, expected):
    with ZipFile(actual) as a, ZipFile(expected) as b:
        if sorted(a.namelist()) != sorted(b.namelist()):
            raise ValueError(f"Unexpected file list in {actual}")
        for name in b.namelist():
            if a.read(name) != b.read(name):
                raise ValueError(f"Different content in {actual}: {name}")


def assets(folder, create):
    if create:
        folder.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as temp:
        reference = Path(temp)
        tracked = (
            subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
        )
        build(reference, set(tracked))
        subprocess.run(
            ["git", "archive", "--format=zip", "-o", str(reference / SERVER), "HEAD"],
            check=True,
        )
        for name, target in AGENTS.items():
            (reference / f"{target}-source.zip").rename(reference / name)
        for manifest, names in GROUPS.items():
            sums = ""
            for name in names:
                path = folder / name
                if create:
                    path.write_bytes((reference / name).read_bytes())
                compare(path, reference / name)
                sums += (
                    hashlib.sha256(path.read_bytes()).hexdigest() + "  " + name + "\n"
                )
            if create:
                (folder / manifest).write_text(sums)
            if sorted((folder / manifest).read_text().splitlines()) != sorted(
                sums.splitlines()
            ):
                raise ValueError(f"Incorrect {manifest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--build", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    website(args.write)
    if args.build or args.verify:
        if subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"]
        ):
            raise SystemExit("Use a clean checkout for release artifacts")
        assets(args.build or args.verify, args.build is not None)
    print(f"Checked Relaydesk {TAG}")
