import random
import sys
import time
from pathlib import Path

from agent.desktop import AppMissing, Locked, driver_for
from agent.runtime.options import ExecutionMode, WorkerOptions
from agent.runtime.worker import handle
from relaydesk_client.errors import ApiError, Unauthorized


def readiness(opts: WorkerOptions, apps=None):
    """Read local metadata only. Never send titles, errors or session details."""
    try:
        if opts.mode is ExecutionMode.FULL_DESKTOP:
            driver_for("").check_apps(())
            return "ready"
        if opts.mode in (ExecutionMode.MANAGED_APPS, ExecutionMode.LOCAL_APPS):
            if not apps:
                return "app_missing"
            # Workspace starts with a local launcher, before any app has focus.
            driver_for("").check_apps(apps.values())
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


def poll_jobs(api, opts, platform, notify=lambda status: None, wait=None):
    """Use the same claim, readiness and lease logic for CLI and desktop apps."""
    poll = {"platform": platform, "mode": "desktop"}
    apps = dict(opts.local_apps)
    if any(Path(target).is_absolute() for target in apps.values()):
        poll["path_filter"] = True
    if opts.mode is ExecutionMode.MANAGED_APPS:
        from agent.discovery import discover

        inventory = discover(managed=True)
        apps = inventory
        poll.update(mode="managed", desktop_apps={"paths": sorted(inventory.values())})
        if platform == "macos":
            from agent.discovery import manual_bundles

            poll["checked_apps"] = {}
    print(
        f"Polling for {platform}/{poll['mode']}. Stop via Ctrl+C or create {opts.stop_file}.",
        flush=True,
    )
    failures = 0
    while not opts.stop_file.exists():
        try:
            ready = readiness(opts, apps)
            if opts.mode is ExecutionMode.MANAGED_APPS:
                poll["desktop_readiness"] = ready
            response = api.claim({**poll, "readiness": ready})
            failures = 0
            job = response["job"]
            if job:
                notify("Running a job")
                if "checked_apps" in poll:
                    # Re-check manual targets at the dispatch boundary. Only use
                    # paths previously matched on this machine, never job input.
                    apps, poll["checked_apps"] = manual_bundles(
                        inventory, list(poll["checked_apps"])
                    )
                status = handle(api, opts, job, apps)
                if opts.once:
                    return status
                continue
            notify(
                {
                    "ready": "Connected · Waiting for work",
                    "locked": "Connected · Unlock the desktop",
                    "app_missing": "Connected · Check installed apps",
                    "unavailable": "Connected · Check desktop permissions",
                }[ready]
            )
            if "checked_apps" in poll:
                requested = response.get("manual_apps", [])
                apps, poll["checked_apps"] = manual_bundles(inventory, requested)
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
