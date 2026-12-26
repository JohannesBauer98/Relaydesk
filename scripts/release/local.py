"""Local Codex release steps. Only the Sites skill can publish the verified tree."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.release.changelog import REPO, SITE
from scripts.release import sync

SLUG = REPO.removeprefix("https://github.com/")
LOGS = {"en": Path("CHANGELOG.md"), "de": Path("CHANGELOG.de.md")}
SYNC = Path(__file__).with_name("sync.py").resolve()


def prepare(data):
    """Validate both translations and generated pages before writing any changes."""
    version = data["version"]
    if not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version):
        raise ValueError("Expected X.Y.Z")
    old = Path("VERSION").read_text().strip()
    if tuple(map(int, version.split("."))) <= tuple(map(int, old.split("."))):
        raise ValueError("Expected a newer version. For retries run make test-parity")
    stamp = date.fromisoformat(data["date"]).isoformat()
    headers = {
        "en": f"[{version}]({REPO}/releases/tag/v{version}) — {stamp}",
        "de": version,
    }
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for lang, path in LOGS.items():
            lines = []
            for item in data["changes"]:
                line = item[lang].strip()
                if not line or len(line.splitlines()) != 1:
                    raise ValueError(f"Expected one nonempty line for {lang}")
                lines.append("- " + line)
            if "upgrade" in data:
                note = data["upgrade"][lang].strip()
                if not note or len(note.splitlines()) != 1:
                    raise ValueError(f"Expected one upgrade paragraph for {lang}")
                lines.extend(["", note])
            entry = f"## {headers[lang]}\n\n" + "\n".join(lines)
            title, history = path.read_text().split("\n\n", 1)
            (root / path).write_text(f"{title}\n\n{entry}\n\n{history}")
        (root / "VERSION").write_text(version + "\n")
        readme = Path("README.md").read_text()
        readme = readme.replace(f"# Relaydesk {old}\n", f"# Relaydesk {version}\n", 1)
        # Keep historical version references and migration instructions intact.
        readme = "".join(
            line.replace(f"v{old}", f"v{version}")
            if line.startswith(f"For [v{old}]")
            else line
            for line in readme.splitlines(keepends=True)
        ).replace(f'"version":"{old}"', f'"version":"{version}"')
        (root / "README.md").write_text(readme)
        for page in SITE.rglob("index.html"):
            (root / page).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(page, root / page)
        subprocess.run([sys.executable, str(SYNC), "--write"], cwd=root, check=True)
        for source in root.rglob("*"):
            if source.is_file():
                dest = source.relative_to(root)
                if not dest.exists() or source.read_bytes() != dest.read_bytes():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, dest)


def verify_live_release():
    """Require the current public stable tag and verify its actual download bytes."""
    sync.website()
    if subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("Use a clean release checkout")
    gh = shutil.which("gh") or str(Path.home() / ".local/bin/gh")
    release = json.loads(
        subprocess.check_output(
            [
                gh,
                "release",
                "view",
                "--repo",
                SLUG,
                "--json",
                "tagName,isDraft,isPrerelease",
            ]
        )
    )
    if release["isDraft"] or release["isPrerelease"] or release["tagName"] != sync.TAG:
        raise ValueError(
            "Expected the latest published stable release to match VERSION"
        )
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    remote = subprocess.check_output(
        [gh, "api", f"repos/{SLUG}/commits/{sync.TAG}", "--jq", ".sha"], text=True
    ).strip()
    if remote != head:
        raise ValueError("Published tag does not match HEAD")
    with TemporaryDirectory() as tmp:
        download = [gh, "release", "download", sync.TAG, "--repo", SLUG, "--dir", tmp]
        for name in [sync.SERVER, *sync.AGENTS, *sync.GROUPS]:
            download.extend(["--pattern", name])
        subprocess.run(download, check=True)
        sync.assets(Path(tmp), create=False)
    print(f"Verified {sync.TAG}. Publish only {head}:apps/website")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["prepare", "verify-live"])
    args = parser.parse_args()
    if args.step == "prepare":
        prepare(json.load(sys.stdin))
    else:
        verify_live_release()


if __name__ == "__main__":
    main()
