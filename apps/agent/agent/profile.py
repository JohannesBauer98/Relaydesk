"""One private agent profile per interactive OS user."""

import json
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from agent.release import VERSION
from agent.runtime.options import ExecutionMode, WorkerOptions
from relaydesk_client.api import Api
from relaydesk_client.transport import origin, valid_token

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
    revision: str = ""

    def __post_init__(self):
        if self.mode not in ("managed", "desktop"):
            raise ValueError("Invalid desktop mode.")
        if not valid_token(self.token):
            raise ValueError("Enter the computer token.")
        origin(self.url)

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
        return Api(self.url, self.token).verify(PLATFORM, VERSION)

    def run(self, stop, notify):
        from .runtime.polling import poll_jobs

        opts = WorkerOptions(ExecutionMode(self.mode), stop, revision=self.revision)
        return poll_jobs(Api(self.url, self.token), opts, PLATFORM, notify, stop.wait)


class StopSignal(threading.Event):
    """Preserve the CLI emergency stop alongside the local Stop button."""

    def exists(self):
        return self.is_set() or (Path.home() / ".relaydesk-stop").exists()

    def __str__(self):
        return "~/.relaydesk-stop"
