"""Fixed local protocol for the three user-session frontends."""

import json
import os
import sys
import threading
from contextlib import redirect_stdout
from uuid import uuid4

from relaydesk_client.errors import ApiError, Unauthorized
from relaydesk_diagnostics import event, interrupted, start

from agent import access
from agent.permissions.guidance import GUIDANCE
from agent.permissions.user import standard_user
from agent.profile import PLATFORM, Profile, StopSignal

COMMANDS = ("load", "verify", "checks", "start", "forget", "apps")


def diagnostics():
    if PLATFORM == "macos":
        from agent.platforms.macos import checks
    elif PLATFORM == "windows":
        from agent.platforms.windows import checks
    else:
        from agent.platforms.linux import checks
    return checks()


def public(profile):
    if profile:
        return {"url": profile.url, "mode": profile.mode}
    return None


def serve(command, send, request, source):
    if command == "checks":
        checks = diagnostics()
        event(
            "CHECKS_OK" if all(checks.values()) else "CHECKS_FAILED",
            "INFO" if all(checks.values()) else "WARN",
        )
        status = (
            "Desktop ready" if all(checks.values()) else "Check desktop permissions"
        )
        if interrupted():
            status += " · Previous session may still be active. Review Diagnostics."
        send(
            status,
            checks=checks,
            guidance={name: GUIDANCE[name] for name in checks if name in GUIDANCE},
        )
        return 0
    if command == "forget":
        previous = Profile.load()
        if previous:
            access.clear(previous.revision)
        Profile.forget()
        send("Saved profile removed")
        return 0
    if command not in COMMANDS:
        send("Unsupported operation")
        return 1
    saved = Profile.load()
    if command == "load":
        send(
            "Profile loaded" if saved else "Connect this computer",
            profile=public(saved),
            revision=saved.revision if saved else None,
        )
        return 0
    if command in ("verify", "apps"):
        if source is not None:
            line = source.readline(16385)
            if len(line) > 16384 or not line.endswith(b"\n"):
                raise ValueError()
            request = json.loads(line.decode("utf-8-sig"))
        if command == "apps":
            if (
                not saved
                or not saved.revision
                or saved.mode != "managed"
                or (source is not None and request.get("revision") != saved.revision)
            ):
                send("Verify and save a managed profile first.")
                return 1
            try:
                entries = access.apps(saved.revision, request)
            except ValueError:
                send("Choose a supported app from the local list.")
                return 1
            if request.get("path") is None:
                send("Local app access", apps=entries)
            else:
                send("App access saved", allowed=entries)
            return 0
        url = request["url"].strip()
        token = request["token"].strip()
        if not token and saved and url == saved.url:
            token = saved.token
        default = (
            saved.mode
            if saved and (url, token) == (saved.url, saved.token)
            else "managed"
        )
        mode = request.get("mode", default)
        unchanged = saved and (url, token, mode) == (saved.url, saved.token, saved.mode)
        revision = saved.revision if unchanged and saved.revision else uuid4().hex
        profile = Profile(url, token, mode, revision)
        compatible = profile.verify()
        if compatible is False:
            send("Incompatible agent version. Install the agent from this console.")
            return 1
        if saved and not unchanged:
            access.clear(saved.revision)
        profile.save()
        status = "Verified and saved"
        if compatible is None:
            status += " · Console did not confirm version compatibility"
        send(status, profile=public(profile), revision=profile.revision)
        return 0
    if not saved:
        send("Verify and save a profile first")
        return 1
    # A CLI edit while a native window was open must not silently expand access.
    if source is not None and (
        not saved.revision
        or not request
        or request.get("mode") != saved.mode
        or request.get("revision") != saved.revision
    ):
        send("Profile changed or outdated. Verify and save before starting.")
        return 1
    stop = StopSignal()

    def watch():
        try:
            source.read(1)
        finally:
            stop.set()

    # Only the native apps own a control pipe. A CLI may run with stdin closed.
    if source is not None:
        threading.Thread(target=watch, daemon=True).start()
    send("Connecting")
    code = saved.run(stop, send)
    if code:
        return code  # Polling already reported the specific failure.
    elif not stop.is_set():
        send("Remove ~/.relaydesk-stop to start")
    else:
        send("Stopped")
    return code


def main(args, source, send):
    if args == ["diagnostics"]:
        # Public, fixed-shape response. No access to profile, token or polling.
        from base64 import b64encode

        from relaydesk_diagnostics.export import local, pack

        try:
            name, files = local("agent")
            data = pack(files)
            # Keep the native dialog readable even with a long recurrence list.
            preview = files["summary.txt"].split("Occurrences by", 1)[0]
            send(
                preview + f"{len(data)} bytes",
                archive=b64encode(data).decode("ascii"),
                filename=name,
            )
            return 0
        except (OSError, ValueError):
            send("Cannot read local diagnostics.")
            return 1
    if len(args) == 3 and args[0] == "start" and args[1] in ("managed", "desktop"):
        return execute(
            "start", send, request={"mode": args[1], "revision": args[2]}, source=source
        )
    return execute(args[0] if len(args) == 1 else "", send, source=source)


def execute(command, send, *, request=None, source=None):
    """Shared command dispatch and sanitized failures for CLI and native apps."""
    try:
        if not standard_user():
            send("Run as a standard user")
            return 1
        status = serve(command, send, request, source)
        if status:
            event("REQUEST_FAILED", "ERROR", phase=command)
        return status
    except Unauthorized:
        send("Registration refused. Check platform and token.")
    except ApiError:
        send("Verification failed. Check the console address and version.")
    except ImportError:
        send("Missing worker dependencies. Check the desktop and profile installation.")
    except (ValueError, TypeError, KeyError, AttributeError):
        send("Check the console address and token.")
    except Exception:  # noqa: BLE001 - never expose raw backend errors
        send("Check the system credential store and installation.")
    event("HELPER_FAILED", "ERROR", phase=command)
    return 1


if __name__ == "__main__":
    if sys.argv[1:] != ["diagnostics"]:
        start("agent", sys.argv[1] if len(sys.argv) > 1 else None)
    output = sys.stdout.buffer

    def emit(status, **fields):
        output.write((json.dumps(dict(status=status, **fields)) + "\n").encode())
        output.flush()

    # Avoid a buffered reader lock during interpreter shutdown on pipe errors.
    with (
        redirect_stdout(sys.stderr),
        os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False) as pipe,
    ):
        sys.exit(main(sys.argv[1:], pipe, emit))
