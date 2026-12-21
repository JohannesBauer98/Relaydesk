"""Exercise the API across the actual Compose network. Only run via make integration."""

import json
import os
import subprocess
from http.cookiejar import CookieJar
from pathlib import Path
from urllib import error, request

URL = os.environ["TEST_URL"]
PROJECT = os.environ["TEST_PROJECT"]
assert PROJECT.startswith("relaydesk-test-") and URL.startswith("http://127.0.0.1:")
PWD = (
    (Path(os.environ["RELAYDESK_CONFIG"]) / "app.env")
    .read_text()
    .split("BOOTSTRAP_PASSWORD=")[1]
    .strip()
)
AUTH = {"X-Relaydesk": "1"}


class Client:
    def __init__(self, username=None):
        self.opener = request.build_opener(request.HTTPCookieProcessor(CookieJar()))
        if username:
            self.call("login", {"username": username, "password": PWD})

    def call(self, path, data=None, expected=200, headers=AUTH, method=None):
        body = (
            data
            if isinstance(data, bytes)
            else json.dumps(data).encode()
            if data is not None
            else None
        )
        req = request.Request(
            URL + "/api/" + path,
            data=body,
            headers={"Content-Type": "application/json", **headers},
            method=method,
        )
        try:
            resp = self.opener.open(req, timeout=10)
        except error.HTTPError as ex:
            resp = ex
        with resp:
            assert resp.status == expected, (path, resp.status, expected)
            return json.load(resp)


def sql(statement):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-p",
            PROJECT,
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-At",
            "-U",
            "relaydesk",
            "-c",
            statement,
        ],
        text=True,
    ).strip()


def skill_file(sid, command="cat"):
    return subprocess.check_output(
        [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-p",
            PROJECT,
            "exec",
            "-T",
            "app",
            command,
            f"/app/skills/skill-{sid}/SKILL.md",
        ],
        text=True,
    )
