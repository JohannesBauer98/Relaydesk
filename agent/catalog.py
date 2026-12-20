"""Known desktop targets in system installation directories only."""

import os
import plistlib
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

# Do not interpret shortcut files, .desktop Exec strings, PATH or skill text.
MAC_SYSTEM = (
    "Calculator",
    "Calendar",
    "Chess",
    "Clock",
    "Dictionary",
    "Freeform",
    "Maps",
    "Notes",
    "Numbers",
    "Pages",
    "Keynote",
    "Preview",
    "QuickTime Player",
    "Reminders",
    "Stickies",
    "TextEdit",
    "Weather",
)
MAC_APPLICATIONS = ("Numbers", "Pages", "Keynote", "Skim", "VLC", "IINA", "Krita")
LINUX = {
    "Mousepad": "mousepad",
    "Galculator": "galculator",
    "Calculator": "gnome-calculator",
    "KCalc": "kcalc",
    "Text Editor": "gnome-text-editor",
    "Gedit": "gedit",
    "Leafpad": "leafpad",
    "FeatherPad": "featherpad",
    "Xed": "xed",
    "Evince": "evince",
    "Okular": "okular",
    "Atril": "atril",
    "Document Viewer": "papers",
    "Image Viewer": "eog",
    "Loupe": "loupe",
    "Gwenview": "gwenview",
    "Ristretto": "ristretto",
    "KolourPaint": "kolourpaint",
    "Krita": "krita",
    "Drawing": "drawing",
    "Calendar": "gnome-calendar",
    "Clocks": "gnome-clocks",
    "Weather": "gnome-weather",
    "Dictionary": "gnome-dictionary",
}
WINDOWS = {
    "SumatraPDF": "SumatraPDF/SumatraPDF.exe",
    "Adobe Reader": "Adobe/Acrobat Reader DC/Reader/AcroRd32.exe",
    "Foxit Reader": "Foxit Software/Foxit PDF Reader/FoxitPDFReader.exe",
    "IrfanView": "IrfanView/i_view64.exe",
    "Paint.NET": "paint.net/paintdotnet.exe",
    "Krita": "Krita (x64)/bin/krita.exe",
    "VLC": "VideoLAN/VLC/vlc.exe",
    "ImageGlass": "ImageGlass/ImageGlass.exe",
}
SYSTEM32 = {
    "Notepad": "notepad.exe",
    "Paint": "mspaint.exe",
    "Character Map": "charmap.exe",
}


def locations():
    if sys.platform == "darwin":
        for folder, titles in (
            ("/System/Applications", MAC_SYSTEM),
            ("/Applications", MAC_APPLICATIONS),
        ):
            yield Path(folder), {title: title + ".app" for title in titles}
    elif sys.platform == "win32":
        yield Path(os.environ["SystemRoot"]) / "System32", SYSTEM32
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(key):
                yield Path(os.environ[key]), WINDOWS
    elif sys.platform == "linux":
        yield Path("/usr/bin"), LINUX


def installed(path):
    if not path.is_absolute() or path.resolve(strict=True) != path or path.is_symlink():
        return False
    if sys.platform == "darwin":
        with (path / "Contents/Info.plist").open("rb") as source:
            info = plistlib.load(source)
        name = info.get("CFBundleExecutable", "")
        return (
            info.get("CFBundlePackageType") == "APPL"
            and bool(name)
            and Path(name).name == name
            and os.access(path / "Contents/MacOS" / name, os.X_OK)
        )
    if not path.is_file() or not os.access(path, os.X_OK):
        return False
    with path.open("rb") as source:
        return source.read(4).startswith(
            b"MZ" if sys.platform == "win32" else b"\x7fELF"
        )


def discover(*, managed=False):
    apps = {}
    for folder, entries in locations():
        for label, relative in entries.items():
            path = folder / relative
            try:
                if label not in apps and installed(path):
                    apps[label] = str(path)
            except (OSError, RuntimeError, ValueError, plistlib.InvalidFileException):
                continue
    # Native Chrome uses the signed-in desktop session. Never add it to
    # existing unrestricted --desktop launchers on upgrade.
    if managed and sys.platform == "darwin":
        chrome = Path("/Applications/Google Chrome.app")
        try:
            if installed(chrome):
                apps["Google Chrome"] = str(chrome)
        except (OSError, RuntimeError, ValueError, plistlib.InvalidFileException):
            pass
    return apps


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
    if not isinstance(category, str) or category not in {"public.app-category." + name for name in (
        "business", "education", "entertainment", "finance", "graphics-design",
        "lifestyle", "music", "news", "photography", "productivity", "reference",
        "social-networking", "sports", "travel", "video", "weather",
    )}:
        return False
    identifier = info.get("CFBundleIdentifier")
    if not isinstance(identifier, str) or not identifier:
        return False
    identity = " ".join((path.stem, identifier, info["CFBundleExecutable"])).casefold()
    if any(word in identity for word in (
        "terminal", "password", "keychain", "wallet", "bitwarden", "keepass",
        "1password", "dashlane", "lastpass", "script", "automator", "shortcuts",
        "launcher", "settings", "remote desktop", "teamviewer", "anydesk",
    )):
        return False
    stamps = tuple((f.stat().st_ino, f.stat().st_ctime_ns) for f in (path, info_file, executable))
    return signed_bundle(path, stamps)


@lru_cache(maxsize=64)
def signed_bundle(path, stamps):
    # Recheck when the bundle, metadata or executable changes.
    try:
        return subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", "-R=anchor apple generic", str(path)],
            timeout=12, capture_output=True,
        ).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def manual_bundles(catalog, requested):
    """Match admin requests against local macOS bundles. Never launch a supplied path."""
    apps = catalog.copy()
    checked = {}
    if sys.platform != "darwin" or not requested:
        return apps, checked
    wanted = set(requested[:32])
    for folder in (Path("/Applications"), Path("/System/Applications")):
        for path in folder.glob("*.app"):
            if str(path) not in wanted or path.stem in apps or path.stem.startswith("."):
                continue
            try:
                if trusted_bundle(path):
                    apps[path.stem] = str(path)
                    checked[str(path)] = True
            except (OSError, RuntimeError, ValueError, TypeError, plistlib.InvalidFileException):
                pass
    for target in wanted:
        checked.setdefault(target, False)
    return apps, checked
