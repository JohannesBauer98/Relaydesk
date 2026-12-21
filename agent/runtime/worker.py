from relaydesk_client.errors import StepStopped, Stop

from .lease import Lease


def handle(api, options, job):
    result = message = ""
    with Lease(api, job, options.stop_file) as lease:
        try:
            lease.check()
            if job["kind"] != "computer":
                raise Stop("Unsupported job.")
            paths = job.get("app_paths")
            if options.managed_apps and not paths:
                raise Stop("Managed workers require explicit app permissions.")
            if paths is not None and not options.desktop_app:
                raise Stop("App restrictions require a desktop launcher.")
            if getattr(options, "desktop", False) is True:
                if options.managed_apps or paths is not None or options.desktop_app:
                    raise Stop("Full desktop cannot run restricted jobs.")
                from agent.desktop import full_desktop

                result = full_desktop(lease)
            elif options.desktop_app:
                from agent.workspace import workspace

                result = workspace(options.desktop_app, lease, paths)
            else:
                from agent.desktop import desktop

                result = desktop(options.app, lease)
            lease.check()
            if not isinstance(result, str) or not result.strip():
                raise Stop("No result returned.")
        except StepStopped as exc:
            # Relaydesk records a failed model decision before returning HTTP 502.
            print(f"Run {job['id']}: {exc}", flush=True)
            return 1
        except Stop as exc:
            message = str(exc)
        except ImportError:
            message = "Worker dependency missing. Check the mode-specific installation."
        except Exception as exc:  # noqa: BLE001 - sanitize third-party errors
            # Desktop exceptions can contain private URLs, headers and application text.
            message = f"Local execution failed ({type(exc).__name__}). Check setup and permissions."
    api.post(
        "finish",
        {
            **lease.auth,
            "result": "" if message else result[:12000],
            "error": message[:1000],
        },
    )
    print(f"Run {job['id']}: {message or 'result submitted'}", flush=True)
    return 1 if message else 0
