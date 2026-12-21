"""Windows read-only interactive session checks."""

import ctypes as c
from ctypes import wintypes as w

from relaydesk_client.errors import Stop


def standard_user() -> bool:
    """Fail closed if Windows cannot confirm a non-elevated process token."""
    try:
        kernel = c.WinDLL("kernel32", use_last_error=True)
        security = c.WinDLL("advapi32", use_last_error=True)
        process = kernel.GetCurrentProcess
        process.restype = w.HANDLE
        open_token = security.OpenProcessToken
        open_token.argtypes = (w.HANDLE, w.DWORD, c.POINTER(w.HANDLE))
        open_token.restype = w.BOOL
        query = security.GetTokenInformation
        query.argtypes = (w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD))
        query.restype = w.BOOL
        close = kernel.CloseHandle
        close.argtypes = (w.HANDLE,)
        close.restype = w.BOOL
        token = w.HANDLE()
        if not open_token(process(), 0x0008, c.byref(token)):  # TOKEN_QUERY
            return False
        try:
            elevated, size = w.DWORD(1), w.DWORD()
            return bool(
                query(token, 20, c.byref(elevated), c.sizeof(elevated), c.byref(size))
                and size.value == c.sizeof(elevated)  # TokenElevation
                and elevated.value == 0
            )
        finally:
            close(token)
    except (AttributeError, OSError):
        return False


def checks() -> dict[str, bool]:
    from .driver import Windows

    try:
        Windows("").check_session()
        unlocked = True
    except (Stop, OSError):
        unlocked = False
    return {
        "Running without elevation": standard_user(),
        "Active, unlocked Windows desktop": unlocked,
    }
