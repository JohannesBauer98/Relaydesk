"""Run only inside a disposable Linux session with an empty Secret Service."""

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

VERSION = (Path(__file__).resolve().parents[4] / "VERSION").read_text().strip()


class Console(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["Authorization"] == "Bearer fixture-token"
        assert data["platform"] == "linux"
        assert data["agent_version"] == VERSION
        if self.path == "/api/agent/verify":
            response = {"verified": True, "compatible": True, "server_version": VERSION}
        else:
            assert self.path == "/api/agent/claim" and data["mode"] == "managed"
            assert data["allowed_apps"] == {"paths": []}
            assert "desktop_apps" not in data
            response = {"job": None}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())


def main(executable):
    def run(action, data=None):
        output = subprocess.check_output(
            [executable, action], input=json.dumps(data) + "\n", text=True, timeout=15
        )
        assert "fixture-token" not in output
        return json.loads(output)

    def cli(*args):
        output = subprocess.check_output(
            [sys.executable, "-m", "agent", "profile", *args],
            stdin=subprocess.DEVNULL, text=True, timeout=15,
        )
        assert "fixture-token" not in output
        return output

    with HTTPServer(("127.0.0.1", 0), Console) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        assert run("load")["profile"] is None
        profile = {
            "mode": "managed",
            "url": f"http://127.0.0.1:{server.server_port}",
        }
        assert run("verify", dict(profile, token="fixture-token"))["profile"] == profile
        assert run("load")["profile"] == profile
        # Cross the real OS store boundary in both directions without passing a token.
        assert profile["url"] in cli("load")
        assert "Verified and saved" in cli("verify", "--url", profile["url"])
        assert run("load")["profile"] == profile
        assert "checks" in run("checks")
        listing = run("apps", {"revision": run("load")["revision"]})
        assert all(not app["allowed"] for app in listing["apps"])
        with subprocess.Popen(
            [executable, "start", "managed", run("load")["revision"]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as child:
            try:
                assert json.loads(child.stdout.readline())["status"] == "Connecting"
                assert json.loads(child.stdout.readline())["status"].startswith(
                    "Connected"
                )
            finally:
                child.stdin.close()
                child.wait(timeout=10)
            assert child.returncode == 0
        cli("forget")
        assert run("load")["profile"] is None
        server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
