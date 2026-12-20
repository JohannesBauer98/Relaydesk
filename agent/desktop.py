"""One pre-opened, foreground window per run. Use a dedicated test session."""

import io
import sys
import time
from typing import NamedTuple

from .worker import KEYS, Stop, computer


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

    def check(self):
        self.lease.check()
        if self.driver.current() != self.window:
            raise Stop("Window, focus or position changed. Inspect the desktop.")

    def capture(self):
        from PIL import Image

        self.check()
        image = self.driver.capture(self.window.handle)
        self.check()
        image.thumbnail((1600, 1200), Image.Resampling.LANCZOS)
        self.size = image.size
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG")
        return buf.getvalue(), *self.size

    def act(self, action):
        self.check()
        kind = action["type"]
        if kind == "keypress":
            self.driver.key(KEYS[action["keys"][0].lower()])
        elif kind == "type":
            for pos in range(0, len(action["text"]), 16):
                self.check()
                self.driver.type_text(action["text"][pos : pos + 16])
        else:
            win = self.window
            x = win.x + action["x"] * win.width // self.size[0]
            y = win.y + action["y"] * win.height // self.size[1]
            self.point(action, x, y)

    def point(self, action, x, y):
        kind = action["type"]
        win = self.window
        self.driver.move(x, y)
        self.check()
        self.driver.check_point(x, y, win)
        if kind == "scroll":
            self.driver.scroll(action["scroll_x"], action["scroll_y"])
        elif kind in ("click", "double_click"):
            self.driver.click(
                x, y, action.get("button") == "right", kind == "double_click"
            )


def desktop(app, lease):
    if sys.platform == "darwin":
        from .mac import Mac as Driver
    elif sys.platform == "win32":
        from .windows import Windows as Driver
    else:
        raise Stop("Unsupported native desktop.")
    driver = Driver(app)
    print("Focus the approved window in the next 5 seconds.", flush=True)
    for _ in range(10):
        lease.check()
        time.sleep(0.5)
    return computer(Desktop(driver, lease), lease)
