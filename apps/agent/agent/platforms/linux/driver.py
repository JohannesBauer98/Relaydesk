"""Dedicated local X11 session with EWMH window manager and xdotool."""

import os
import re
import subprocess

from PIL import Image, ImageGrab
from Xlib.display import Display

from agent.desktop import AppMissing, Locked, Window
from relaydesk_client.errors import Stop


def xdo(*args, text=None):
    return subprocess.run(
        ["/usr/bin/xdotool", *map(str, args)],
        input=text,
        capture_output=True,
        text=True,
        timeout=4,
        check=True,
    ).stdout.strip()


class Linux:
    def __init__(self, _):
        if (
            os.getenv("WAYLAND_DISPLAY")
            or os.getenv("XDG_SESSION_TYPE") == "wayland"
            or not re.fullmatch(r":\d+(?:\.\d+)?", os.getenv("DISPLAY", ""))
        ):
            raise Stop("Use an isolated local X11 session.")
        self.display = Display()
        self.windows = {}

    def check_session(self):
        session = subprocess.run(
            [
                "/usr/bin/loginctl",
                "show-session",
                "self",
                "-p",
                "Active",
                "-p",
                "LockedHint",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        ).stdout.splitlines()
        if "Active=yes" not in session or "LockedHint=no" not in session:
            raise Locked("No unlocked interactive session.")
        if not os.access("/usr/bin/xdotool", os.X_OK):
            raise Stop("Missing xdotool.")

    def foreground(self):
        self.check_session()
        root = self.display.screen().root
        active = root.get_full_property(
            self.display.intern_atom("_NET_ACTIVE_WINDOW"), 0
        )
        if active is None or not active.value[0]:
            return None, None
        handle = int(active.value[0])
        try:
            pid = int(xdo("getwindowpid", handle))
            self.check_keyboard_focus(self.display.create_resource_object("window", handle))
            return pid, handle
        except (AppMissing, OSError, ValueError, subprocess.SubprocessError):
            return None, handle

    def check_apps(self, targets):
        try:
            self.check_session()
            if not all(os.access(target, os.X_OK) for target in targets):
                raise AppMissing("Approved application unavailable.")
        finally:
            self.display.close()

    def app_path(self, focus):
        try:
            path = os.readlink(f"/proc/{focus[0]}/exe")
        except OSError:
            return None
        return path if path.startswith("/") and not path.endswith(" (deleted)") else None

    def identity(self, handle):
        pid = int(xdo("getwindowpid", handle))
        if self.app_path((pid, handle)) != self.exe:
            raise AppMissing("Unexpected foreground application.")
        return pid

    def activate(self, exe):
        self.check_session()
        self.exe = exe
        if exe in self.windows and self.windows[exe] not in self.handles():
            del self.windows[exe]
        if exe in self.windows:
            handle = self.windows[exe]
            self.identity(handle)
            xdo("windowactivate", handle)
        else:
            subprocess.Popen(
                [exe],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

    def check_keyboard_focus(self, window):
        focus = self.display.get_input_focus().focus
        for _ in range(32):
            if focus == window:
                return
            if not hasattr(focus, "query_tree") or focus == self.display.screen().root:
                raise AppMissing("Unexpected keyboard focus.")
            focus = focus.query_tree().parent
        raise AppMissing("Cannot verify keyboard focus.")

    def current(self):
        self.check_session()
        try:
            handle = int(xdo("getactivewindow"))
            pid = self.identity(handle)
            window = self.display.create_resource_object("window", handle)
            rect = window.get_geometry()
            pos = self.display.screen().root.translate_coords(window, 0, 0)
            self.check_keyboard_focus(window)
            self.windows[self.exe] = handle
            return Window(pid, handle, pos.x, pos.y, rect.width, rect.height)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            raise Stop("Cannot verify X11 foreground window.") from None

    def screen(self):
        image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
        return image, image.size

    def capture(self, handle):
        from Xlib import X
        from Xlib.ext import composite

        # Read the redirected window backing store, never a crop of the root.
        if not self.display.has_extension("Composite"):
            raise Stop("Window capture requires XComposite.")
        self.display.composite_query_version()
        window = self.display.create_resource_object("window", handle)
        rect = window.get_geometry()
        window.composite_redirect_window(composite.RedirectAutomatic)
        try:
            pixmap = window.composite_name_window_pixmap()
            try:
                offset = rect.border_width
                data = pixmap.get_image(
                    offset, offset, rect.width, rect.height, X.ZPixmap, 0xFFFFFFFF
                )
                if (
                    data.depth not in (24, 32)
                    or len(data.data) != rect.width * rect.height * 4
                ):
                    raise Stop("Unsupported X11 pixel format.")
                return Image.frombytes(
                    "RGB", (rect.width, rect.height), data.data, "raw", "BGRX"
                )
            finally:
                pixmap.free()
        finally:
            window.composite_unredirect_window(composite.RedirectAutomatic)
            self.display.flush()

    def check_point(self, x, y, win):
        window = self.display.screen().root
        for _ in range(32):
            pointer = window.query_pointer()
            if (pointer.root_x, pointer.root_y) != (x, y) or not pointer.child:
                break
            window = pointer.child
            if window.id == win.handle:
                return
        raise Stop("Target point may be obscured.")

    def move(self, x, y):
        xdo("mousemove", x, y)

    def click(self, x, y, right, double):
        xdo("click", "--repeat", 2 if double else 1, 3 if right else 1)

    def scroll(self, dx, dy):
        for delta, negative, positive in ((dx, 6, 7), (dy, 4, 5)):
            if delta:
                xdo(
                    "click",
                    "--repeat",
                    min(12, max(1, abs(delta) // 100)),
                    negative if delta < 0 else positive,
                )

    def handles(self):
        root = self.display.screen().root
        clients = root.get_full_property(
            self.display.intern_atom("_NET_CLIENT_LIST"), 0
        )
        if clients is None:
            raise Stop("Could not verify window list.")
        return set(clients.value)

    def shortcut(self, letter):
        xdo("key", "ctrl+" + letter)

    def key(self, name):
        key = {
            "Enter": "Return",
            "Backspace": "BackSpace",
            "PageUp": "Page_Up",
            "PageDown": "Page_Down",
            "Space": "space",
        }.get(name, name.removeprefix("Arrow"))
        xdo("key", key)

    def type_text(self, text):
        xdo("type", "--file", "-", text=text)
