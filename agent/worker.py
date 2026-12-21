"""Shared lease handling and local checks for desktop apps."""

import base64
import json
import re
import threading
import time
from contextlib import contextmanager
from urllib import error, parse, request


class Stop(Exception):
    """Only fixed messages, safe to send to the console."""


class FocusChanged(Stop):
    """No input was sent. Request a fresh observation instead of replaying."""


class ApiError(Stop):
    pass


class Unauthorized(ApiError):
    pass


class StepStopped(Stop):
    """The control plane has already stopped or invalidated this lease."""


def model_failure(exc):
    # Never echo arbitrary proxy responses or model content into a terminal.
    generic = "Model step failed (HTTP 502). Check Runs in the console."
    try:
        detail = json.loads(exc.read(1024)).get("detail")
    except (OSError, ValueError, AttributeError):
        return generic
    if isinstance(detail, str) and (
        re.fullmatch(r"OpenAI request failed [(]HTTP [0-9]{3}[)][.]", detail)
        or detail
        in (
            "OpenAI connection or response error.",
            "OpenAI did not complete this decision.",
            "OpenAI requested a safety check. Stopped for human review.",
            "OpenAI requested an unsupported or unsafe action.",
            "OpenAI could not confirm completion. Review the target app.",
            "No app selected. Check that the required app is in the agent launcher "
            "and the skill allows selecting it.",
            "Configure the OpenAI API key and computer-use model.",
        )
    ):
        return detail
    return generic


class RefuseRedirects(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def origin(url):
    p = parse.urlsplit(url)
    if (
        not p.hostname
        or p.username is not None
        or p.path not in ("", "/")
        or p.query
        or p.fragment
    ):
        raise ValueError("Provide the console origin without a path or credentials.")
    if p.scheme != "https" and not (
        p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("Use HTTPS except for a local loopback console.")
    return url.rstrip("/")


class Api:
    def __init__(self, url, token):
        self.base = origin(url) + "/api/agent/"
        self.token = token

    def post(self, endpoint, payload):
        req = request.Request(
            self.base + endpoint,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        try:
            # No environment proxy or redirects for requests carrying the device token.
            opener = request.build_opener(request.ProxyHandler({}), RefuseRedirects())
            with opener.open(req, timeout=70 if endpoint == "step" else 7) as r:
                body = r.read(1_000_000)
                return json.loads(body) if body else {}
        except error.HTTPError as ex:
            code = ex.code
            message = model_failure(ex) if endpoint == "step" and code == 502 else None
            ex.close()
            if message:
                raise StepStopped(message) from None
            if endpoint == "step" and code == 409:
                raise StepStopped(
                    "Model step refused. Check lease, cancellation or step limit."
                ) from None
            kind = Unauthorized if code in (401, 403, 422) else ApiError
            raise kind(f"Console refused {endpoint} (HTTP {code}).") from None
        except (OSError, ValueError):
            raise ApiError("Console unavailable or invalid response.") from None


class Lease:
    def __init__(self, api, job, stop_file):
        self.api = api
        self.tracing = job.get("trace_actions", False)
        self.auth = {"id": job["id"], "lease": job["lease"]}
        self.deadline = time.monotonic() + job["timeout"]
        self.stop_file = stop_file
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self.monitor, daemon=True)

    def report(self, phase, **fields):
        if self.tracing:
            self.api.post("action", {**self.auth, "phase": phase, **fields})

    def check(self):
        if self.halt.is_set():
            raise Stop("Run cancelled or lease lost. Verify any partial changes.")
        if self.stop_file.exists():
            raise Stop("Local stop requested. Verify any partial changes.")
        if time.monotonic() >= self.deadline:
            raise Stop("Local deadline reached. Verify any partial changes.")

    def monitor(self):
        while not self.halt.wait(8):
            try:
                self.check()
                if self.api.post("heartbeat", self.auth).get("cancel", True):
                    self.halt.set()
            except Exception:  # noqa: BLE001 - any monitoring failure must halt input
                self.halt.set()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.halt.set()
        self.thread.join(timeout=8)


KEYS = {
    key.lower(): key
    for key in (
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Enter",
        "Tab",
        "Backspace",
        "Home",
        "End",
        "Escape",
        "PageUp",
        "PageDown",
        "Space",
    )
}
KEYS.update(
    {
        "up": "ArrowUp",
        "down": "ArrowDown",
        "left": "ArrowLeft",
        "right": "ArrowRight",
        "return": "Enter",
    }
)


SHORTCUTS = frozenset({"l", "n", "w", "a", "r"})


def shortcut_key(keys, modifier):
    if not isinstance(keys, list) or len(keys) != 2:
        return None
    if not all(isinstance(k, str) and k.isascii() for k in keys):
        return None
    aliases = {"cmd": ("cmd", "command", "meta"), "ctrl": ("ctrl", "control")}
    if keys[0].lower() in aliases.get(modifier, ()) and keys[1].lower() in SHORTCUTS:
        return keys[1].lower()
    return None


def validate(action, width, height, modifier=None):
    kind = action["type"]
    if kind in ("wait", "screenshot"):
        return
    if kind == "type":
        text = action["text"]
        if (
            not isinstance(text, str)
            or not text.isprintable()
            or not (1 <= len(text) <= 1000)
        ):
            raise Stop("Blocked invalid text input.")
        return
    if kind == "keypress":
        keys = action.get("keys")
        if action.keys() != {"type", "keys"}:
            raise Stop("Invalid key action.")
        if shortcut_key(keys, modifier):
            return
        if (
            not isinstance(keys, list)
            or len(keys) != 1
            or not isinstance(keys[0], str)
            or keys[0].lower() not in KEYS
        ):
            raise Stop("Blocked keyboard shortcut.")
        return
    if kind not in ("click", "double_click", "move", "scroll"):
        raise Stop("Unsupported action.")
    for value, limit in ((action["x"], width), (action["y"], height)):
        if type(value) is not int or not 0 <= value < limit:
            raise Stop("Blocked out-of-window pointer action.")
    if kind == "click" and action.get("button", "left") not in ("left", "right"):
        raise Stop("Unsupported mouse button.")
    if kind == "scroll":
        for delta in (action["scroll_x"], action["scroll_y"]):
            if type(delta) is not int or abs(delta) > 4096:
                raise Stop("Scroll out of bounds.")


@contextmanager
def reported(lease, **fields):
    lease.check()
    lease.report("started", **fields)
    try:
        # A cancellation may arrive while the start receipt is in flight.
        lease.check()
        yield
    except Exception:
        lease.report("failed", **fields)
        raise
    lease.report("completed", **fields)


def computer(target, lease):
    direct = getattr(target, "full_desktop", False) is True
    multi_app = getattr(target, "multi_app", False) is True
    feedback = ""
    focus_changes = 0
    for number in range(1, 31):
        lease.check()
        try:
            image, width, height = target.capture()
        except FocusChanged:
            if not multi_app or focus_changes >= 2:
                raise
            focus_changes += 1
            target.clear_focus()
            image, width, height = target.capture()
            feedback = "Focus changed. Reselect an approved app from the launcher."
        if not image or len(image) > 6 * 1024 * 1024 or max(width, height) > 4096:
            raise Stop("Image out of bounds. Use a smaller window.")
        lease.check()
        modifier = (
            getattr(target, "shortcut_modifier", None) if multi_app or direct else None
        )
        can_close = bool(modifier and getattr(target, "can_close", False) is True)
        step = lease.api.post(
            "step",
            {
                **lease.auth,
                **({"full_desktop": True} if direct else {}),
                **({"multi_app": True} if multi_app else {}),
                "image": base64.b64encode(image).decode("ascii"),
                "feedback": feedback,
                **({"can_close_window": True} if can_close else {}),
                **(
                    {"shortcut_modifier": modifier}
                    if modifier in ("cmd", "ctrl")
                    else {}
                ),
            },
        )
        lease.check()
        try:
            if step["result"] is not None:
                if step.get("close_window") is True:
                    if not can_close:
                        raise Stop("Cannot close a pre-existing window.")
                    with reported(lease, step=number, index=1):
                        target.shortcut("w")
                    lease.check()
                return step["result"]
            actions = step["actions"]
            if not 1 <= len(actions) <= 8:
                raise Stop("Invalid action count.")
            for action in actions:
                validate(action, width, height, modifier)
            if multi_app or direct:
                actions = actions[:1]
            for index, action in enumerate(actions, 1):
                with reported(lease, step=number, index=index):
                    if action["type"] == "wait":
                        lease.halt.wait(1)
                        lease.check()
                    elif action["type"] != "screenshot":
                        target.act(action)
        except FocusChanged:
            if not (direct or multi_app) or focus_changes >= 2:
                raise
            focus_changes += 1
            if multi_app:
                target.clear_focus()
            feedback = "Focus changed. The previous action was skipped. Reassess the current screen."
            continue
        feedback = "Completed: " + ", ".join(a["type"] for a in actions)
        if any(a["type"] not in ("wait", "screenshot") for a in actions):
            lease.halt.wait(0.35)
    raise Stop("Local step limit reached.")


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
                from .desktop import full_desktop

                result = full_desktop(lease)
            elif options.desktop_app:
                from .workspace import workspace

                result = workspace(options.desktop_app, lease, paths)
            else:
                from .desktop import desktop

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
