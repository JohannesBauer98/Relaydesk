"""Direct desktop and focused-window input for dedicated interactive sessions."""

import io
import sys
import time
from typing import NamedTuple

from agent.permissions.actions import KEYS, SHORTCUTS, shortcut_key
from agent.runtime.execution import computer
from relaydesk_client.errors import FocusChanged, Stop


WINDOW_TIMEOUT = 8


class Locked(Stop):
    """The interactive session is inaccessible."""


class AppMissing(Stop):
    """The approved window is not in front."""


class Window(NamedTuple):
    pid: int
    handle: int
    x: int
    y: int
    width: int
    height: int


class Desktop:
    def __init__(self, driver, lease):
        self.driver = driver
        self.lease = lease
        self.window = driver.current()

    shortcut_modifier = None

    def check(self, *, refresh=False):
        self.lease.check()
        try:
            current = self.driver.current()
        except AppMissing as exc:
            raise FocusChanged("Approved window lost focus.") from exc
        if refresh and (current.pid, current.handle) == (
            self.window.pid,
            self.window.handle,
        ):
            self.window = current
        if current != self.window:
            raise FocusChanged(
                "Window, focus or position changed. Inspect the desktop."
            )

    def capture(self):
        from PIL import Image

        self.check(refresh=True)
        image = self.driver.capture(self.window.handle)
        self.check()
        image.thumbnail((1600, 1200), Image.Resampling.LANCZOS)
        self.size = image.size
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG")
        return buf.getvalue(), *self.size

    def verify_focus(self):
        self.check()

    def keyboard(self, action):
        if action["type"] == "keypress":
            if len(action["keys"]) > 1:
                if not self.shortcut_modifier:
                    raise Stop("No shortcut target.")
                return self.shortcut(
                    shortcut_key(action["keys"], self.shortcut_modifier)
                )
            self.verify_focus()
            self.driver.key(KEYS[action["keys"][0].lower()])
        else:
            for pos in range(0, len(action["text"]), 16):
                try:
                    self.verify_focus()
                except FocusChanged as exc:
                    if pos:
                        raise Stop("Focus changed after partial text entry.") from exc
                    raise
                self.driver.type_text(action["text"][pos : pos + 16])

    def act(self, action):
        if action["type"] in ("keypress", "type"):
            return self.keyboard(action)
        self.check()
        win = self.window
        x = win.x + action["x"] * win.width // self.size[0]
        y = win.y + action["y"] * win.height // self.size[1]
        self.point(action, x, y)

    def verify_point(self, x, y):
        self.check()
        self.driver.check_point(x, y, self.window)

    def point(self, action, x, y):
        kind = action["type"]
        self.driver.move(x, y)
        if kind == "move":
            return
        if kind == "scroll":
            self.verify_point(x, y)
            self.driver.scroll(action["scroll_x"], action["scroll_y"])
        elif kind in ("click", "double_click"):
            self.click(x, y, action.get("button") == "right", kind == "double_click")

    def click(self, x, y, right, double):
        self.verify_point(x, y)
        self.driver.click(x, y, right, double)


def driver_for(app):
    if sys.platform == "darwin":
        from .platforms.macos.driver import Mac as Driver
    elif sys.platform == "win32":
        from .platforms.windows.driver import Windows as Driver
    elif sys.platform == "linux" and not app:
        from .platforms.linux.driver import Linux as Driver
    else:
        raise Stop("Unsupported native desktop.")
    return Driver(app)


def desktop(app, lease):
    driver = driver_for(app)
    print("Focus the approved window in the next 5 seconds.", flush=True)
    for _ in range(10):
        lease.check()
        time.sleep(0.5)
    return computer(Desktop(driver, lease), lease)


class InteractiveDesktop(Desktop):
    """Shared shortcuts for direct control and locally approved applications."""

    def __init__(self, driver, lease):
        self.driver = driver
        self.lease = lease
        self.owned = set()

    @property
    def shortcut_modifier(self):
        if self.focus and all(self.focus):
            return "cmd" if sys.platform == "darwin" else "ctrl"
        return None

    @property
    def can_close(self):
        return self.focus in self.owned

    def remember(self, before):
        if self.focus and all(self.focus) and self.focus[1] not in before:
            self.owned.add(self.focus)

    def wait_for(self, probe, message, timeout=WINDOW_TIMEOUT):
        deadline = time.monotonic() + timeout
        while True:
            self.lease.check()
            if probe():
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise Stop(message() if callable(message) else message)
            self.lease.halt.wait(min(remaining, 0.1))

    def shortcut(self, letter):
        if not self.shortcut_modifier or letter not in SHORTCUTS:
            raise Stop("Unsupported shortcut.")
        old = self.focus
        if letter == "w" and not self.can_close:
            raise Stop("Cannot close a pre-existing window.")
        if letter == "n":
            before = self.driver.handles()
            application = self.driver.app_path(old)
        self.verify_focus()
        if letter == "w" and self.driver.foreground() != old:
            raise FocusChanged("Close target changed.")
        self.lease.check()
        self.driver.shortcut(letter)
        if letter == "w":
            self.wait_for(
                lambda: old[1] not in self.driver.handles(),
                "Could not verify window closure.",
            )
            self.owned.discard(old)
            self.clear_focus()
        elif letter == "n":
            self.wait_for_new_window(old, before, application)

    def wait_for_new_window(self, old, before, application):
        # The shortcut has already been sent. Observe only, never replay it or
        # report a retryable FocusChanged after input.
        candidate = None
        reason = "no foreground window"

        def opened():
            nonlocal candidate, reason
            try:
                current = self.driver.foreground()
                if not all(current):
                    reason = "no identifiable foreground window"
                elif current[0] != old[0] and (
                    not application or self.driver.app_path(current) != application
                ):
                    reason = "another application is in front"
                elif current == old:
                    reason = "the original window is still in front"
                elif current[1] in before:
                    reason = "a pre-existing window is in front"
                elif current != candidate:
                    candidate = current
                    reason = "the new window did not settle"
                    return False
                else:
                    self.lease.check()
                    self.accept_window(current)
                    return True
            except AppMissing:
                reason = "the approved window could not be confirmed"
            candidate = None
            return False

        self.wait_for(opened, lambda: f"New window timeout: {reason}.")
        self.remember(before)


class FullDesktop(InteractiveDesktop):
    """Use the primary screen directly, without a launcher or fixed window bounds."""

    full_desktop = True

    def __init__(self, driver, lease):
        super().__init__(driver, lease)
        self.focus = None
        self.pending_click = None
        self.check()

    def clear_focus(self):
        self.focus = None

    def accept_window(self, current):
        self.focus = current

    def check(self):
        self.lease.check()
        self.driver.check_session()

    def capture(self):
        from PIL import Image

        self.check()
        previous = self.driver.foreground()
        image, self.bounds = self.driver.screen()
        self.focus = self.driver.foreground()
        if self.focus != previous:
            image, self.bounds = self.driver.screen()
            if self.driver.foreground() != self.focus:
                raise Stop("Desktop changed during capture.")
        self.lease.check()
        if self.pending_click is not None:
            self.remember(self.pending_click)
            self.pending_click = None
        image.thumbnail((1600, 1100), Image.Resampling.LANCZOS)
        self.size = image.size
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG")
        return buf.getvalue(), *self.size

    def verify_focus(self):
        self.lease.check()
        if (
            not self.focus
            or not all(self.focus)
            or self.driver.foreground() != self.focus
        ):
            raise FocusChanged("Foreground window changed before keyboard input.")

    def verify_point(self, x, y):
        self.check()
        if self.driver.foreground() != self.focus:
            raise FocusChanged("Foreground window changed before pointer input.")

    def click(self, x, y, right, double):
        before = self.driver.handles()
        super().click(x, y, right, double)
        self.pending_click = before

    def act(self, action):
        if action["type"] in ("keypress", "type"):
            self.check()
            return self.keyboard(action)
        # Mouse movement itself can change focus. Check both before moving
        # and immediately before sending a click or scroll.
        self.verify_point(action["x"], action["y"])
        width, height = self.bounds
        self.point(
            action,
            action["x"] * width // self.size[0],
            action["y"] * height // self.size[1],
        )


def full_desktop(lease):
    driver = driver_for("")
    try:
        return computer(FullDesktop(driver, lease), lease)
    finally:
        if sys.platform == "linux":
            driver.display.close()
