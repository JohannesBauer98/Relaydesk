"""One private agent profile per interactive OS user."""

import json
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from .worker import Api, ApiError, origin

PLATFORM = {"darwin": "macos", "win32": "windows", "linux": "linux"}[sys.platform]
SERVICE = "com.relaydesk.agent"
ACCOUNT = "profile-v1"


def vault():
    # Explicit backends only. Never fall back to a file or third-party plugin.
    if PLATFORM == "macos":
        from keyring.backends.macOS import Keyring
    elif PLATFORM == "windows":
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


@dataclass(frozen=True)
class Profile:
    url: str
    token: str = field(repr=False)
    mode: str = "managed"

    def __post_init__(self):
        if self.mode not in ("managed", "desktop"):
            raise ValueError("Invalid desktop mode.")
        if not self.token or not self.token.isascii() or not self.token.isprintable():
            raise ValueError("Enter the computer token.")

        origin(self.url)
        server = urlsplit(self.url)
        if (
            server.port == 0
            or not self.url.isprintable()
            or any(c.isspace() or c in "\\%" for c in self.url)
        ):
            raise ValueError("Invalid server address.")

    @classmethod
    def load(cls):
        raw = vault().get_password(SERVICE, ACCOUNT)
        return cls(**json.loads(raw)) if raw else None

    def save(self):
        vault().set_password(SERVICE, ACCOUNT, json.dumps(asdict(self)))

    @staticmethod
    def forget():
        vault().delete_password(SERVICE, ACCOUNT)

    def verify(self):
        result = Api(self.url, self.token).post("verify", {"platform": PLATFORM})
        if result != {"verified": True}:
            raise ApiError("Unexpected server response.")

    def run(self, stop, notify):
        from .__main__ import poll_jobs

        opts = SimpleNamespace(
            managed_apps=self.mode == "managed",
            desktop_app=None,
            app=None,
            once=False,
            stop_file=stop,
        )
        if not opts.managed_apps:
            from .discovery import discover

            opts.desktop_app = discover()
            if not opts.desktop_app:
                raise NoDesktopApps()
        return poll_jobs(Api(self.url, self.token), opts, PLATFORM, notify, stop.wait)


class NoDesktopApps(Exception):
    """Automatic discovery found no usable apps."""


class StopSignal(threading.Event):
    """Preserve the CLI emergency stop alongside the local Stop button."""

    def exists(self):
        return self.is_set() or (Path.home() / ".relaydesk-stop").exists()

    def __str__(self):
        return "~/.relaydesk-stop"
