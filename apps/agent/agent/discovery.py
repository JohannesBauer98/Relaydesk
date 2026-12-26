"""Discover local GUI registrations without running commands from metadata."""

import configparser
import os
import plistlib
import re
import shlex
import stat
import subprocess
import sys
from functools import lru_cache
from itertools import chain
from pathlib import Path

from agent.platforms.linux import entries as linux_entries

MAX_APPS = 64


def _local(path):
    return (
        path.is_absolute()
        and path.exists()
        and not path.is_symlink()
        and path.resolve(strict=True) == path
    )


def _bundle_info(path):
    if not _local(path):
        return None
    with (path / "Contents/Info.plist").open("rb") as source:
        info = plistlib.load(source)
    if not isinstance(info, dict) or info.get("CFBundlePackageType") != "APPL":
        return None
    name = info.get("CFBundleExecutable")
    if not isinstance(name, str) or not name or Path(name).name != name:
        return None
    exe = path / "Contents/MacOS" / name
    if not exe.is_file() or exe.resolve() != exe or not os.access(exe, os.X_OK):
        return None
    return info


def installed(path):
    if sys.platform == "darwin":
        return _bundle_info(path) is not None
    if not _local(path) or not path.is_file() or not os.access(path, os.X_OK):
        return False
    with path.open("rb") as source:
        return source.read(4).startswith(
            b"MZ" if sys.platform == "win32" else b"\x7fELF"
        )


_MAC_CATEGORIES = {
    "public.app-category." + name
    for name in (
        "books", "business", "education", "entertainment", "finance", "food-drink",
        "games", "graphics-design", "healthcare-fitness", "lifestyle", "medical",
        "music", "navigation", "news", "photography", "productivity", "reference",
        "shopping", "social-networking", "sports", "travel", "video", "weather",
    )
}


def trusted_bundle(path, *, system=False, managed=True):
    info = _bundle_info(path)
    if not info or info.get("LSBackgroundOnly") or info.get("LSUIElement"):
        return False
    category = info.get("LSApplicationCategoryType", "")
    if not isinstance(category, str) or category in (
        "public.app-category.developer-tools",
        "public.app-category.utilities",
    ):
        return False
    if managed and not system and category not in _MAC_CATEGORIES:
        return False
    identifier = info.get("CFBundleIdentifier")
    if not isinstance(identifier, str) or not identifier:
        return False
    executable = path / "Contents/MacOS" / info["CFBundleExecutable"]
    if _UNSAFE.search(f"{path.stem} {identifier} {executable.name}"):
        return False
    if system:
        return True
    stamps = tuple(
        (f.stat().st_ino, f.stat().st_ctime_ns)
        for f in (path, path / "Contents/Info.plist", executable)
    )
    return signed_bundle(path, stamps)


@lru_cache(maxsize=512)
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


# Never offer general command surfaces, privileged settings or credential managers.
_UNSAFE = re.compile(
    r"terminal|console|shell|commandprompt|powershell|iterm|"
    r"password|keychain|wallet|bitwarden|keepass|lastpass|dashlane|"
    r"(?<![a-z0-9])(?:[wc])?script|applescript|osascript|scripteditor|"
    r"automator|shortcuts|launcher|settings|systempreferences|"
    r"remote desktop|teamviewer|anydesk|screencontinuity|relaydesk|"
    r"python|regedit|rundll32|explorer\.exe|"
    r"visual studio|vscode|xcode|sublime|emacs|xterm|konsole|"
    r"(?<![a-z0-9])(?:(?:cmd|wt|node|wsl)\.exe|(?:mac|neo|[gmnrv])?vim(?:r|\d+)?\b)|"
    r"filemanager|nautilus|dolphin|thunar|installer|uninstall|debugger",
    re.IGNORECASE,
)


def mac_apps(folder, system=False, *, managed=False, target=None):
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
            if target is not None and str(path) != target:
                continue
            if trusted_bundle(path, system=system, managed=managed):
                yield entry.stem, path
        except (
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
            plistlib.InvalidFileException,
        ):
            continue


_LINUX_ROOT = Path("/")
_LINUX_UID = 0
_LINUX_BINS = ("usr/bin", "usr/local/bin", "usr/games", "usr/local/games")
_LINUX_PACKAGES = ("opt",) + tuple(
    f"{prefix}/{name}"
    for prefix in ("usr", "usr/local")
    for name in ("lib", "lib32", "lib64", "libexec")
)
_LINUX_LAUNCHERS = {
    "bash", "busybox", "dash", "env", "fish", "flatpak", "gtk-launch",
    "ksh", "node", "perl", "pkexec", "ruby", "sh", "snap", "xdg-open", "zsh",
}


def _linux_protected(path):
    # Check ancestors first. In particular /opt and /usr/local can contain
    # user-maintained trees, even when the final file belongs to root.
    current = _LINUX_ROOT
    for part in path.relative_to(_LINUX_ROOT).parts:
        current /= part
        info = current.lstat()
        if (
            info.st_uid != _LINUX_UID
            or info.st_mode & 0o022
            or stat.S_ISLNK(info.st_mode)
        ):
            return False
    return True


def _linux_entries(include_extra):
    # Untrusted entries cannot hide, rename or replace protected registrations.
    system = [_LINUX_ROOT / prefix / "share/applications" for prefix in ("usr/local", "usr")]
    directories = list(system)
    if include_extra:
        directories.extend(linux_entries.extra_directories(_LINUX_ROOT))
    seen = set()
    for directory in dict.fromkeys(directories):
        try:
            is_system = directory in system
            if is_system and not _linux_protected(directory):
                continue
            for identifier, desktop in linux_entries.desktop_files(directory):
                if identifier not in seen:
                    seen.add(identifier)
                    yield identifier, desktop, is_system
        except OSError:
            continue


def _linux_executable(program):
    # Never search the environment's PATH or guess a binary inside a package.
    path = Path(program)
    if path.name in _LINUX_LAUNCHERS or re.search(r"\.so(?:\.\d+)*$", path.name):
        return None
    if path.is_absolute():
        relative = path.relative_to(_LINUX_ROOT)
        if ".." in relative.parts or not (
            str(relative.parent) in _LINUX_BINS
            or any(relative.is_relative_to(folder) for folder in _LINUX_PACKAGES)
        ):
            return None
        candidates = (path,)
    elif re.fullmatch(r"[a-zA-Z0-9_.+-]+", program) and program not in (".", ".."):
        candidates = (_LINUX_ROOT / folder / program for folder in _LINUX_BINS)
    else:
        return None

    for candidate in candidates:
        try:
            if not _linux_protected(candidate):
                return None
        except FileNotFoundError:
            continue
        # A blocked registration must not fall through to a different app.
        if (
            not _UNSAFE.search(str(candidate.relative_to(_LINUX_ROOT)))
            and not candidate.stat().st_mode & (stat.S_ISUID | stat.S_ISGID)
            and installed(candidate)
        ):
            return candidate
        return None
    return None


def _linux_target(item, protected):
    if item.getboolean("Terminal", False) or _UNSAFE.search(item["Name"]):
        return None, "Restricted application"
    command = item.get("Exec", "")
    if item.get("X-Flatpak") or command.startswith(("/usr/bin/flatpak ", "flatpak ")):
        return None, "Flatpak launcher"
    if item.get("X-SnapInstanceName") or command.startswith(("/snap/bin/", "snap ", "/usr/bin/snap ")):
        return None, "Snap launcher"
    if not protected:
        return None, "Unverified desktop entry"
    categories = set(item.get("Categories", "").split(";"))
    if categories & {
        "Development", "System", "Settings", "TerminalEmulator", "Shell", "IDE",
        "Debugger", "FileTools", "RemoteAccess", "FileManager",
    }:
        return None, "Restricted application"
    if not categories & {
        "Office", "Graphics", "AudioVideo", "Audio", "Video", "Science", "Math",
        "Photography", "Publishing", "WordProcessor", "Spreadsheet", "Presentation",
        "Email", "Maps", "Education", "Game", "TextEditor", "Calculator",
        "WebBrowser", "Calendar", "Viewer",
    }:
        return None, "Unsupported app category"
    # Do not expand launch options, desktop actions, TryExec or environment variables.
    args = shlex.split(command)
    if not args or any(arg not in ("%f", "%F", "%u", "%U") for arg in args[1:]):
        return None, "Requires a launcher or options"
    path = _linux_executable(args[0])
    if path is None or not str(path).isprintable() or len(str(path)) > 1024:
        return None, "No supported executable"
    return path, None


def linux_apps(catalog=None):
    for identifier, desktop, system in _linux_entries(catalog is not None):
        try:
            protected = system and _linux_protected(desktop)
            if not protected and catalog is None:
                continue
            item = linux_entries.read_entry(desktop)
            if item is None:
                continue
            path, reason = _linux_target(item, protected)
            if catalog is not None:
                details = linux_entries.display_details(item, identifier)
                if reason:
                    catalog.unavailable.append(dict(name=item["Name"], reason=reason, **details))
                else:
                    catalog.details.setdefault(str(path), details)
            if path is not None:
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


class LocalCatalog:
    """Presentation metadata never participates in polling or grant validation."""

    def __init__(self, *, managed):
        self.details = {}
        self.unavailable = []
        self.apps = discover(managed=managed, catalog=self)
        self.unavailable.sort(key=lambda app: app["name"].casefold())


def discover(*, managed=False, target=None, catalog=None):
    """Match only local registrations. Never open a path supplied by a caller."""
    if sys.platform == "darwin":
        candidates = chain(
            mac_apps(Path("/System/Applications"), system=True, target=target),
            mac_apps(Path("/Applications"), managed=managed, target=target),
        )
    elif sys.platform == "win32":
        candidates = windows_apps()
    elif sys.platform == "linux":
        candidates = linux_apps(catalog)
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
        if target is not None and str(path) != target:
            continue
        # Labels are presentation only. Two registrations can share a name.
        base = label
        number = 2
        while label in apps:
            suffix = f" ({number})"
            label = base[: 255 - len(suffix)] + suffix
            number += 1
        apps[label] = str(path)
        seen.add(path)
    return dict(sorted(apps.items(), key=lambda pair: pair[0].casefold()))
