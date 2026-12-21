import argparse
import os
import stat
import sys
from pathlib import Path

from agent.permissions.user import standard_user
from agent.runtime import polling
from agent.runtime.options import ExecutionMode, WorkerOptions
from relaydesk_client.api import Api


def read_token(parser, token_file):
    token = os.environ.pop("RELAYDESK_AGENT_TOKEN", "").strip()
    if token_file:
        try:
            if os.name == "posix" and stat.S_IMODE(token_file.stat().st_mode) & 0o077:
                parser.error("Use chmod 600 on the token file.")
            token = token_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            parser.error("Cannot read the UTF-8 token file.")
    return token


def profile_command(args):
    """Expose the desktop helper operations without requiring a graphical session."""
    from agent import bridge

    parser = argparse.ArgumentParser(
        prog="python -m agent profile",
        description="Manage the same local profile as the native apps.",
        allow_abbrev=False,
    )
    parser.add_argument("command", choices=bridge.COMMANDS)
    parser.add_argument("--url", help="Console origin for verify")
    parser.add_argument("--token-file", type=Path, help="Private token file for verify")
    parser.add_argument(
        "--mode",
        choices=("managed", "desktop"),
        help="Save a desktop mode with verify. Desktop shares full-screen screenshots and clears managed approvals.",
    )
    opts = parser.parse_args(args)
    if opts.mode and opts.command != "verify":
        parser.error("--mode applies only to profile verify.")
    request = None
    if opts.command == "verify":
        if not opts.url:
            parser.error("Provide the console origin with --url.")
        token = read_token(parser, opts.token_file)
        if opts.token_file and not token:
            parser.error("The token file is empty.")
        request = {"url": opts.url, "token": token}
        if opts.mode:
            request["mode"] = opts.mode
            if opts.mode == "desktop":
                print(
                    "Desktop apps shares full-screen screenshots and clears managed approvals on connection."
                )
    else:
        if opts.url is not None or opts.token_file is not None:
            parser.error("--url and --token-file apply only to profile verify.")
        os.environ.pop("RELAYDESK_AGENT_TOKEN", None)

    failed_checks = False

    def display(status, **fields):
        nonlocal failed_checks
        print(status, flush=True)
        if fields.get("profile"):
            print(fields["profile"]["url"])
            print("Desktop mode:", fields["profile"]["mode"])
        for name, ready in fields.get("checks", {}).items():
            print(f"{name}: {'ready' if ready else 'unavailable'}")
            if not ready and (hint := fields.get("guidance", {}).get(name)):
                print(f"  {hint}", file=sys.stderr)
            failed_checks |= not ready

    return bridge.execute(opts.command, display, request=request) or int(failed_checks)


def main():
    if sys.argv[1:2] == ["profile"]:
        return profile_command(sys.argv[2:])
    parser = argparse.ArgumentParser(
        description="Poll Relaydesk for one registered machine.",
        epilog="For shared desktop settings and diagnostics, run python -m agent profile --help.",
    )
    parser.add_argument(
        "--url", default=os.environ.get("RELAYDESK_URL", "http://127.0.0.1:8787")
    )
    parser.add_argument("--token-file", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--app", help="Foreground macOS bundle ID or Windows executable name"
    )
    parser.add_argument(
        "--once", action="store_true", help="Exit after handling one job"
    )
    parser.add_argument(
        "--stop-file", type=Path, default=Path.home() / ".relaydesk-stop"
    )
    modes.add_argument(
        "--desktop-app",
        action="append",
        metavar="NAME=TARGET",
        help="Approve a desktop app locally. Repeat for each allowed app.",
    )
    modes.add_argument(
        "--desktop",
        dest="mode",
        action="store_const",
        const=ExecutionMode.FULL_DESKTOP,
        help="Control the full desktop directly. Use an isolated session.",
    )
    parser.add_argument(
        "--list-desktop-apps",
        action="store_true",
        help="List detected desktop apps locally and exit.",
    )
    modes.add_argument(
        "--managed-apps",
        dest="mode",
        action="store_const",
        const=ExecutionMode.MANAGED_APPS,
        help="Share supported app paths for restricted desktop jobs.",
    )
    opts = parser.parse_args()
    if opts.list_desktop_apps:
        from agent.discovery import discover

        if opts.app or opts.desktop_app:
            parser.error(
                "List installed applications separately from explicit targets."
            )
        apps = discover(managed=opts.mode is ExecutionMode.MANAGED_APPS)
        if not apps:
            parser.error(
                "No supported desktop applications found. See src/agent/README.md."
            )
        print("Desktop apps: " + ", ".join(sorted(apps)), flush=True)
        for label, path in apps.items():
            print(f"{label} = {path}")
        return 0

    mode = opts.mode
    local_apps = ()
    if opts.desktop_app:
        from agent.workspace import approved_apps

        mode = ExecutionMode.LOCAL_APPS
        try:
            local_apps = tuple(approved_apps(opts.desktop_app).items())
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    elif opts.app:
        mode = ExecutionMode.SINGLE_APP
    elif mode is None:
        parser.error("Choose --managed-apps, --desktop, --desktop-app or --app.")
    config = WorkerOptions(mode, opts.stop_file, opts.once, opts.app, local_apps)
    token = read_token(parser, opts.token_file)
    if not token or not token.isascii() or not token.isprintable():
        parser.error("Set RELAYDESK_AGENT_TOKEN or use --token-file.")
    platform = {"darwin": "macos", "win32": "windows", "linux": "linux"}.get(
        sys.platform
    )
    if not platform:
        parser.error("Unsupported platform.")
    if opts.app and platform == "linux":
        parser.error("Use --desktop or --desktop-app on Linux.")
    try:
        api = Api(opts.url, token)
    except ValueError:
        parser.error("Use an HTTPS console origin or HTTP on loopback only.")
    if not standard_user():
        print("Run as a standard user", file=sys.stderr)
        return 1
    return polling.poll_jobs(api, config, platform)
