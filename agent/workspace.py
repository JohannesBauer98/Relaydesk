"""Opt-in desktop with a local app launcher outside the OS input surface."""

import io
import re
import sys
import time
from pathlib import Path

from .desktop import Desktop, driver_for
from .discovery import installed
from .worker import Stop, browser_key, computer

BAR = 56
PAGE = 48
BROWSERS = {
    "safari.app",
    "com.apple.safari",
    "google chrome.app",
    "google chrome",
    "google-chrome",
    "chrome.exe",
    "chrome",
    "firefox.app",
    "firefox",
    "firefox.exe",
    "microsoft edge.app",
    "msedge.exe",
    "chromium",
    "chromium.app",
    "brave browser.app",
}


def is_browser(target):
    return Path(target).name.casefold() in BROWSERS


def approved_apps(values):
    apps = {}
    for value in values:
        name, _, target = value.partition("=")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,17}", name) or name in apps:
            raise ValueError("Use unique short app names.")
        if sys.platform == "darwin":
            if target.startswith("/") and target.endswith(".app"):
                if not installed(Path(target)):
                    raise ValueError("Expected an installed app bundle.")
            elif not re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", target, re.ASCII):
                raise ValueError("Expected a bundle ID.")
        else:
            path = Path(target)
            if not path.is_absolute() or target.startswith(("//", "\\\\")):
                raise ValueError("Expected a local absolute executable path.")
            path = path.resolve(strict=True)
            if not path.is_file():
                raise ValueError("Expected an installed application.")
            with path.open("rb") as binary:
                header = binary.read(4)
            if sys.platform == "win32":
                if path.suffix.lower() != ".exe" or not header.startswith(b"MZ"):
                    raise ValueError("Expected a Windows executable.")
            elif header != b"\x7fELF":
                raise ValueError("Expected a native Linux executable.")
            target = str(path)
        apps[name] = target
    if not 1 <= len(apps) <= 6:
        raise ValueError("Approve one to six desktop apps.")
    return apps


def filtered_apps(apps, paths):
    # Always launch the local value. Never open or resolve a server-supplied path.
    def key(path):
        return path.casefold() if sys.platform == "win32" else path

    if (
        not isinstance(paths, list)
        or not 1 <= len(paths) <= 6
        or not all(isinstance(path, str) for path in paths)
    ):
        raise Stop("Invalid workflow app permissions.")
    wanted = {key(path) for path in paths}
    allowed = {
        label: target
        for label, target in apps.items()
        if Path(target).is_absolute() and key(target) in wanted
    }
    if len(paths) != len(wanted) or {key(t) for t in allowed.values()} != wanted:
        raise Stop("A required workflow app is missing or not approved locally.")
    return allowed


class Workspace(Desktop):
    multi_app = True

    def __init__(self, apps, driver, lease, restricted=False):
        self.restricted = restricted
        self.apps = apps
        self.driver = driver
        self.lease = lease
        self.window = None
        self.active = None
        self.created = set()
        if not apps:
            raise Stop("No desktop apps available.")
        self.columns = min(6, len(apps))
        self.page = 0
        self.pages = (len(apps) + PAGE - 1) // PAGE
        self.paging = {}
        rows = (min(len(apps), PAGE) + self.columns - 1) // self.columns
        self.bar_height = BAR * (rows + int(self.pages > 1))

    def capture(self):
        from PIL import Image, ImageDraw, ImageFont

        self.lease.check()
        if self.window:
            self.check()
            if self.restricted:
                screen = self.driver.capture(self.window.handle)
                self.bounds = (self.window.width, self.window.height)
            else:
                screen, self.bounds = self.driver.screen()
            self.check()
            screen.thumbnail((1600, 1100), Image.Resampling.LANCZOS)
            self.size = screen.size
        else:
            screen = None
            self.size = (1200, 0)
        width = max(self.size[0], 180 * self.columns)
        canvas = Image.new("RGB", (width, self.size[1] + self.bar_height), "#172234")
        if screen:
            canvas.paste(screen, (0, self.bar_height))
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.load_default(size=16)
        self.buttons = {}
        start = self.page * PAGE
        if self.pages > 1:
            top = self.bar_height - BAR
            self.paging = {
                -1: (5, top, width // 3),
                1: (2 * width // 3, top, width - 5),
            }
            for delta, (left, _, right) in self.paging.items():
                draw.rounded_rectangle(
                    (left, top + 5, right, top + BAR - 5), 6, "#344e92"
                )
                draw.text(
                    (left + 9, top + 17),
                    "Previous apps" if delta < 0 else "Next apps",
                    font=font,
                )
            draw.text(
                (width // 2 - 36, top + 17),
                f"{self.page + 1} / {self.pages}",
                font=font,
            )
        for i, name in enumerate(list(self.apps)[start : start + PAGE]):
            row, col = divmod(i, self.columns)
            top = row * BAR
            left = col * width // self.columns + 5
            right = (col + 1) * width // self.columns - 5
            self.buttons[name] = (left, top, right)
            draw.rounded_rectangle(
                (left, top + 5, right, top + BAR - 5),
                6,
                "#156758" if name == self.active else "#344e92",
            )
            label = name
            if draw.textlength(label, font=font) > right - left - 20:
                keep = min(16, len(name) - 1)
                while keep > 1:
                    label = name[:keep] + "..." + name[-5:]
                    if draw.textlength(label, font=font) <= right - left - 20:
                        break
                    keep -= 1
            draw.text((left + 9, top + 17), label, font=font, fill="white")
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        return buf.getvalue(), *canvas.size

    def activate(self, name):
        self.lease.check()
        if self.restricted and self.window:
            self.check()
        target = self.apps[name]
        if (self.restricted or Path(target).is_absolute()) and not installed(
            Path(target)
        ):
            raise Stop("Approved application unavailable.")
        before = self.driver.handles() if is_browser(target) else None
        self.driver.activate(target)
        for _ in range(40):
            self.lease.check()
            try:
                self.window = self.driver.current()
            except Stop:
                time.sleep(0.2)
                continue
            if before is not None and self.window.handle not in before:
                self.created.add((self.window.pid, self.window.handle))
            self.active = name
            return
        raise Stop("Could not verify the selected application in front.")

    @property
    def browser_modifier(self):
        if self.window and is_browser(self.apps[self.active]):
            return "cmd" if sys.platform == "darwin" else "ctrl"
        return None

    @property
    def can_close(self):
        return bool(
            self.browser_modifier
            and (self.window.pid, self.window.handle) in self.created
        )

    def shortcut(self, letter):
        self.check()
        if not self.browser_modifier or (letter == "w" and not self.can_close):
            raise Stop("Cannot use this shortcut in the selected window.")
        before = self.driver.handles() if letter == "n" else None
        old = self.window
        self.check()
        self.driver.shortcut(letter)
        if letter not in ("n", "w"):
            return
        for _ in range(40):
            self.lease.check()
            time.sleep(0.1)
            if letter == "w":
                if old.handle not in self.driver.handles():
                    self.created.discard((old.pid, old.handle))
                    self.window = self.active = None
                    return
            else:
                win = self.driver.current()
                if win.handle != old.handle:
                    if win.handle in before or win.pid != old.pid:
                        raise Stop("Unexpected browser window.")
                    self.window = win
                    self.created.add((win.pid, win.handle))
                    return
        raise Stop("Could not verify the browser window change.")

    def act(self, action):
        self.lease.check()
        if action.get("y", self.bar_height) < self.bar_height:
            if action["type"] == "click" and action.get("button", "left") == "left":
                for delta, (left, top, right) in self.paging.items():
                    if (
                        left <= action["x"] <= right
                        and top + 5 <= action["y"] <= top + BAR - 5
                    ):
                        self.page = (self.page + delta) % self.pages
                        self.buttons = {}
                        return
                for name, (left, top, right) in self.buttons.items():
                    if (
                        left <= action["x"] <= right
                        and top + 5 <= action["y"] <= top + BAR - 5
                    ):
                        self.activate(name)
                        return
            raise Stop("Use a single left click on an approved app.")
        if not self.window:
            raise Stop("Select an approved app first.")
        if action["type"] == "keypress" and len(action["keys"]) > 1:
            letter = browser_key(action["keys"], self.browser_modifier)
            if not letter:
                raise Stop("Blocked keyboard shortcut.")
            return self.shortcut(letter)
        if "x" not in action:
            return super().act(action)
        self.check()
        width, height = self.bounds
        x = action["x"] * width // self.size[0]
        y = (action["y"] - self.bar_height) * height // self.size[1]
        win = self.window
        if self.restricted:
            if not (0 <= x < width and 0 <= y < height):
                raise Stop("Outside the approved window.")
            self.point(action, win.x + x, win.y + y)
            return
        if not (
            0 <= x < width
            and 0 <= y < height
            and win.x <= x < win.x + win.width
            and win.y <= y < win.y + win.height
        ):
            raise Stop("Use the app bar to switch applications.")
        self.point(action, x, y)


def workspace(apps, lease, paths=None):
    if paths is not None:
        apps = filtered_apps(apps, paths)
    return computer(
        Workspace(apps, driver_for(""), lease, restricted=paths is not None), lease
    )
