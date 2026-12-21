"""Probe the exact process that captures windows and posts input."""


def checks():
    import ApplicationServices as ax
    import Quartz as cg

    session = cg.CGSessionCopyCurrentDictionary() or {}
    return {
        "Screen Recording": bool(cg.CGPreflightScreenCaptureAccess()),
        "Accessibility": bool(ax.AXIsProcessTrusted()),
        "Mouse and keyboard control": bool(cg.CGPreflightPostEventAccess()),
        "Unlocked session": bool(
            session.get(cg.kCGSessionOnConsoleKey)
            and not session.get("CGSSessionScreenIsLocked")
        ),
    }
