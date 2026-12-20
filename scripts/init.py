"""Generate per-installation secrets once. No overwrites, no passwords on stdout."""

import base64
import os
import secrets
from pathlib import Path

os.umask(0o077)
root = Path(os.environ.get("RELAYDESK_CONFIG", ".relaydesk"))
root.mkdir(mode=0o700, exist_ok=True)
db, app = root / "database.env", root / "app.env"
if db.exists() != app.exists():
    raise SystemExit("Partial config. Restore the original pair before continuing.")
if not db.exists():
    with db.open("x") as f:
        f.write(
            "POSTGRES_USER=relaydesk\nPOSTGRES_DB=relaydesk\nPOSTGRES_PASSWORD="
            + secrets.token_urlsafe(36)
            + "\n"
        )
    with app.open("x") as f:
        f.write(
            "HOOK_MASTER="
            + secrets.token_urlsafe(48)
            + "\nBOOTSTRAP_PASSWORD="
            + secrets.token_urlsafe(24)
            + "\n"
        )
runtime = root / "runtime.env"
if not runtime.exists():
    with runtime.open("x") as f:
        f.write("APP_DB_PASSWORD=" + secrets.token_urlsafe(36) + "\n")
if not any(
    line.startswith("OPENAI_STORAGE_KEY=") for line in runtime.read_text().splitlines()
):
    storage_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    with runtime.open("a") as f:
        f.write(f"\nOPENAI_STORAGE_KEY={storage_key}\n")
print(f"Configuration ready. First login: admin, BOOTSTRAP_PASSWORD in {app}")
