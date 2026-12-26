"""Read desktop registrations as data, without GTK, a shell or a running session."""

import configparser
import os
import re
import stat
from pathlib import Path


MAX_ENTRY_BYTES = 256 * 1024

# Some distributions only mark these desktop apps as Utility. Require both
# identities in addition to the normal trust checks. A display name, an icon
# or another binary with the same basename is insufficient.
_UTILITIES = {
    "galculator.desktop": "usr/bin/galculator",
    "gucharmap.desktop": "usr/bin/gucharmap",
    "xfce4-about.desktop": "usr/bin/xfce4-about",
}

_APP_CATEGORIES = {
    "Office", "Graphics", "AudioVideo", "Audio", "Video", "Science", "Math",
    "Photography", "Publishing", "WordProcessor", "Spreadsheet", "Presentation",
    "Email", "Maps", "Education", "Game", "TextEditor", "Calculator",
    "WebBrowser", "Calendar", "Viewer", "Clock", "Dictionary", "Chart",
    "FlowChart", "ContactManagement", "ProjectManagement",
}


def restriction(item, program, categories):
    """Specific denials take precedence over every supported category."""
    if categories & {"Settings", "DesktopSettings", "HardwareSettings"}:
        return "Settings panel"
    if (
        item.getboolean("Terminal", False)
        or categories & {"TerminalEmulator", "Shell", "ConsoleOnly"}
        or program == "xfce4-appfinder"
    ):
        return "Can run commands"
    if categories & {"FileTools", "FileManager", "Filesystem"}:
        return "File management"
    if program in {"xfce4-screenshooter", "gnome-screenshot", "spectacle", "flameshot"}:
        return "Can capture other apps"
    if program == "exo-open":
        return "Opens a default app"
    if "RemoteAccess" in categories:
        return "Remote access tool"
    if categories & {"System", "Security"}:
        return "System tool"
    if categories & {"Development", "IDE", "Debugger"}:
        return "Developer tool"
    return None


def supported_category(categories, identifier, relative_path):
    return bool(categories & _APP_CATEGORIES) or (
        "Utility" in categories and _UTILITIES.get(identifier) == str(relative_path)
    )


def extra_directories(root):
    """Additional sources for local display only. Never use these to grant access."""
    home = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not home.is_absolute():
        home = Path.home() / ".local/share"
    yield home / "applications"
    for value in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if Path(value).is_absolute():
            yield Path(value) / "applications"
    yield home / "flatpak/exports/share/applications"
    yield root / "var/lib/flatpak/exports/share/applications"
    yield root / "var/lib/snapd/desktop/applications"


def desktop_files(directory):
    # Subdirectories form part of the desktop file ID. Never follow directory links.
    for base, folders, files in os.walk(directory):
        folders.sort()
        for filename in sorted(files):
            if filename.endswith(".desktop"):
                path = Path(base) / filename
                yield "-".join(path.relative_to(directory).parts), path


def read_entry(desktop):
    # Flatpak exports links to desktop files. Read only bounded, regular metadata,
    # including when a file is replaced during enumeration.
    path = desktop.resolve(strict=True)
    if path.suffix != ".desktop" or not path.is_file():
        return None
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            return None
        raw = source.read(MAX_ENTRY_BYTES + 1)
    if len(raw) > MAX_ENTRY_BYTES:
        return None
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read_string(raw.decode("utf-8"))
    item = config["Desktop Entry"]
    if (
        item.get("Type") != "Application"
        or item.getboolean("Hidden", False)
        or item.getboolean("NoDisplay", False)
        or not (item.get("Exec") or item.getboolean("DBusActivatable", False))
        or not item.get("Name")
        or len(item["Name"]) > 255
        or not item["Name"].isprintable()
    ):
        return None
    return item


def display_details(item, identifier):
    details = {}
    if identifier.isprintable() and len(identifier) <= 255:
        details["desktop_id"] = identifier
    # Request a theme icon by name only. Never read arbitrary icon paths or URLs.
    icon = item.get("Icon", "")
    if re.fullmatch(r"[a-zA-Z0-9_+-][a-zA-Z0-9._+-]{0,254}", icon):
        details["icon"] = icon
    return details
