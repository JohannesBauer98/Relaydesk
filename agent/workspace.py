"""Opt-in desktop with a local app launcher outside the OS input surface."""

import io
import re
import sys
import time
from pathlib import Path

from .catalog import installed
from .desktop import Desktop
from .worker import Stop, computer

BAR = 56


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
        if not apps:
            raise Stop("No desktop apps available.")
        self.columns = min(6, len(apps))
        self.bar_height = BAR * ((len(apps) + self.columns - 1) // self.columns)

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
        for i, name in enumerate(self.apps):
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
            draw.text((left + 9, top + 17), name, font=font, fill="white")
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        return buf.getvalue(), *canvas.size

    def activate(self, name):
        self.lease.check()
        if self.restricted and self.window:
            self.check()
        target = self.apps[name]
        if self.restricted and not installed(Path(target)):
            raise Stop("Approved application unavailable.")
        self.driver.activate(target)
        for _ in range(40):
            self.lease.check()
            try:
                self.window = self.driver.current()
            except Stop:
                time.sleep(0.2)
                continue
            self.active = name
            return
        raise Stop("Could not verify the selected application in front.")

    def act(self, action):
        self.lease.check()
        if action.get("y", self.bar_height) < self.bar_height:
            if action["type"] == "click" and action.get("button", "left") == "left":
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
    if sys.platform == "darwin":
        from .mac import Mac as Driver
    elif sys.platform == "win32":
        from .windows import Windows as Driver
    else:
        from .linux import Linux as Driver
    return computer(
        Workspace(apps, Driver(""), lease, restricted=paths is not None), lease
    )
