"""Read desktop registrations as data, without GTK, a shell or a running session."""

import configparser
import os
import re
import stat
from pathlib import Path


MAX_ENTRY_BYTES = 256 * 1024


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
