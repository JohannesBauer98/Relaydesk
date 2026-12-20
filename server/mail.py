"""Read one bounded inbox page. The caller commits the cursor with queued runs."""

import hashlib
import imaplib
import json
from contextlib import contextmanager
from contextvars import ContextVar
import os
import re
import ssl
import threading
import time
from datetime import UTC, datetime
from email import policy
from email.parser import BytesHeaderParser
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx

PAGE_SIZE = 100
TIMEOUT = 8
GRAPH = "https://graph.microsoft.com"
_token_lock = threading.Lock()
_access = ("", 0.0, "")


class MailError(Exception):
    """Fixed diagnostic only. Never copy response bodies, headers or URLs here."""

    def __init__(self, message, retry_after=60):
        super().__init__(message)
        self.retry_after = retry_after


_account = ContextVar("account", default=None)


@contextmanager
def account(settings):
    token = _account.set(settings)
    try:
        yield
    finally:
        _account.reset(token)


def _raw(key):
    settings = _account.get()
    return os.getenv("MAIL_" + key, "") if settings is None else settings.get(key, "")


def _env(key):
    return _raw(key).strip()


def accounts():
    """Map stable mailbox hashes to isolated, server-only configurations."""
    result = {}
    if identity():
        result[identity()] = None
    try:
        extra = json.loads(os.getenv("MAIL_ACCOUNTS") or "[]")
        if not isinstance(extra, list):
            raise ValueError
        for settings in extra:
            if not isinstance(settings, dict) or not all(
                isinstance(value, str) for value in settings.values()
            ):
                raise ValueError
            with account(settings):
                key = identity()
                if not key or key in result:
                    raise ValueError
                result[key] = settings
    except ValueError:
        raise MailError(
            "Check MAIL_ACCOUNTS for invalid or duplicate mailboxes."
        ) from None
    return result


def provider() -> str | None:
    name = _env("PROVIDER").lower()
    if name == "graph":
        try:
            for field in ("GRAPH_CLIENT_ID", "GRAPH_TENANT_ID"):
                if str(UUID(_env(field))) != _env(field).lower():
                    return None
        except ValueError:
            return None
        if _env("GRAPH_CLIENT_SECRET") and _env("GRAPH_MAILBOX") not in ("", ".", ".."):
            return name
    if name == "imap":
        port = _env("IMAP_PORT") or "993"
        if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
            return None
        if all(_env("IMAP_" + field) for field in ("HOST", "USERNAME", "PASSWORD")):
            return name
    return None


def label():
    return _env("LABEL") or f"{provider().upper()} inbox {identity()[:8]}"


def identity() -> str:
    name = provider()
    if name == "graph":
        source = (name, _env("GRAPH_TENANT_ID").lower(), _env("GRAPH_MAILBOX").lower())
    elif name == "imap":
        source = (
            name,
            _env("IMAP_HOST").lower(),
            _env("IMAP_PORT") or "993",
            _env("IMAP_USERNAME"),
        )
    else:
        return ""
    return hashlib.sha256("\0".join(source).encode()).hexdigest()


def _http_ok(response):
    code = response.status_code
    if code in (429, 503):
        delay = response.headers.get("Retry-After", "")
        retry = min(int(delay), 3600) if re.fullmatch("[0-9]{1,9}", delay) else 60
        raise MailError("Microsoft Graph throttled or unavailable.", max(60, retry))
    if code in (400, 410):
        raise MailError(
            "Microsoft request rejected. Check credentials and delta cursor validity."
        )
    if code in (401, 403):
        raise MailError(
            "Microsoft authorization failed. Check app credentials and mailbox permissions."
        )
    if code != 200:
        raise MailError(
            "Microsoft mail request failed. Check mailbox and service availability."
        )


def _token(client):
    global _access
    tenant, app, secret = (
        _env("GRAPH_" + key) for key in ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET")
    )
    fingerprint = hashlib.sha256(f"{tenant}:{app}:{secret}".encode()).hexdigest()
    with _token_lock:
        now = time.monotonic()
        if _access[0] == fingerprint and _access[1] > now:
            return _access[2]
        response = client.post(
            f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            data={
                "client_id": app,
                "client_secret": secret,
                "grant_type": "client_credentials",
                "scope": GRAPH + "/.default",
            },
        )
        _http_ok(response)
        body = response.json()
        token = body["access_token"]
        _access = (fingerprint, now + int(body.get("expires_in", 0)) - 120, token)
        return token


def _checked_link(url):
    # Continuations may canonicalize mailbox/folder names to object IDs.
    # Confine the bearer token to Microsoft's public Graph delta endpoint.
    if (
        not isinstance(url, str)
        or len(url) > 32768
        or not url.isascii()
        or not url.isprintable()
    ):
        raise MailError("Invalid Graph cursor. Inspect mailbox sync state.")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "graph.microsoft.com"
        or parsed.fragment
        or "\\" in url
        or not parsed.query
        or not re.fullmatch(
            r"/v1\.0/users(?:/[^/]+|\('[^/]*'\))/mailfolders(?:/[^/]+|\('[^/]*'\))/messages/delta(?:\(\))?",
            parsed.path,
            re.IGNORECASE,
        )
    ):
        raise MailError("Unexpected Graph continuation URL. Sync stopped.")
    return url


def _timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise MailError("Mail timestamp lacks time zone.")
    return dt.astimezone(UTC)


def _entry(key, sender, subject, received):
    # A missing sender must never match an exact address rule.
    def clean(value):
        return " ".join(
            (value or "").replace("\0", "").encode("utf-8", "replace").decode().split()
        )

    return {
        "id": key,
        "sender": clean(sender).lower(),
        "subject": clean(subject),
        "received": received,
    }


def _graph(cursor):
    global _access
    start = _timestamp(cursor["since"]) if cursor else datetime.now(UTC)
    if cursor:
        url = _checked_link(cursor["link"])
    else:
        mailbox = quote(_env("GRAPH_MAILBOX"), safe="")
        endpoint = f"{GRAPH}/v1.0/users/{mailbox}/mailFolders/inbox/messages/delta"
        url = httpx.URL(
            endpoint,
            params={
                "changeType": "created",
                "$select": "id,from,subject,receivedDateTime",
                "$filter": "receivedDateTime ge "
                + start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "$top": PAGE_SIZE,
            },
        )
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False) as client:
        response = client.get(
            url,
            headers={
                "Authorization": "Bearer " + _token(client),
                "Prefer": f'IdType="ImmutableId", odata.maxpagesize={PAGE_SIZE}',
            },
        )
        if response.status_code == 401:
            with _token_lock:
                _access = ("", 0.0, "")
        _http_ok(response)
        page = response.json()
    more = "@odata.nextLink" in page
    link = _checked_link(page["@odata.nextLink" if more else "@odata.deltaLink"])
    messages = []
    for item in page["value"]:
        # Delta responses may include tombstones and partial read-state events.
        if "@removed" in item or not item.get("receivedDateTime") or not item.get("id"):
            continue
        received = _timestamp(item["receivedDateTime"])
        if received < start:
            continue
        address = ((item.get("from") or {}).get("emailAddress") or {}).get("address")
        messages.append(_entry(item["id"], address, item.get("subject"), received))
    return messages, {"since": start.isoformat(), "link": link, "more": more}


def _imap_value(connection, name):
    _, data = connection.response(name)
    if not data or not data[0] or not data[0].isdigit():
        raise MailError("IMAP server must provide UIDVALIDITY and UIDNEXT.")
    return int(data[0])


def _imap(cursor):
    with imaplib.IMAP4_SSL(
        _env("IMAP_HOST"),
        int(_env("IMAP_PORT") or "993"),
        ssl_context=ssl.create_default_context(),
        timeout=TIMEOUT,
    ) as connection:
        connection.login(_env("IMAP_USERNAME"), _raw("IMAP_PASSWORD"))
        status, _ = connection.select("INBOX", readonly=True)
        if status != "OK":
            raise MailError("Cannot open IMAP inbox in read-only mode.")
        validity = _imap_value(connection, "UIDVALIDITY")
        next_uid = _imap_value(connection, "UIDNEXT")
        if cursor and (cursor["validity"] != validity or cursor["next"] > next_uid):
            raise MailError(
                "IMAP UIDs changed. Check inbox and reset mailbox sync state."
            )
        start = cursor["next"] if cursor else next_uid
        end = min(start + PAGE_SIZE, next_uid)
        page = {"validity": validity, "next": end, "more": end < next_uid}
        if start == end:
            return [], page
        status, data = connection.uid(
            "FETCH",
            f"{start}:{end - 1}",
            "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])",
        )
        if status != "OK":
            raise MailError("IMAP header fetch failed.")
    messages = []
    for i, row in enumerate(data):
        if not isinstance(row, tuple):
            continue
        meta, raw = row
        # The server may put UID and INTERNALDATE after the header literal.
        if i + 1 < len(data) and isinstance(data[i + 1], bytes):
            meta += b" " + data[i + 1]
        uid = int(re.search(rb"\bUID (\d+)", meta, re.IGNORECASE)[1])
        stamp = re.search(rb'INTERNALDATE "([^"]+)"', meta, re.IGNORECASE)[1].decode(
            "ascii"
        )
        received = parsedate_to_datetime(stamp.replace("-", " ", 2)).astimezone(UTC)
        if not start <= uid < end:
            raise MailError("Unexpected IMAP UID.")
        headers = BytesHeaderParser(policy=policy.default).parsebytes(raw)
        sender = ""
        try:
            values = headers.get_all("From", [])
            if (
                len(values) == 1
                and len(values[0].addresses) == 1
                and not values[0].defects
            ):
                sender = values[0].addresses[0].addr_spec
            subject = str(headers.get("Subject", ""))
        except (ValueError, TypeError, IndexError, AttributeError):
            # One malformed header should not poison the stream.
            continue
        messages.append(_entry(f"{validity}:{uid}", sender, subject, received))
    return messages, page


def fetch(cursor: dict | None) -> tuple[list[dict], dict]:
    name = provider()
    if not name:
        raise MailError("Email reader is not configured.")
    try:
        messages, page = (_graph if name == "graph" else _imap)(cursor)
        messages.sort(key=lambda m: (m["received"], m["id"]))
        return messages, page
    except MailError:
        raise
    except Exception:  # noqa: BLE001 - prevent protocol contents from escaping
        # No raw protocol errors: these can include tokens or user-controlled content.
        raise MailError(
            "Mailbox poll failed. Check credentials, TLS, network and cursor."
        ) from None
