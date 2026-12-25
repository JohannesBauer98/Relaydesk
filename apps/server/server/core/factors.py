"""One-time authenticators. Callers hold the user row lock until commit."""

import secrets

import pyotp

from server.core.database import digest
from server.core.storage import cipher


def counter(encrypted, code):
    if not code.isascii() or not code.isdigit() or len(code) != 6:
        return None
    try:
        return pyotp.TOTP(
            cipher().decrypt(encrypted).decode()
        ).verify_and_get_timecode(code, valid_window=1)
    except pyotp.exceptions.OTPVerificationError:
        return None


def consume(c, row, code):
    if not row["totp"]:
        return True
    value = counter(row["totp"], code)
    if value is not None and value > row["last_counter"]:
        c.execute("UPDATE users SET last_counter=%s WHERE id=%s", (value, row["id"]))
        return True
    hashed = digest(code)
    if any(secrets.compare_digest(hashed, stored) for stored in row["recovery_codes"]):
        c.execute(
            "UPDATE users SET recovery_codes=array_remove(recovery_codes,%s) WHERE id=%s",
            (hashed, row["id"]),
        )
        return True
    return False
