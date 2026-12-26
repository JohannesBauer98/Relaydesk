import random
import sys
import time
from pathlib import Path

from relaydesk_client.errors import ApiError, Unauthorized
from relaydesk_diagnostics import event, interrupted

from agent.access import allowed, reconcile
from agent.desktop import AppMissing, Locked, driver_for
from agent.release import VERSION
from agent.runtime.options import ExecutionMode, WorkerOptions
from agent.runtime.worker import handle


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
    poll = {"approval_pause": True, "agent_version": VERSION, "platform": platform, "mode": "desktop"}
    if opts.mode is ExecutionMode.FULL_DESKTOP:
        poll["mode"] = "full"
    apps = dict(opts.local_apps)
    if any(Path(target).is_absolute() for target in apps.values()):
        poll["path_filter"] = True
    if opts.mode is ExecutionMode.MANAGED_APPS:
        from agent.discovery import MAX_APPS, discover

        inventory = discover(managed=True)
        if len(set(opts.allowed_paths)) > MAX_APPS:
            print(f"Allow at most {MAX_APPS} desktop apps.", file=sys.stderr)
            return 1
        if set(opts.allowed_paths).difference(inventory.values()):
            print(
                "Use exact supported paths from --managed-apps --list-desktop-apps.",
                file=sys.stderr,
            )
            return 1
        reconcile(opts.revision, inventory)
        poll["mode"] = "managed"
    print(
        f"Polling for {platform}/{poll['mode']}. Stop via Ctrl+C or create {opts.stop_file}.",
        flush=True,
    )
    if interrupted():
        event("INTERRUPTED", "WARN", phase="poll")
    previous = None
    connected = False
    event("STARTED", phase="poll", mode=poll["mode"])
    stagger = True
    failures = 0
    while not opts.stop_file.exists():
        try:
            if opts.mode is ExecutionMode.MANAGED_APPS:
                selected = (
                    allowed(opts.revision) if opts.revision else opts.allowed_paths
                )
                apps = {
                    name: path for name, path in inventory.items() if path in selected
                }
                poll["allowed_apps"] = {"paths": sorted(apps.values())}
            ready = readiness(opts, apps)
            if opts.mode is ExecutionMode.MANAGED_APPS:
                poll["desktop_readiness"] = ready
            if ready != previous:
                event(
                    {
                        "ready": "READY",
                        "locked": "LOCKED",
                        "app_missing": "APP_MISSING",
                    }.get(ready, "PERMISSION_MISSING"),
                    "INFO" if ready == "ready" else "WARN",
                )
            previous = ready
            response = api.claim({**poll, "readiness": ready})
            if failures or not connected:
                event("CONNECTED")
            connected = True
            failures = 0
            if response.get("incompatible") is True:
                event("VERSION_MISMATCH", "ERROR")
                message = (
                    "Incompatible agent version. Install the agent from this console."
                )
                notify(message)
                print(message, file=sys.stderr)
                return 1
            job = response["job"]
            if job:
                notify("Running a job")
                if opts.mode is ExecutionMode.MANAGED_APPS:
                    # Revalidate installations at dispatch. Never trust a path from a job.
                    inventory = discover(managed=True)
                    reconcile(opts.revision, inventory)
                    offered = set(apps.values())
                    apps = {k: v for k, v in inventory.items() if v in offered}
                status = handle(api, opts, job, apps, notify)
                if opts.once:
                    return status
                continue
            notify(
                {
                    "ready": "Connected · Waiting for work",
                    "locked": "Connected · Unlock the desktop",
                    "app_missing": "Connected · Allow apps in App access"
                    if opts.mode is ExecutionMode.MANAGED_APPS and not apps
                    else "Connected · Check installed apps",
                    "unavailable": "Connected · Check desktop permissions",
                }[ready]
            )
        except Unauthorized as ex:
            notify("Registration refused. Check platform and token.")
            print(
                ex,
                "Check registration, platform, token and enabled status.",
                file=sys.stderr,
            )
            return 1
        except ApiError as ex:
            failures = min(failures + 1, 5)
            event("RETRY", "WARN", attempt=failures, phase="poll")
            notify("Console unavailable · Retrying")
            print(ex, file=sys.stderr)
            if opts.once:
                return 1
        # Stagger reconnects after outages and keep a local stop interruptible.
        if failures:
            stagger = True
            delay = random.uniform(3, min(60, 3 * 2**failures))
        else:
            # Spread synchronized starts once without slowing subsequent claims.
            delay = random.uniform(1, 3) if stagger else 3
            stagger = False
        (wait or time.sleep)(delay)
    if wait is None:
        print("Local stop file present. Remove it manually before restarting.")
    return 0
