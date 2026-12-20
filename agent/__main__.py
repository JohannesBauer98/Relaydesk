import argparse
import os
import random
import stat
import sys
import time
from pathlib import Path

from .desktop import AppMissing, Locked, driver_for
from .worker import Api, ApiError, Unauthorized, handle


def readiness(opts):
    """Read local metadata only. Never send titles, errors or session details."""
    try:
        if opts.desktop_app:
            # Workspace starts with a local launcher, before any app has focus.
            driver_for("").check_apps(opts.desktop_app.values())
            return "ready"
        window = driver_for(opts.app).current()
        return "ready" if window.width > 0 and window.height > 0 else "app_missing"
    except Locked:
        return "locked"
    except AppMissing:
        return "app_missing"
    except Exception:  # noqa: BLE001 - platform-specific native errors
        # Native APIs can be temporarily unavailable while a VM resumes.
        return "unavailable"


def main():
    parser = argparse.ArgumentParser(
        description="Poll Relaydesk for one registered machine."
    )
    parser.add_argument(
        "--url", default=os.environ.get("RELAYDESK_URL", "http://127.0.0.1:8787")
    )
    parser.add_argument("--token-file", type=Path)
    parser.add_argument(
        "--app", help="Foreground macOS bundle ID or Windows executable name"
    )
    parser.add_argument(
        "--once", action="store_true", help="Exit after handling one job"
    )
    parser.add_argument(
        "--stop-file", type=Path, default=Path.home() / ".relaydesk-stop"
    )
    parser.add_argument(
        "--desktop-app",
        action="append",
        metavar="NAME=TARGET",
        help="Approve a desktop app locally. Repeat for each allowed app.",
    )
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="Discover supported installed desktop apps.",
    )
    parser.add_argument(
        "--list-desktop-apps",
        action="store_true",
        help="List detected desktop apps locally and exit.",
    )
    parser.add_argument(
        "--managed-apps", action="store_true",
        help="Share supported app paths for restricted desktop jobs.",
    )
    opts = parser.parse_args()
    if opts.managed_apps:
        if opts.desktop or opts.desktop_app or opts.app:
            parser.error("Use --managed-apps without other desktop options.")
    if opts.desktop or opts.list_desktop_apps:
        from .catalog import discover

        if opts.app or opts.desktop_app:
            parser.error("Use --desktop separately from explicit app options.")
        opts.desktop_app = discover()
        if not opts.desktop_app:
            parser.error(
                "No supported desktop applications found. See agent/README.md."
            )
        print("Desktop apps: " + ", ".join(sorted(opts.desktop_app)), flush=True)
        if opts.list_desktop_apps:
            for label, path in opts.desktop_app.items():
                print(f"{label} = {path}")
            return 0
    elif opts.desktop_app:
        from .workspace import approved_apps

        if opts.app:
            parser.error("Use --desktop-app separately from --app.")
        try:
            opts.desktop_app = approved_apps(opts.desktop_app)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    elif not opts.app and not opts.managed_apps:
        parser.error("Choose --managed-apps, --desktop, --desktop-app or --app.")
    token = os.environ.pop("RELAYDESK_AGENT_TOKEN", "").strip()
    if opts.token_file:
        if os.name == "posix" and stat.S_IMODE(opts.token_file.stat().st_mode) & 0o077:
            parser.error("Use chmod 600 on the token file.")
        token = opts.token_file.read_text().strip()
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
    return poll_jobs(api, opts, platform)


def poll_jobs(api, opts, platform, notify=lambda status: None, wait=None):
    """Use the same claim, readiness and lease logic for CLI and desktop apps."""
    poll = {"platform": platform, "mode": "desktop"}
    if opts.desktop_app and any(
        Path(target).is_absolute() for target in opts.desktop_app.values()
    ):
        poll["path_filter"] = True
    if opts.managed_apps:
        from .catalog import discover

        catalog = discover()
        opts.desktop_app = catalog
        poll.update(mode="managed", desktop_apps={"paths": sorted(catalog.values())})
        if platform == "macos":
            from .catalog import manual_bundles

            poll["checked_apps"] = {}
    print(
        f"Polling for {platform}/{poll['mode']}. Stop via Ctrl+C or create {opts.stop_file}.",
        flush=True,
    )
    failures = 0
    while not opts.stop_file.exists():
        try:
            ready = readiness(opts) if not opts.managed_apps or opts.desktop_app else "app_missing"
            if opts.managed_apps:
                poll["desktop_readiness"] = ready
            response = api.post("claim", {**poll, "readiness": ready})
            failures = 0
            job = response["job"]
            if job:
                notify("Running a job")
                if "checked_apps" in poll:
                    # Re-check manual targets at the dispatch boundary. Only use
                    # paths previously matched on this machine, never job input.
                    opts.desktop_app, poll["checked_apps"] = manual_bundles(
                        catalog, list(poll["checked_apps"])
                    )
                status = handle(api, opts, job)
                if opts.once:
                    return status
                continue
            notify({
                "ready": "Connected · Waiting for work",
                "locked": "Connected · Unlock the desktop",
                "app_missing": "Connected · Check installed apps",
                "unavailable": "Connected · Check desktop permissions",
            }[ready])
            if "checked_apps" in poll:
                requested = response.get("manual_apps", [])
                opts.desktop_app, poll["checked_apps"] = manual_bundles(catalog, requested)
        except Unauthorized as ex:
            print(
                ex,
                "Check registration, platform, token and enabled status.",
                file=sys.stderr,
            )
            return 1
        except ApiError as ex:
            failures = min(failures + 1, 5)
            notify("Console unavailable · Retrying")
            print(ex, file=sys.stderr)
            if opts.once:
                return 1
        # Stagger reconnects after outages and keep a local stop interruptible.
        delay = random.uniform(3, min(60, 3 * 2**failures)) if failures else 3
        (wait or time.sleep)(delay)
    if wait is None:
        print("Local stop file present. Remove it manually before restarting.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
