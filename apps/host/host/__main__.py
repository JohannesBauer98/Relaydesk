"""Outbound power broker. The console never supplies provider configuration."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relaydesk_client.api import Api
from relaydesk_client.errors import ApiError, Unauthorized
from relaydesk_diagnostics import event, start

from .providers import build


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


class Target:
    def __init__(self, key, config):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", key):
            raise ValueError("Invalid target key")
        self.machine = build(config)
        actions = config.get("actions", list(self.machine.actions))
        if (
            not isinstance(actions, list)
            or not actions
            or not set(actions) <= set(self.machine.actions)
        ):
            raise ValueError("Expected supported actions")
        identity = {k: v for k, v in config.items() if k != "actions"}
        fingerprint = hashlib.sha256(
            json.dumps(identity, sort_keys=True).encode()
        ).hexdigest()
        self.report = dict(
            key=key,
            provider=config["provider"],
            fingerprint=fingerprint,
            actions=sorted(set(actions)),
            status="unknown",
        )
        self.pending = None
        self.command = None

    def refresh(self, executor, receipts):
        if self.pending and not self.pending.done():
            return
        if self.pending:
            try:
                self.report["status"] = self.pending.result()
                ok = True
            except Exception as exc:
                # Exceptions may contain credentials, paths or private provider output.
                event(
                    "PROVIDER_TIMEOUT"
                    if isinstance(exc, TimeoutError)
                    else "PROVIDER_FAILED",
                    "ERROR",
                    phase="power",
                    provider=self.report["provider"],
                    exc=exc,
                )
                print("Provider operation failed", flush=True)
                self.report["status"] = "unknown"
                ok = False
            if self.command:
                receipts.append(dict(id=self.command, ok=ok))
                self.command = None
        self.pending = executor.submit(self.machine.status)

    def perform(self, action):
        self.machine.perform(action)
        event("PROVIDER_OK", phase="power", provider=self.report["provider"])
        return "transitioning"

    def submit(self, executor, command):
        if self.command or command["action"] not in self.report["actions"]:
            raise ValueError("Invalid command")
        # Never overlap a state read and mutation on the same adapter.
        previous = self.pending
        issued = time.monotonic()

        def apply():
            if previous:
                previous.result()
            if time.monotonic() - issued > 15:
                raise TimeoutError("Stale power command")
            return self.perform(command["action"])

        self.command = command["id"]
        self.report["status"] = "transitioning"
        self.pending = executor.submit(apply)


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    entries = data["targets"]
    if not isinstance(entries, dict) or not 1 <= len(entries) <= 100:
        raise ValueError("Expected 1–100 local targets")
    targets = {key: Target(key, config) for key, config in entries.items()}
    if len({t.report["fingerprint"] for t in targets.values()}) != len(targets):
        raise ValueError("Duplicate target")
    return targets


def poll(api, targets, executor, receipts):
    for target in targets.values():
        target.refresh(executor, receipts)
    commands = api.poll_host([t.report for t in targets.values()], receipts)
    if any(targets[item["target"]].command for item in commands):
        raise ApiError("Power command already pending.")
    receipts.clear()
    for command in commands:
        targets[command["target"]].submit(executor, command)


def main():
    if sys.argv[1:2] == ["diagnostics"]:
        from relaydesk_diagnostics.export import cli

        return cli("host", sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    args = parser.parse_args()
    start("host")
    try:
        if os.name == "posix" and stat.S_IMODE(args.token_file.stat().st_mode) & 0o077:
            parser.error("Use chmod 600 on the token file.")
        token = args.token_file.read_text().strip()
        if not token or not token.isascii() or not token.isprintable():
            parser.error("Invalid host token.")
        api = Api(args.url, token)
        targets = load(args.config)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        event("CONFIG_INVALID", "ERROR")
        parser.error(
            "Check the console origin, token file and local target definitions."
        )
    receipts = []
    with ThreadPoolExecutor(max_workers=12) as executor:
        while True:
            try:
                poll(api, targets, executor, receipts)
            except Unauthorized as error:
                raise SystemExit(str(error)) from None
            except ApiError as error:
                event("RETRY", "WARN", phase="host")
                print(error, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
