from relaydesk_client.errors import StepStopped, Stop
from relaydesk_diagnostics import event

from .lease import ApprovalEnded, Lease
from .options import ExecutionMode, WorkerOptions


def execute(options: WorkerOptions, apps, paths, lease):
    if options.mode is ExecutionMode.MANAGED_APPS and not paths:
        raise Stop("Managed workers require explicit app permissions.")
    if options.mode in (ExecutionMode.MANAGED_APPS, ExecutionMode.LOCAL_APPS):
        if not apps:
            raise Stop("No desktop apps available.")
        from agent.workspace import workspace

        return workspace(apps, lease, paths)
    if paths is not None:
        raise Stop("App restrictions require a desktop launcher.")
    if options.mode is ExecutionMode.FULL_DESKTOP:
        from agent.desktop import full_desktop

        return full_desktop(lease)
    from agent.desktop import desktop

    return desktop(options.app, lease)


def handle(api, options, job, apps, notify=lambda _message: None):
    event("RUN_STARTED", run=job["id"])
    result = message = ""
    stop = options.stop_file
    if options.mode is ExecutionMode.MANAGED_APPS and options.revision:
        from agent.access import AccessGuard

        stop = AccessGuard(stop, options.revision, job.get("app_paths") or [])
    with Lease(api, job, stop) as lease:
        lease.notify = notify
        try:
            lease.check()
            if job["kind"] != "computer":
                raise Stop("Unsupported job.")
            result = execute(options, apps, job.get("app_paths"), lease)
            lease.check()
            if not isinstance(result, str) or not result.strip():
                raise Stop("No result returned.")
        except ApprovalEnded:
            event("INTERRUPTED", "WARN", phase="step", run=job["id"])
            return 1
        except StepStopped as exc:
            event("STEP_FAILED", "ERROR", run=job["id"])
            # Relaydesk records a failed model decision before returning HTTP 502.
            print(f"Run {job['id']}: {exc}", flush=True)
            return 1
        except Stop as exc:
            message = str(exc)
        except ImportError as exc:
            event("CONFIG_INVALID", "ERROR", exc=exc, run=job["id"])
            message = "Worker dependency missing. Check the mode-specific installation."
        except Exception as exc:  # noqa: BLE001 - sanitize third-party errors
            event("INTERNAL_ERROR", "ERROR", exc=exc, run=job["id"])
            # Desktop exceptions can contain private URLs, headers and application text.
            message = f"Local execution failed ({type(exc).__name__}). Check setup and permissions."
    if message:
        event("RUN_FAILED", "ERROR", run=job["id"])
    api.finish(
        {
            **lease.auth,
            "result": "" if message else result[:12000],
            "error": message[:1000],
        },
    )
    if lease.cleanup_only is True:
        event("INTERRUPTED", "WARN", phase="step", run=job["id"])
        print(f"Run {job['id']}: approval closed, {message or 'window closed'}", flush=True)
        return 1
    if not message:
        event("RUN_FINISHED", run=job["id"])
    print(f"Run {job['id']}: {message or 'result submitted'}", flush=True)
    return 1 if message else 0
