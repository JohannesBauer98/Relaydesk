"""Discover local GUI registrations without running commands from metadata."""

import configparser
import os
import plistlib
import re
import shlex
import subprocess
import sys
from functools import lru_cache
from itertools import chain
from pathlib import Path


def installed(path):
    if (
        not path.is_absolute()
        or not path.exists()
        or path.resolve(strict=True) != path
        or path.is_symlink()
    ):
        return False
    if sys.platform == "darwin":
        with (path / "Contents/Info.plist").open("rb") as source:
            info = plistlib.load(source)
        name = info.get("CFBundleExecutable", "")
        return (
            info.get("CFBundlePackageType") == "APPL"
            and isinstance(name, str)
            and bool(name)
            and Path(name).name == name
            and (path / "Contents/MacOS" / name).is_file()
            and (path / "Contents/MacOS" / name).resolve()
            == path / "Contents/MacOS" / name
            and os.access(path / "Contents/MacOS" / name, os.X_OK)
        )
    if not path.is_file() or not os.access(path, os.X_OK):
        return False
    with path.open("rb") as source:
        return source.read(4).startswith(
            b"MZ" if sys.platform == "win32" else b"\x7fELF"
        )


def trusted_bundle(path):
    if not installed(path) or not path.stem.isprintable():
        return False
    info_file = path / "Contents/Info.plist"
    with info_file.open("rb") as source:
        info = plistlib.load(source)
    executable = path / "Contents/MacOS" / info["CFBundleExecutable"]
    if executable.resolve(strict=True) != executable or not executable.is_file():
        return False
    category = info.get("LSApplicationCategoryType", "")
    if not isinstance(category, str) or category not in {
        "public.app-category." + name
        for name in (
            "business",
            "education",
            "entertainment",
            "finance",
            "graphics-design",
            "lifestyle",
            "music",
            "news",
            "photography",
            "productivity",
            "reference",
            "social-networking",
            "sports",
            "travel",
            "video",
            "weather",
        )
    }:
        return False
    identifier = info.get("CFBundleIdentifier")
    if not isinstance(identifier, str) or not identifier:
        return False
    identity = " ".join((path.stem, identifier, info["CFBundleExecutable"])).casefold()
    if _UNSAFE.search(identity):
        return False
    stamps = tuple(
        (f.stat().st_ino, f.stat().st_ctime_ns) for f in (path, info_file, executable)
    )
    return signed_bundle(path, stamps)


@lru_cache(maxsize=64)
def signed_bundle(path, stamps):
    # Recheck when the bundle, metadata or executable changes.
    try:
        return (
            subprocess.run(
                [
                    "/usr/bin/codesign",
                    "--verify",
                    "--strict",
                    "-R=anchor apple generic",
                    str(path),
                ],
                check=False,
                timeout=12,
                capture_output=True,
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def manual_bundles(inventory, requested):
    """Match admin requests against local macOS bundles. Never launch a supplied path."""
    apps = inventory.copy()
    checked = {}
    if sys.platform != "darwin" or not requested:
        return apps, checked
    wanted = set(requested[:32])
    for folder in (Path("/Applications"), Path("/System/Applications")):
        for path in folder.glob("*.app"):
            if (
                str(path) not in wanted
                or path.stem in apps
                or path.stem.startswith(".")
            ):
                continue
            try:
                if trusted_bundle(path):
                    apps[path.stem] = str(path)
                    checked[str(path)] = True
            except (
                OSError,
                RuntimeError,
                ValueError,
                TypeError,
                plistlib.InvalidFileException,
            ):
                pass
    for target in wanted:
        checked.setdefault(target, False)
    return apps, checked


# Never offer general command surfaces, privileged settings or credential managers.
_UNSAFE = re.compile(
    r"terminal|console|shell|commandprompt|cmd\.exe|powershell|wt\.exe|iterm|"
    r"password|keychain|wallet|bitwarden|keepass|lastpass|dashlane|"
    r"script|automator|shortcuts|launcher|settings|systempreferences|"
    r"remote desktop|teamviewer|anydesk|screencontinuity|relaydesk|"
    r"python|node\.exe|wsl\.exe|regedit|rundll32|explorer\.exe|"
    r"visual studio|vscode|xcode|sublime|emacs|vim|xterm|konsole|"
    r"filemanager|nautilus|dolphin|thunar|installer|uninstall|debugger",
    re.IGNORECASE,
)


def mac_apps(folder, system=False):
    for entry in sorted(folder.glob("*.app")):
        try:
            if entry.name.startswith(".") or not entry.stem.isprintable():
                continue
            path = entry
            if entry.is_symlink():
                # macOS presents sealed system apps such as Safari via Cryptex links.
                path = entry.resolve(strict=True)
                root = Path("/System/Volumes/Preboot/Cryptexes/App/System/Applications")
                if path.parent != root or path.name != entry.name:
                    continue
            if not installed(path):
                continue
            with (path / "Contents/Info.plist").open("rb") as source:
                info = plistlib.load(source)
            identity = info.get("CFBundleIdentifier")
            exe = path / "Contents/MacOS" / info["CFBundleExecutable"]
            if (
                not identity
                or not isinstance(identity, str)
                or exe.resolve(strict=True) != exe
                or not exe.is_file()
            ):
                continue
            if info.get("LSBackgroundOnly") or info.get("LSUIElement"):
                continue
            if info.get("LSApplicationCategoryType") in (
                "public.app-category.developer-tools",
                "public.app-category.utilities",
            ):
                continue
            if _UNSAFE.search(f"{entry.stem} {identity} {exe.name}"):
                continue
            if not system:
                stamps = tuple(
                    (f.stat().st_ino, f.stat().st_ctime_ns)
                    for f in (path, path / "Contents/Info.plist", exe)
                )
                if not signed_bundle(path, stamps):
                    continue
            yield entry.stem, path
        except (
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
            plistlib.InvalidFileException,
        ):
            continue


def linux_apps(entries, binaries):
    for desktop in sorted(entries.glob("*.desktop")):
        try:
            if desktop.is_symlink() or desktop.stat().st_size > 256 * 1024:
                continue
            config = configparser.ConfigParser(interpolation=None, strict=False)
            config.read(desktop, encoding="utf-8")
            item = config["Desktop Entry"]
            if item.get("Type") != "Application" or any(
                item.getboolean(k, fallback=False)
                for k in ("Hidden", "NoDisplay", "Terminal")
            ):
                continue
            categories = set(item.get("Categories", "").split(";"))
            if categories & {
                "Development",
                "System",
                "Settings",
                "TerminalEmulator",
                "FileManager",
            }:
                continue
            if not categories & {
                "Office",
                "Graphics",
                "AudioVideo",
                "Education",
                "Game",
                "TextEditor",
                "Calculator",
                "WebBrowser",
                "Calendar",
                "Viewer",
            }:
                continue
            # Only a plain executable and optional file/URL placeholders. No shell,
            # arguments, desktop actions, TryExec or environment variable expansion.
            program, *args = shlex.split(item["Exec"])
            if any(arg not in ("%f", "%F", "%u", "%U") for arg in args):
                continue
            if (
                not re.fullmatch(r"[a-zA-Z0-9_.+-]+", program)
                and not Path(program).is_absolute()
            ):
                continue
            path = binaries / program
            if path.parent == binaries and installed(path):
                yield item["Name"], path
        except (OSError, ValueError, KeyError, RuntimeError, configparser.Error):
            continue


def windows_gui(path, roots):
    if path.suffix.lower() != ".exe" or not any(root in path.parents for root in roots):
        return False
    if not installed(path):
        return False
    with path.open("rb") as source:
        source.seek(60)
        offset = int.from_bytes(source.read(4), "little")
        source.seek(offset)
        if source.read(4) != b"PE\0\0":
            return False
        # IMAGE_OPTIONAL_HEADER.Subsystem must be WINDOWS_GUI, never console.
        source.seek(offset + 24 + 68)
        return source.read(2) == b"\x02\x00"


def windows_apps():
    import winreg

    roots = [
        Path(os.environ[name])
        for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")
        if os.environ.get(name)
    ]
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view
            ) as apps:
                for index in range(winreg.QueryInfoKey(apps)[0]):
                    try:
                        name = winreg.EnumKey(apps, index)
                        raw = winreg.QueryValue(apps, name)
                        if (
                            not isinstance(raw, str)
                            or not raw
                            or raw.strip('"').startswith(("\\", "//"))
                        ):
                            continue
                        path = Path(raw.strip('"'))
                        if path.name.casefold() == name.casefold() and windows_gui(
                            path, roots
                        ):
                            yield path.stem, path
                    except (OSError, ValueError, RuntimeError):
                        continue
        except OSError:
            continue


def discover(*, managed=False):
    """Desktop mode stays local. Managed claims have a 64-path wire limit."""
    if sys.platform == "darwin":
        system = mac_apps(Path("/System/Applications"), system=True)
        # Third-party managed bundles must still pass the explicit manual grant flow.
        candidates = (
            system if managed else chain(system, mac_apps(Path("/Applications")))
        )
    elif sys.platform == "win32":
        candidates = windows_apps()
    elif sys.platform == "linux":
        candidates = linux_apps(Path("/usr/share/applications"), Path("/usr/bin"))
    else:
        return {}
    apps = {}
    seen = set()
    for name, path in candidates:
        label = name.strip()
        if (
            not label
            or len(label) > 255
            or not label.isprintable()
            or not str(path).isprintable()
            or len(str(path)) > 1024
            or path in seen
            or _UNSAFE.search(f"{label} {path.name}")
        ):
            continue
        if label not in apps:
            apps[label] = str(path)
            seen.add(path)
    return dict(
        sorted(apps.items(), key=lambda pair: pair[0].casefold())[
            : 64 if managed else None
        ]
    )
