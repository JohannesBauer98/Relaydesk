"""Deployment mailboxes. Keep credentials out of state and audit records."""

import json
from typing import Literal

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr

from server.auth import organization
from server.core.audit import audit
from server.core.database import digest, one, pool
from server.core.storage import cipher
from server.integrations import mail

router = APIRouter()
FIELDS = {
    "imap": ("IMAP_HOST", "IMAP_PORT", "IMAP_USERNAME"),
    "graph": ("GRAPH_TENANT_ID", "GRAPH_CLIENT_ID", "GRAPH_MAILBOX"),
}
SECRET = {"imap": "IMAP_PASSWORD", "graph": "GRAPH_CLIENT_SECRET"}


def load(c, *, lock=False, edit=False):
    row = one(
        c,
        "SELECT revision,encrypted_accounts FROM mail_settings"
        + (" FOR UPDATE" if edit else " FOR SHARE" if lock else ""),
    )
    if row["encrypted_accounts"]:
        try:
            saved = json.loads(cipher().decrypt(row["encrypted_accounts"]))
        except InvalidToken:
            raise mail.MailError("Restore the original storage key.") from None
        return row["revision"], saved["default"], saved["accounts"]
    return row["revision"], "", {}


def public_fields(settings):
    provider = settings["PROVIDER"].strip().lower()
    return {
        key.lower(): settings.get(key, "").strip()
        for key in ("LABEL", *FIELDS[provider])
    }


class Connection(BaseModel, extra="forbid"):
    label: str = Field(max_length=100)
    secret: SecretStr | None = Field(default=None, max_length=4096)


class Imap(Connection):
    provider: Literal["imap"]
    imap_host: str = Field(max_length=253, pattern=r"^[a-zA-Z0-9._:-]+$")
    imap_port: str = Field(default="993", pattern=r"^[0-9]{1,5}$")
    imap_username: str = Field(max_length=320)


class Graph(Connection):
    provider: Literal["graph"]
    graph_tenant_id: str = Field(max_length=36)
    graph_client_id: str = Field(max_length=36)
    graph_mailbox: str = Field(max_length=320)


class MailChange(BaseModel, extra="forbid"):
    revision: int = Field(ge=0)
    id: str | None = None
    connection: Imap | Graph | None


def prepare(data, previous):
    settings = {
        k.upper(): v.strip() for k, v in data.model_dump(exclude={"secret"}).items()
    }
    if not settings["LABEL"] or any(
        any(ch in value for ch in "\x00\r\n") for value in settings.values()
    ):
        raise HTTPException(422, "Enter a mailbox name and valid connection details.")
    key = SECRET[data.provider]
    if data.secret is None:
        # Never forward a stored credential to a changed endpoint or principal.
        if (
            not previous
            or previous["PROVIDER"] != data.provider
            or any(settings[k] != previous[k] for k in FIELDS[data.provider])
        ):
            raise HTTPException(422, "Enter the secret for this connection.")
        settings[key] = previous[key]
    else:
        settings[key] = data.secret.get_secret_value()
    with mail.account(settings):
        if not mail.provider() or any(ch in settings[key] for ch in "\x00\r\n"):
            raise HTTPException(
                422, "Check mailbox details, credentials, port or Microsoft IDs."
            )
        return mail.identity(), settings


@router.put("/settings/mail")
def update_mail(data: MailChange, u=Depends(organization)):
    with pool.connection() as c:
        try:
            revision, default, accounts = load(c, edit=True)
        except mail.MailError as exc:
            raise HTTPException(409, str(exc)) from None
        if data.revision != revision or (
            data.id is not None and data.id not in accounts
        ):
            raise HTTPException(
                409, "Mailbox settings changed. Close this dialog and refresh."
            )
        previous = accounts.pop(data.id, None)
        identity = ""
        if data.connection:
            identity, settings = prepare(data.connection, previous)
            if identity in accounts:
                raise HTTPException(409, "This mailbox is already connected.")
            accounts[identity] = settings
        elif not previous:
            raise HTTPException(422, "Select a mailbox to disconnect.")
        if data.id == default or (not default and len(accounts) == 1 and not previous):
            default = identity
        payload = json.dumps(dict(default=default, accounts=accounts)).encode()
        c.execute(
            "UPDATE mail_settings SET encrypted_accounts=%s, revision=revision+1",
            (cipher().encrypt(payload),),
        )
        # Invalidate outstanding leases without losing the delivery cursor.
        c.execute(
            """UPDATE mail_feed SET lease=NULL,next_at=now(),checked_at=NULL,error=NULL
               WHERE mailbox IN (%s,%s)""",
            (data.id, identity),
        )
        audit(
            c,
            u["username"],
            "settings.mail",
            identity or data.id,
            previous=data.id,
            disconnected=not identity,
            secret_changed=bool(data.connection and data.connection.secret is not None),
        )
        return {"revision": revision + 1, "id": identity or None}


def decrypt_connection(encrypted):
    try:
        return json.loads(cipher().decrypt(encrypted))
    except InvalidToken:
        raise mail.MailError("Restore the original storage key.") from None


def workflow_connection(c, wid, data, user):
    """Resolve a workflow-owned account or fall back to a legacy shared inbox."""
    current = c.execute(
        """SELECT mailbox,encrypted_connection,connection_revision
           FROM mail_feed WHERE workflow_id=%s FOR UPDATE""", (wid,)
    ).fetchone()
    if not data.connection:
        if current:
            if data.mailbox != current["mailbox"]:
                raise HTTPException(409, "Remove the current rule before switching to a shared mailbox.")
            return data.mailbox, None
        return None, None
    if not user["org_admin"]:
        raise HTTPException(403, "Organization administrator required")
    revision = current["connection_revision"] if current else None
    if data.connection_revision != revision or (current and current["mailbox"] != data.mailbox):
        raise HTTPException(409, "Mailbox changed. Refresh the workflow.")
    previous = decrypt_connection(current["encrypted_connection"]) if current else None
    identity, settings = prepare(data.connection, previous)
    key = digest(f"workflow:{wid}:{identity}")
    if settings == previous:
        return key, None
    return key, cipher().encrypt(json.dumps(settings).encode())


def save_connection(c, wid, key, encrypted):
    # Reject outstanding poll results. Retain the cursor only for the same inbox.
    c.execute(
        """INSERT INTO mail_feed(workflow_id,mailbox,encrypted_connection)
           VALUES (%s,%s,%s) ON CONFLICT(workflow_id) DO UPDATE SET
           mailbox=excluded.mailbox,encrypted_connection=excluded.encrypted_connection,
           connection_revision=mail_feed.connection_revision+1,
           cursor=CASE WHEN mail_feed.mailbox=excluded.mailbox THEN mail_feed.cursor END,
           lease=NULL,next_at=now(),checked_at=NULL,error=NULL""",
        (wid, key, encrypted),
    )
