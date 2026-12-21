"""XDG login registration for the adjacent GTK launcher."""
import os
import re
import tempfile
from pathlib import Path

LAUNCHER = Path(__file__).resolve().with_name("relaydesk-agent")


_HEADER = "[Desktop Entry]\n# Managed by Relaydesk Agent\nType=Application\nName=Relaydesk Agent\n"


def _entry() -> Path:
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = Path.home() / ".config"
    return config / "autostart" / "relaydesk-agent.desktop"


def _contents() -> str:
    exe = str(LAUNCHER)
    if not os.path.isabs(exe) or not exe.isprintable() or "%" in exe or "=" in exe:
        raise RuntimeError("Install the app in a supported location.")
    # Desktop Entry Exec has two escaping layers: argument quoting, then string.
    escaped = re.sub(r'(["`$\\])', r"\\\1", exe).replace("\\", "\\\\")
    return _HEADER + f'Exec="{escaped}"\n'


def _existing(path: Path) -> str:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise RuntimeError("Unexpected Linux autostart entry.")
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    if not content.startswith(_HEADER):
        raise RuntimeError("The Linux autostart entry belongs to another application.")
    return content


def autostart_enabled() -> bool:
    try:
        current = _existing(_entry())
        return bool(current and current == _contents())
    except (OSError, UnicodeError) as exc:
        raise RuntimeError("Cannot read Linux autostart settings.") from exc


def set_autostart(enabled: bool) -> None:
    path = _entry()
    try:
        existing = _existing(path)
        if not enabled:
            if existing:
                path.unlink()
            return
        contents = _contents()
        if existing == contents:
            return
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        )
        temporary = Path(temp.name)
        try:
            with temp:
                temp.write(contents)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, UnicodeError) as exc:
        raise RuntimeError("Cannot update Linux autostart settings.") from exc
