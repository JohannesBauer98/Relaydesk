"""Synchronize static pages and verify release assets against the tagged tree."""

import argparse
import hashlib
import io
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build.package_agents import NATIVE, build  # noqa: E402
from release.changelog import REPO, SITE, page_shell, sync_changelog  # noqa: E402
from release.guides import sync_guides  # noqa: E402

VERSION = Path("VERSION").read_text().strip()
TAG = f"v{VERSION}"
PREFIX = f"Relaydesk-{TAG}"
BASE = f"https://github.com/JohannesBauer98/Relaydesk/releases/download/{TAG}/"
SERVER = f"{PREFIX}-source.zip"
AGENTS = {f"{PREFIX}-{t}-source.zip": t for t in [*NATIVE, "cli"]}
GROUPS = {"SHA256SUMS": [SERVER], "SHA256SUMS-agents": sorted(AGENTS)}
PAGES = {
    ("", "demo"): (
        "Relaydesk Demo · Workflow-Editor",
        "Sieh dir im Workflow-Editor an, wie du Auslöser, Aufgaben und Rechner für einen Desktop-Workflow auswählst.",
    ),
    ("en/", "demo"): (
        "Relaydesk demo · Workflow editor",
        "Explore triggers, task instructions and computer selection in a guided tour of the Relaydesk workflow editor.",
    ),
    ("", "downloads"): (
        "Relaydesk Downloads · Server und Agenten",
        "Lade den Relaydesk-Server für Docker Compose und die Agenten für macOS, Windows, Linux X11 und die CLI mit Prüfsummen herunter.",
    ),
    ("en/", "downloads"): (
        "Relaydesk downloads · Server and agents",
        "Download the Relaydesk Docker Compose server, macOS, Windows, Linux X11 and CLI agent sources and checksums.",
    ),
}


def sync_pages(write=False):
    """Render the editor tour and download list with the shared website shell."""
    sources = Path(__file__).resolve().parents[2] / "docs/website"
    for (prefix, route), (title, description) in PAGES.items():
        language = "en" if prefix else "de"
        template = sources / f"{route}.{language}.html"
        head, footer = page_shell(prefix, route, title, description)
        body = template.read_text().format(
            home=f"/{prefix}",
            tag=TAG,
            base=BASE,
            package=BASE + PREFIX,
            release=f"{REPO}/releases/tag/{TAG}",
        )
        path = SITE / prefix / route / "index.html"
        html = (
            head
            + f"    <!-- Generated from {template.name} by make sync-release -->\n"
            + body
            + footer
        )
        if route == "downloads":
            links = re.findall(r'href="([^"]+/releases/download/[^"]+)"', html)
            expected = [BASE + name for name in [SERVER, *AGENTS, *GROUPS]]
            if (
                sorted(links) != sorted(expected)
                or f'href="/{prefix}changelog/#{TAG}"' not in html
            ):
                raise ValueError(f"Incorrect version or download links in {template}")
        if write:
            path.parent.mkdir(exist_ok=True)
            path.write_text(html)
        elif not path.exists() or path.read_text() != html:
            raise ValueError(f"{path} is stale. Run make sync-release")


def versioned_links(html: str, version: str) -> str:
    tag = f"v{version}"
    updated = re.sub(r"v\d+\.\d+\.\d+", tag, html)
    # Published tags keep the file layout they shipped with.
    if tuple(map(int, version.split("."))) > (0, 2, 3):
        for old, new in {
            "src/native/README.md": "apps/agent/native/README.md",
            "src/agent/README.md": "apps/agent/README.md",
            "docs/demo.md": "docs/features/demo.md",
            "docs/operations.md": "docs/operations/operations.md",
            "docs/openai.md": "docs/integrations/openai.md",
            "docs/validation.md": "docs/development/validation.md",
        }.items():
            updated = updated.replace(f"/blob/{tag}/{old}", f"/blob/{tag}/{new}")
    return updated


def website(write=False):
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", VERSION):
        raise ValueError("Invalid VERSION")
    for route in ["", "en", "rechtliches", "en/legal"]:
        path = Path("apps/website") / route / "index.html"
        html = path.read_text()
        updated = versioned_links(html, VERSION)
        if write:
            path.write_text(updated)
        elif html != updated:
            raise ValueError(f"{path} is stale. Run make sync-release")
        if route in ("", "en"):
            label = "Latest release" if route == "en" else "Aktuelle Version"
            home = f"/{route}/" if route else "/"
            history = home + "changelog/"
            if (
                f'href="{history}"' not in updated
                or f'href="{history}#{TAG}"' not in updated
            ):
                raise ValueError(f"Missing changelog links in {path}")
            if (
                f'href="{home}downloads/"' not in updated
                or f">{TAG} · {label}</a" not in updated
                or "public beta" in updated.lower()
            ):
                raise ValueError(f"Incorrect version or download links in {path}")
            for label in (
                "Selected apps",
                "Verify and save",
                "Start agent",
                "--managed-apps",
                "Settings › System overview",
            ):
                if label not in updated:
                    raise ValueError(f"Missing setup guidance in {path}: {label}")
    readme = Path("README.md").read_text()
    if readme.splitlines()[0] != f"# Relaydesk {VERSION}":
        raise ValueError("Update the README title")
    if (
        re.search(r"^## What['’]s new", readme, re.I | re.M)
        or "[Changelog](CHANGELOG.md)" not in readme
    ):
        raise ValueError(
            "Keep release notes in CHANGELOG.md and link it from README.md"
        )
    sync_pages(write)
    sync_changelog(VERSION, write)
    sync_guides(VERSION, write)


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
    else:
        source = {SERVER, *AGENTS, *GROUPS}
        signed = {
            "linux.zip.asc",
            *(f"{t}.zip{ext}" for t in NATIVE for ext in ("", ".sig")),
        }
        files = {path.name for path in folder.iterdir()}
        if files not in (source, source | signed) or any(
            path.is_symlink() or not path.is_file() for path in folder.iterdir()
        ):
            raise ValueError("Unexpected release inventory")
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


def check_container(container):
    """Read only the release marker and bundled downloads, never operator data."""

    def read(name):
        return subprocess.check_output(
            ["docker", "exec", container, "cat", "/app/" + name]
        )

    try:
        version = read("VERSION").decode().strip()
    except subprocess.CalledProcessError:
        raise SystemExit(
            "Cannot read the server version. Check the container name and rebuild older images."
        )
    if version != VERSION:
        raise SystemExit(f"Container reports {version}, expected {VERSION}")
    with TemporaryDirectory() as temp:
        reference = Path(temp)
        build(reference)
        for target in AGENTS.values():
            name = f"{target}-source.zip"
            try:
                compare(io.BytesIO(read("downloads/" + name)), reference / name)
            except ValueError as error:
                raise SystemExit(
                    f"Container download {name} differs from the checkout: {error}"
                ) from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--container", metavar="APP_CONTAINER")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--build", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    website(args.write)
    if args.container:
        check_container(args.container)
    if args.build or args.verify:
        if subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"]
        ):
            raise SystemExit("Use a clean checkout for release artifacts")
        assets(args.build or args.verify, args.build is not None)
    print(f"Checked Relaydesk {TAG}")
