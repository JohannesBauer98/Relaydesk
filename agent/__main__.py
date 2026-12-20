import argparse
import os
import stat
import sys
import time
from copy import copy
from pathlib import Path

from .desktop import AppMissing, Locked, driver_for
from .worker import Api, ApiError, Unauthorized, handle


def readiness(opts):
    """Read local metadata only. Never send titles, errors or session details."""
    try:
        if opts.mode == "browser":
            from playwright.sync_api import sync_playwright

            if (
                not opts.headless
                and sys.platform == "linux"
                and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
            ):
                return "unavailable"
            return "ready" if callable(sync_playwright) else "unavailable"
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
        "--mode", choices=["desktop", "browser"], help=argparse.SUPPRESS
    )
    parser.add_argument("--headless", action="store_true")
    parser.add_argument(
        "--reject-optional-cookies",
        action="store_true",
        help="Google skill only: choose a visible Reject all on a Google consent prompt",
    )
    parser.add_argument(
        "--start-url", help="Initial HTTPS URL for computer skills in browser mode"
    )
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        help="Additional exact HTTPS hostname",
    )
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
        help="Run browser jobs and share supported app paths for restricted desktop jobs.",
    )
    opts = parser.parse_args()
    if opts.managed_apps:
        if opts.desktop or opts.desktop_app or opts.app or opts.mode == "desktop":
            parser.error("Use --managed-apps without other desktop options.")
        if not opts.start_url and not opts.list_desktop_apps:
            parser.error("Set an approved HTTPS --start-url for browser jobs.")
    if opts.desktop or opts.list_desktop_apps:
        from .catalog import discover

        if (
            opts.app
            or opts.desktop_app
            or opts.mode == "browser"
            or opts.start_url
            or opts.headless
        ):
            parser.error(
                "Use --desktop separately from browser or explicit app options."
            )
        opts.desktop_app = discover(managed=opts.managed_apps)
        if not opts.desktop_app:
            parser.error(
                "No supported desktop applications found. See agent/README.md."
            )
        print("Desktop apps: " + ", ".join(sorted(opts.desktop_app)), flush=True)
        if opts.list_desktop_apps:
            for label, path in opts.desktop_app.items():
                print(f"{label} = {path}")
            return 0
        opts.mode = "desktop"
    elif opts.desktop_app:
        from .workspace import approved_apps

        if opts.app or opts.mode == "browser" or opts.start_url or opts.headless:
            parser.error(
                "Use --desktop-app separately from browser and single-window options."
            )
        try:
            opts.desktop_app = approved_apps(opts.desktop_app)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
        opts.mode = "desktop"
    if opts.mode is None:
        opts.mode = "desktop" if opts.app else "browser"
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
    if (
        opts.mode == "desktop"
        and not opts.desktop_app
        and (not opts.app or platform == "linux")
    ):
        parser.error("Desktop mode requires --app on macOS or Windows.")
    try:
        api = Api(opts.url, token)
    except ValueError:
        parser.error("Use an HTTPS console origin or HTTP on loopback only.")
    poll = {"platform": platform, "mode": opts.mode}
    if opts.desktop_app and any(
        Path(target).is_absolute() for target in opts.desktop_app.values()
    ):
        poll["path_filter"] = True
    if opts.managed_apps:
        from .catalog import discover

        desktop = copy(opts)
        desktop.mode = "desktop"
        catalog = discover(managed=True)
        desktop.desktop_app = catalog
        poll.update(mode="managed", desktop_apps={"paths": sorted(catalog.values())})
        if platform == "macos":
            from .catalog import manual_bundles

            poll["checked_apps"] = {}
    print(
        f"Polling for {platform}/{poll['mode']}. Stop via Ctrl+C or create {opts.stop_file}.",
        flush=True,
    )
    while not opts.stop_file.exists():
        try:
            if opts.managed_apps:
                poll["desktop_readiness"] = (
                    readiness(desktop) if desktop.desktop_app else "app_missing"
                )
            response = api.post("claim", {**poll, "readiness": readiness(opts)})
            job = response["job"]
            if job:
                # A managed worker never opens the unrestricted desktop.
                native = opts.managed_apps and job.get("app_paths") is not None
                if native and "checked_apps" in poll:
                    # Re-check manual targets at the dispatch boundary. Only use
                    # paths previously matched on this machine, never job input.
                    desktop.desktop_app, poll["checked_apps"] = manual_bundles(
                        catalog, list(poll["checked_apps"])
                    )
                status = handle(api, desktop if native else opts, job)
                if opts.once:
                    return status
                continue
            if "checked_apps" in poll:
                requested = response.get("manual_apps", [])
                desktop.desktop_app, poll["checked_apps"] = manual_bundles(catalog, requested)
        except Unauthorized as ex:
            print(
                ex,
                "Check registration, platform, token and enabled status.",
                file=sys.stderr,
            )
            return 1
        except ApiError as ex:
            print(ex, file=sys.stderr)
            if opts.once:
                return 1
        time.sleep(3)
    print("Local stop file present. Remove it manually before restarting.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
