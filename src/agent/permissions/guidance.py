"""Local, display-only instructions for desktop diagnostics."""

CONTROL = "Allow the worker host in Privacy & Security > Accessibility."
GUIDANCE = {
    "Accessibility": CONTROL,
    "Mouse and keyboard control": CONTROL,
    "Screen Recording": "Allow the worker host in Privacy & Security > Screen Recording.",
    "Unlocked session": "Unlock the Mac and keep the agent session active.",
    "Running without elevation": "Quit Relaydesk and reopen it as a standard user without Run as administrator.",
    "Active, unlocked Windows desktop": "Sign in and unlock the desktop in the session running Relaydesk.",
    "Local X11 session (no Wayland)": "Save your work, sign out and choose a local X11 session at sign-in.",
    "xdotool installed": "Use your distribution's package manager to install xdotool at /usr/bin/xdotool.",
    "X11 window activation": "Use an EWMH window manager that supports _NET_ACTIVE_WINDOW.",
    "XComposite window capture": "Use an X11 server with the Composite extension enabled.",
    "XTEST input": "Use an X11 server with the XTEST extension enabled.",
    "Unlocked session with loginctl and xdotool": (
        "Unlock the local X11 desktop. Check that logind is running and loginctl and xdotool are installed."
    ),
}
