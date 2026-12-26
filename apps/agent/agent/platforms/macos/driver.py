"""Window-specific capture with Quartz input on macOS."""

import subprocess
import tempfile
from functools import cache
from pathlib import Path

import ApplicationServices as AX
import Quartz as Q
from AppKit import NSDate, NSRunLoop, NSWorkspace
from PIL import Image

from agent.desktop import AppMissing, Locked, Window
from relaydesk_client.errors import Stop

KEY_CODES = {
    "Enter": 36,
    "Tab": 48,
    "Backspace": 51,
    "ArrowUp": 126,
    "ArrowDown": 125,
    "ArrowLeft": 123,
    "ArrowRight": 124,
    "Home": 115,
    "End": 119,
    "Escape": 53,
    "PageUp": 116,
    "PageDown": 121,
    "Space": 49,
}


@cache
def _window_id_reader():
    # Optional macOS SPI: AXError (AXUIElementRef, CGWindowID *out).
    # Cache only the function, never the focused element or its window ID.
    import objc

    functions = {}
    objc.loadBundleFunctions(
        AX.__bundle__, functions, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")]
    )
    return functions.get("_AXUIElementGetWindow")


def _attribute(element, name):
    error, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    if error or value is None:
        raise AppMissing("Cannot confirm macOS window focus.")
    return value


def _bounds(info):
    rect = info["kCGWindowBounds"]
    return rect["X"], rect["Y"], rect["Width"], rect["Height"]


class Mac:
    def __init__(self, bundle):
        if not (Q.CGPreflightScreenCaptureAccess() and AX.AXIsProcessTrusted()):
            raise Stop(
                "Grant Screen Recording and Accessibility to the dedicated worker host."
            )
        if not Q.CGPreflightPostEventAccess():
            raise Stop("Allow mouse and keyboard events for the dedicated worker host.")
        self.bundle = bundle

    def activate(self, bundle):
        self.bundle = bundle
        target = [bundle] if Path(bundle).is_absolute() else ["-b", bundle]
        subprocess.run(
            ["/usr/bin/open", *target], check=True, timeout=6, capture_output=True
        )

    def screen(self):
        bounds = Q.CGDisplayBounds(Q.CGMainDisplayID())
        return self.capture(None), (int(bounds.size.width), int(bounds.size.height))

    def windows(self):
        return (
            Q.CGWindowListCopyWindowInfo(
                Q.kCGWindowListOptionOnScreenOnly
                | Q.kCGWindowListExcludeDesktopElements,
                Q.kCGNullWindowID,
            )
            or []
        )

    def check_session(self):
        session = Q.CGSessionCopyCurrentDictionary()
        if (
            not session
            or not session.get(Q.kCGSessionOnConsoleKey)
            or session.get("CGSSessionScreenIsLocked", False)
        ):
            raise Locked("No unlocked interactive session.")

    def check_apps(self, targets):
        self.check_session()
        workspace = NSWorkspace.sharedWorkspace()
        for target in targets:
            path = Path(target)
            if not path.is_absolute():
                url = workspace.URLForApplicationWithBundleIdentifier_(target)
                if not url:
                    raise AppMissing("Approved application unavailable.")
                path = Path(url.path())
            if not path.is_dir():
                raise AppMissing("Approved application unavailable.")

    def foreground_app(self):
        # NSWorkspace refreshes its foreground application on the main run loop.
        # The polling CLI has no AppKit event loop of its own.
        NSRunLoop.currentRunLoop().runUntilDate_(
            NSDate.dateWithTimeIntervalSinceNow_(0.01)
        )
        self.check_session()
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if not app:
            raise AppMissing("No foreground application.")
        return app

    @staticmethod
    def focused_bounds(focused):
        position = _attribute(focused, AX.kAXPositionAttribute)
        size = _attribute(focused, AX.kAXSizeAttribute)
        ok_pos, point = AX.AXValueGetValue(position, AX.kAXValueCGPointType, None)
        ok_size, extent = AX.AXValueGetValue(size, AX.kAXValueCGSizeType, None)
        if not ok_pos or not ok_size:
            raise AppMissing("Cannot confirm macOS window geometry.")
        return point.x, point.y, extent.width, extent.height

    def focused_info(self, pid):
        windows = [
            info
            for info in self.windows()
            if info["kCGWindowOwnerPID"] == pid and info["kCGWindowLayer"] == 0
        ]
        if len(windows) < 2:
            return windows[0] if windows else None
        # A panel can be first in Quartz order and two windows can share bounds.
        app = AX.AXUIElementCreateApplication(pid)
        focused = _attribute(app, AX.kAXFocusedWindowAttribute)
        read_id = _window_id_reader()
        if read_id is not None:
            error, handle = read_id(focused, None)
            if error or not handle:
                raise AppMissing("Cannot confirm the focused macOS window ID.")
            matches = [info for info in windows if info["kCGWindowNumber"] == handle]
        else:
            # Only use geometry when the OS lacks the ID lookup. Never override
            # a conflicting ID or a failed read with a guess.
            bounds = self.focused_bounds(focused)
            matches = [info for info in windows if _bounds(info) == bounds]
        if len(matches) != 1:
            raise AppMissing("Cannot uniquely identify the focused macOS window.")
        return matches[0]

    def foreground(self):
        pid = self.foreground_app().processIdentifier()
        info = self.focused_info(pid)
        return pid, info["kCGWindowNumber"] if info else None

    def app_path(self, focus):
        app = self.foreground_app()
        url = app.bundleURL()
        if app.processIdentifier() == focus[0] and url:
            return str(Path(url.path()).resolve())
        return None

    def current(self):
        app = self.foreground_app()
        if Path(self.bundle).is_absolute():
            url = app.bundleURL()
            if not url or Path(url.path()).resolve() != Path(self.bundle).resolve():
                raise AppMissing("Unexpected foreground application path.")
        elif app.bundleIdentifier() != self.bundle:
            raise AppMissing("The approved macOS app must remain in front.")
        pid = app.processIdentifier()
        info = self.focused_info(pid)
        if not info:
            raise AppMissing("No approved window visible.")
        return Window(pid, info["kCGWindowNumber"], *map(int, _bounds(info)))

    def check_point(self, x, y, win):
        for info in self.windows():
            r = info["kCGWindowBounds"]
            if r["X"] <= x < r["X"] + r["Width"] and r["Y"] <= y < r["Y"] + r["Height"]:
                if info["kCGWindowNumber"] == win.handle:
                    return
                break
        raise Stop("Target point may be obscured.")

    def capture(self, handle):
        # Capture the primary display only when the local launcher is enabled.
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "window.png"
            subprocess.run(
                [
                    "/usr/sbin/screencapture",
                    "-x",
                    *(["-m"] if handle is None else ["-o", f"-l{int(handle)}"]),
                    str(target),
                ],
                check=True,
                timeout=6,
                capture_output=True,
            )
            with Image.open(target) as source:
                return source.copy()

    def post(self, event, flags=0):
        Q.CGEventSetFlags(event, flags)
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def move(self, x, y):
        self.post(Q.CGEventCreateMouseEvent(None, Q.kCGEventMouseMoved, (x, y), 0))

    def click(self, x, y, right, double):
        states = (
            (Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp)
            if right
            else (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp)
        )
        for count in range(1, 3 if double else 2):
            for state in states:
                event = Q.CGEventCreateMouseEvent(None, state, (x, y), int(right))
                Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, count)
                self.post(event)

    def scroll(self, dx, dy):
        self.post(
            Q.CGEventCreateScrollWheelEvent(
                None, Q.kCGScrollEventUnitPixel, 2, -dy, -dx
            )
        )

    def handles(self):
        infos = Q.CGWindowListCopyWindowInfo(
            Q.kCGWindowListOptionAll, Q.kCGNullWindowID
        )
        if not infos:
            raise Stop("Could not verify window list.")
        return {info["kCGWindowNumber"] for info in infos}

    def shortcut(self, letter):
        code = {"a": 0, "f": 3, "l": 37, "n": 45, "r": 15, "w": 13, "z": 6}[letter]
        for down in (True, False):
            self.post(
                Q.CGEventCreateKeyboardEvent(None, code, down),
                Q.kCGEventFlagMaskCommand,
            )

    def key(self, name):
        for down in (True, False):
            self.post(Q.CGEventCreateKeyboardEvent(None, KEY_CODES[name], down))

    def type_text(self, text):
        for down in (True, False):
            event = Q.CGEventCreateKeyboardEvent(None, 0, down)
            Q.CGEventKeyboardSetUnicodeString(
                event, len(text.encode("utf-16-le")) // 2, text
            )
            self.post(event)
