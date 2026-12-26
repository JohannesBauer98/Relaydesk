import argparse
import os
import sys
from pathlib import Path

from relaydesk_client.api import Api
from relaydesk_client.transport import token_from_file, valid_token

from agent.permissions.user import standard_user
from agent.runtime import polling
from agent.runtime.options import ExecutionMode, WorkerOptions


def read_token(parser, token_file):
    token = os.environ.pop("RELAYDESK_AGENT_TOKEN", "").strip()
    if token_file:
        try:
            token = token_from_file(token_file)
        except ValueError as exc:
            parser.error(str(exc))
        except OSError:
            parser.error("Cannot read the UTF-8 token file.")
    return token


def show_unavailable(entries):
    for entry in entries:
        print("[unavailable]", entry["name"], "—", entry["reason"])


def profile_command(args, on_start):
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
    change = parser.add_mutually_exclusive_group()
    change.add_argument(
        "--allow", metavar="PATH", help="Allow a supported app with profile apps"
    )
    change.add_argument(
        "--deny", metavar="PATH", help="Revoke an app with profile apps"
    )
    opts = parser.parse_args(args)
    if on_start:
        on_start("agent", opts.command)
    if opts.command != "apps" and (opts.allow is not None or opts.deny is not None):
        parser.error("--allow and --deny apply only to profile apps.")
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
                    "Saving Full desktop access clears app approvals. Runs share full-screen screenshots with the server and OpenAI."
                )
    else:
        if opts.url is not None or opts.token_file is not None:
            parser.error("--url and --token-file apply only to profile verify.")
        os.environ.pop("RELAYDESK_AGENT_TOKEN", None)

    if opts.command == "apps":
        request = {}
        if opts.allow is not None or opts.deny is not None:
            request = {
                "path": opts.allow if opts.allow is not None else opts.deny,
                "allow": opts.allow is not None,
            }

    failed_checks = False

    def display(status, **fields):
        nonlocal failed_checks
        print(status, flush=True)
        for path in fields.get("allowed", []):
            print("[x]", path)
        for app in fields.get("apps", []):
            print("[x]" if app["allowed"] else "[ ]", app["name"], "=", app["path"])
        show_unavailable(fields.get("unavailable", []))
        if fields.get("profile"):
            print(fields["profile"]["url"])
            print("Desktop mode:", fields["profile"]["mode"])
        for name, ready in fields.get("checks", {}).items():
            print(f"{name}: {'ready' if ready else 'unavailable'}")
            if not ready and (hint := fields.get("guidance", {}).get(name)):
                print(f"  {hint}", file=sys.stderr)
            failed_checks |= not ready

    return bridge.execute(opts.command, display, request=request) or int(failed_checks)


def main(*, on_start=None):
    if sys.argv[1:2] == ["profile"]:
        return profile_command(sys.argv[2:], on_start)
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
        help="Report only locally allowed apps for restricted desktop jobs.",
    )
    parser.add_argument(
        "--allow-app",
        action="append",
        default=[],
        metavar="PATH",
        help="Allow a discovered path for this managed session. Repeat per app.",
    )
    opts = parser.parse_args()
    if on_start:
        on_start("agent")
    if opts.allow_app and (
        opts.mode is not ExecutionMode.MANAGED_APPS or opts.list_desktop_apps
    ):
        parser.error("--allow-app requires --managed-apps polling.")
    if opts.list_desktop_apps:
        from agent.discovery import LocalCatalog

        if opts.app or opts.desktop_app:
            parser.error(
                "List installed applications separately from explicit targets."
            )
        catalog = LocalCatalog(managed=opts.mode is ExecutionMode.MANAGED_APPS)
        apps = catalog.apps
        if not apps:
            show_unavailable(catalog.unavailable)
            parser.error(
                "No supported desktop applications found. See apps/agent/README.md."
            )
        print("Desktop apps: " + ", ".join(sorted(apps)), flush=True)
        for label, path in apps.items():
            print(f"{label} = {path}")
        show_unavailable(catalog.unavailable)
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
    config = WorkerOptions(
        mode,
        opts.stop_file,
        opts.once,
        opts.app,
        local_apps,
        allowed_paths=tuple(opts.allow_app),
    )
    token = read_token(parser, opts.token_file)
    if not valid_token(token):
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
