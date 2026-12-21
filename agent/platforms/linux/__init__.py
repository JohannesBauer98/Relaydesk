"""Per-user Linux desktop diagnostics."""

import os
import re


def checks() -> dict[str, bool]:
    """Probe the same local X11 display as the worker without capture or input."""
    local = bool(
        not os.getenv("WAYLAND_DISPLAY")
        and os.getenv("XDG_SESSION_TYPE") != "wayland"
        and re.fullmatch(r":[0-9]+(?:\.[0-9]+)?", os.getenv("DISPLAY", ""))
    )
    result = {
        "Local X11 session (no Wayland)": local,
        "xdotool installed": os.access("/usr/bin/xdotool", os.X_OK),
        "X11 window activation": False,
        "XComposite window capture": False,
        "XTEST input": False,
        "Unlocked session with loginctl and xdotool": False,
    }
    if not local:
        return result

    try:
        from .driver import Linux

        driver = Linux("")
        display = driver.display
        try:
            result["XComposite window capture"] = display.has_extension("Composite")
            result["XTEST input"] = display.has_extension("XTEST")
            supported = display.screen().root.get_full_property(
                display.intern_atom("_NET_SUPPORTED"),
                4,  # Xatom.ATOM
            )
            result["X11 window activation"] = bool(
                supported
                and display.intern_atom("_NET_ACTIVE_WINDOW") in supported.value
            )
        finally:
            # check_apps verifies the login session and always closes the display.
            driver.check_apps(())
            result["Unlocked session with loginctl and xdotool"] = True
    except Exception:  # noqa: BLE001 - never expose raw backend errors
        # Xlib connection, authentication and protocol errors vary by server.
        # Keep raw errors and display details out of the UI.
        return result
    return result


def request_permissions() -> None:
    """X11 has no per-application permission prompt. Never relax X server ACLs."""
    missing = [label for label, ok in checks().items() if not ok]
    if missing:
        raise RuntimeError("Check your Linux desktop settings: " + ", ".join(missing))
