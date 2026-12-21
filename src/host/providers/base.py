"""One local, operator-approved target per adapter. No server-provided arguments."""

import json
import os
import re
import ssl
import subprocess
import uuid
from http.client import HTTPSConnection


def field(config, name, pattern=r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}"):
    value = config.get(name)
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"Invalid target field: {name}")
    return value


def run(*args, **extra_env):
    return (
        subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=20,
            env=dict(
                os.environ,
                LC_ALL="C",
                AWS_PAGER="",
                AWS_CLI_AUTO_PROMPT="off",
                **extra_env,
            ),
        )
        .stdout.decode("utf8")
        .strip()
    )


class Machine:
    actions = ("start", "resume", "suspend", "shutdown")

    def status(self):
        raise NotImplementedError

    def _perform(self, action):
        raise NotImplementedError

    def perform(self, action):
        if action not in self.actions:
            raise ValueError("Unsupported power action")
        expected = {
            "start": "off",
            "resume": "suspended",
            "suspend": "running",
            "shutdown": "running",
        }
        if action != "wake" and self.status() != expected[action]:
            raise RuntimeError("Target state changed")
        self._perform(action)


class LocalVM(Machine):
    fields = {"uuid"}

    def __init__(self, config):
        self.vm = str(uuid.UUID(field(config, "uuid")))


class Remote(Machine):
    port: int

    def __init__(self, config):
        self.host = field(config, "host")
        self.ca = config.get("ca_file")

    def _request(self, method, path, headers, body=None):
        # No redirects, proxies, or insecure fallback for management credentials.
        conn = HTTPSConnection(
            self.host,
            self.port,
            timeout=8,
            context=ssl.create_default_context(cafile=self.ca),
        )
        try:
            if body is None:
                conn.request(method, path, headers=headers)
            else:
                conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            if response.status // 100 != 2:
                raise RuntimeError(f"Provider returned HTTP {response.status}")
            data = response.read(1048576)
            return json.loads(data) if data else None
        finally:
            conn.close()
