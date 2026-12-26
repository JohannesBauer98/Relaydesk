"""Interactive Windows desktop. Never run this worker as an elevated process."""

import ctypes as c
import subprocess
import time
from ctypes import wintypes as w
from pathlib import Path

from PIL import Image, ImageGrab

from agent.desktop import AppMissing, Locked, Window
from relaydesk_client.errors import Stop

u = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
wts = c.WinDLL("wtsapi32", use_last_error=True)


def bind(fn, result, *args):
    fn.restype = result
    fn.argtypes = args
    return fn


foreground = bind(u.GetForegroundWindow, w.HWND)
input_desktop = bind(u.OpenInputDesktop, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
close_desktop = bind(u.CloseDesktop, w.BOOL, w.HANDLE)
object_info = bind(
    u.GetUserObjectInformationW,
    w.BOOL,
    w.HANDLE,
    c.c_int,
    c.c_void_p,
    w.DWORD,
    c.POINTER(w.DWORD),
)
session_info = bind(
    wts.WTSQuerySessionInformationW,
    w.BOOL,
    w.HANDLE,
    w.DWORD,
    c.c_int,
    c.POINTER(c.c_void_p),
    c.POINTER(w.DWORD),
)
free_session = bind(wts.WTSFreeMemory, None, c.c_void_p)
get_pid = bind(u.GetWindowThreadProcessId, w.DWORD, w.HWND, c.POINTER(w.DWORD))
open_process = bind(kernel.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
image_name = bind(
    kernel.QueryFullProcessImageNameW,
    w.BOOL,
    w.HANDLE,
    w.DWORD,
    w.LPWSTR,
    c.POINTER(w.DWORD),
)
close_handle = bind(kernel.CloseHandle, w.BOOL, w.HANDLE)
client_rect = bind(u.GetClientRect, w.BOOL, w.HWND, c.POINTER(w.RECT))
gdi = c.WinDLL("gdi32", use_last_error=True)
create_dc = bind(gdi.CreateCompatibleDC, w.HDC, w.HDC)
delete_dc = bind(gdi.DeleteDC, w.BOOL, w.HDC)
create_bitmap = bind(
    gdi.CreateDIBSection,
    w.HBITMAP,
    w.HDC,
    c.c_void_p,
    w.UINT,
    c.POINTER(c.c_void_p),
    w.HANDLE,
    w.DWORD,
)
select_object = bind(gdi.SelectObject, w.HANDLE, w.HDC, w.HANDLE)
delete_object = bind(gdi.DeleteObject, w.BOOL, w.HANDLE)
print_window = bind(u.PrintWindow, w.BOOL, w.HWND, w.HDC, w.UINT)
to_screen = bind(u.ClientToScreen, w.BOOL, w.HWND, c.POINTER(w.POINT))
at_point = bind(u.WindowFromPoint, w.HWND, w.POINT)
restore = bind(u.ShowWindow, w.BOOL, w.HWND, c.c_int)
activate_window = bind(u.SetForegroundWindow, w.BOOL, w.HWND)
visible = bind(u.IsWindowVisible, w.BOOL, w.HWND)
minimized = bind(u.IsIconic, w.BOOL, w.HWND)
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
enumerate_windows = bind(u.EnumWindows, w.BOOL, callback, w.LPARAM)
ancestor = bind(u.GetAncestor, w.HWND, w.HWND, w.UINT)

KEY_CODES = {
    "Enter": 13,
    "Tab": 9,
    "Backspace": 8,
    "ArrowUp": 38,
    "ArrowDown": 40,
    "ArrowLeft": 37,
    "ArrowRight": 39,
    "Home": 36,
    "End": 35,
    "Escape": 27,
    "PageUp": 33,
    "PageDown": 34,
    "Space": 32,
}


class KeyEvent(c.Structure):
    _fields_ = [
        ("vk", w.WORD),
        ("scan", w.WORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("extra", c.c_size_t),
    ]


class InputPayload(c.Union):
    _fields_ = [
        ("key", KeyEvent),
        ("padding", c.c_byte * (32 if c.sizeof(c.c_void_p) == 8 else 24)),
    ]


class Input(c.Structure):
    _fields_ = [("type", w.DWORD), ("payload", InputPayload)]


class Windows:
    def __init__(self, exe):
        self.exe = exe.casefold()
        u.SetProcessDPIAware()

    def check_session(self):
        # OpenInputDesktop alone can succeed in a disconnected RDP session.
        info, size = c.c_void_p(), w.DWORD()
        # Current server, WTS_CURRENT_SESSION, WTSConnectState.
        if not session_info(None, 0xFFFFFFFF, 8, c.byref(info), c.byref(size)):
            raise Stop("Cannot determine Windows session state.")
        try:
            if not info or size.value != c.sizeof(c.c_int):
                raise Stop("Invalid Windows session state.")
            if c.cast(info, c.POINTER(c.c_int))[0] != 0:  # WTSActive
                raise Locked("No active Windows session.")
        finally:
            free_session(info)
        handle = input_desktop(0, False, 0x0001)  # DESKTOP_READOBJECTS
        if not handle:
            raise Locked("No accessible input desktop.")
        try:
            name = c.create_unicode_buffer(256)
            if not object_info(handle, 2, name, c.sizeof(name), c.byref(size)):
                raise Stop("Cannot identify Windows input desktop.")
            if name.value.casefold() != "default":
                raise Locked("No unlocked interactive session.")
        finally:
            close_desktop(handle)

    def check_apps(self, targets):
        self.check_session()
        if not all(Path(target).is_file() for target in targets):
            raise AppMissing("Approved application unavailable.")

    def screen(self):
        image = ImageGrab.grab()
        return image, image.size

    def activate(self, exe):
        self.exe = exe.casefold()
        matches = []

        @callback
        def visit(hwnd, _):
            if visible(hwnd):
                try:
                    self.verify(hwnd)
                except Stop:
                    return True
                matches.append(hwnd)
                return False
            return True

        enumerate_windows(visit, 0)
        if matches:
            hwnd = matches[0]
            if minimized(hwnd):
                restore(hwnd, 9)
            activate_window(hwnd)
        else:
            subprocess.Popen(
                [exe],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def identity(self, hwnd):
        pid = w.DWORD()
        if not hwnd or not get_pid(hwnd, c.byref(pid)):
            raise AppMissing("No interactive foreground window.")
        process = open_process(0x1000, False, pid.value)
        if not process:
            raise Stop("Cannot identify the foreground application.")
        try:
            path = c.create_unicode_buffer(32768)
            size = w.DWORD(len(path))
            if not image_name(process, 0, path, c.byref(size)):
                raise AppMissing("Cannot verify the foreground application.")
            return pid.value, path.value
        finally:
            close_handle(process)

    def app_path(self, focus):
        pid, path = self.identity(focus[1])
        return path.casefold() if pid == focus[0] else None

    def verify(self, hwnd):
        pid, path = self.identity(hwnd)
        actual = path if Path(self.exe).is_absolute() else Path(path).name
        if actual.casefold() != self.exe:
            raise AppMissing("The approved Windows application must remain in front.")
        return pid

    def foreground(self):
        self.check_session()
        hwnd = foreground()
        if not hwnd:
            return None, None
        pid = w.DWORD()
        if not get_pid(hwnd, c.byref(pid)):
            raise AppMissing("Cannot identify the foreground application.")
        return pid.value, hwnd

    def current(self):
        self.check_session()
        hwnd = foreground()
        if not hwnd or not visible(hwnd) or minimized(hwnd):
            raise AppMissing("No visible foreground window.")
        pid = self.verify(hwnd)
        pos, rect = w.POINT(), w.RECT()
        if not (client_rect(hwnd, c.byref(rect)) and to_screen(hwnd, c.byref(pos))):
            raise Stop("No usable window bounds.")
        return Window(pid, hwnd, pos.x, pos.y, rect.right, rect.bottom)

    def check_point(self, x, y, win):
        if ancestor(at_point(w.POINT(x, y)), 2) != win.handle:
            raise Stop("Target point may be obscured.")

    def capture(self, handle):
        # Ask the app to render its client area into a private, top-down DIB.
        # A screen copy can include an overlapping window.
        rect = w.RECT()
        if not client_rect(handle, c.byref(rect)):
            raise Stop("No usable window bounds.")
        width, height = rect.right, rect.bottom
        if width <= 0 or height <= 0 or width * height > 32_000_000:
            raise Stop("Unsupported window size.")
        # BITMAPINFOHEADER with one plane, 32 bits per pixel and BI_RGB.
        header = (w.DWORD * 10)(40, width, -height, 1 | (32 << 16))
        bits = c.c_void_p()
        dc = create_dc(None)
        if not dc:
            raise Stop("Could not allocate window capture.")
        bitmap = None
        try:
            bitmap = create_bitmap(dc, header, 0, c.byref(bits), None, 0)
            if not bitmap or not bits.value or not select_object(dc, bitmap):
                raise Stop("Could not allocate window bitmap.")
            if not print_window(
                handle, dc, 0x1 | 0x2
            ):  # CLIENTONLY | RENDERFULLCONTENT
                raise Stop("Could not capture the approved window.")
            return Image.frombytes(
                "RGB",
                (width, height),
                c.string_at(bits, width * height * 4),
                "raw",
                "BGRX",
            )
        finally:
            delete_dc(dc)
            if bitmap:
                delete_object(bitmap)

    def move(self, x, y):
        if not u.SetCursorPos(x, y):
            raise Stop("Mouse move failed.")

    def click(self, x, y, right, double):
        for i in range(2 if double else 1):
            if i:
                time.sleep(0.05)
            for flag in (8, 16) if right else (2, 4):
                u.mouse_event(flag, 0, 0, 0, 0)

    def scroll(self, dx, dy):
        if dy:
            u.mouse_event(0x800, 0, 0, -dy, 0)
        if dx:
            u.mouse_event(0x1000, 0, 0, dx, 0)

    def send(self, vk, scan, flags):
        pair = (Input * 2)(
            *[
                Input(1, InputPayload(key=KeyEvent(vk, scan, flags | extra, 0, 0)))
                for extra in (0, 2)
            ]
        )
        if u.SendInput(2, pair, c.sizeof(Input)) != 2:
            raise Stop("Keyboard input failed.")

    def handles(self):
        handles = set()

        @callback
        def visit(hwnd, _):
            handles.add(hwnd)
            return True

        if not enumerate_windows(visit, 0):
            raise Stop("Could not verify window list.")
        return handles

    def shortcut(self, letter):
        key = ord(letter.upper())
        events = (Input * 4)(
            *[
                Input(1, InputPayload(key=KeyEvent(vk, 0, flags, 0, 0)))
                for vk, flags in ((17, 0), (key, 0), (key, 2), (17, 2))
            ]
        )
        sent = u.SendInput(4, events, c.sizeof(Input))
        if sent != 4:
            if sent:
                u.SendInput(2, (Input * 2)(events[2], events[3]), c.sizeof(Input))
            raise Stop("Keyboard input failed.")

    def key(self, name):
        self.send(KEY_CODES[name], 0, 0)

    def type_text(self, text):
        raw = text.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            self.send(0, int.from_bytes(raw[i : i + 2], "little"), 4)
