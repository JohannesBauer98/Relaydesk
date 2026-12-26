"""Local macOS check using two transparent windows owned by this process."""

import os

import AppKit
import ApplicationServices as AX

from agent.platforms.macos.driver import _window_id_reader


def check():
    read_id = _window_id_reader()
    assert read_id is not None, "macOS does not provide focused window ID lookup"
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    app.finishLaunching()
    owner = AX.AXUIElementCreateApplication(os.getpid())
    windows = []
    try:
        for _ in range(2):
            window = (
                AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                    ((50, 50), (240, 80)),
                    AppKit.NSWindowStyleMaskTitled,
                    AppKit.NSBackingStoreBuffered,
                    False,
                )
            )
            window.setReleasedWhenClosed_(False)
            windows.append(window)
            window.setAlphaValue_(0)
            window.setIgnoresMouseEvents_(True)
            window.orderBack_(None)
        assert windows[0].frame() == windows[1].frame()
        assert windows[0].windowNumber() != windows[1].windowNumber()
        for window in (windows[0], windows[1], windows[0]):
            window.makeKeyWindow()
            AppKit.NSRunLoop.currentRunLoop().runUntilDate_(
                AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.1)
            )
            error, focused = AX.AXUIElementCopyAttributeValue(
                owner, AX.kAXFocusedWindowAttribute, None
            )
            assert not error and focused is not None
            assert read_id(focused, None) == (0, window.windowNumber())
    finally:
        for window in windows:
            window.close()
    print("Verified focused window IDs for identical macOS window bounds")


if __name__ == "__main__":
    check()
