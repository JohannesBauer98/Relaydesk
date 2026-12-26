"""Transactional triggers for the shared run queue. All stored instants are UTC."""

import logging

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from relaydesk_diagnostics import event

from server.core.audit import audit
from server.core.database import digest, pool, token
from server.integrations import mail, mail_settings
from server.runs.queueing import Run, enqueue

logger = logging.getLogger(__name__)


def mail_status(c, org=False, *, visible):
    status = dict(
        mail_provider=None,
        mail_checked_at=None,
        mail_error=None,
        mailboxes=[],
    )
    if not visible:
        return status
    try:
        revision, default, accounts = mail_settings.load(c)
        if org:
            status["mail_revision"] = revision
    except mail.MailError as exc:
        status["mail_error"] = str(exc)
        return status
    feeds = {
        row["mailbox"]: row
        for row in c.execute(
            """SELECT mailbox,workflow_id,checked_at,error,encrypted_connection,connection_revision
               FROM mail_feed WHERE mailbox=ANY(%s) OR workflow_id IS NOT NULL""",
            (list(accounts),),
        )
    }
    for key, settings in accounts.items():
        record = feeds.get(key, {})
        checked_at, error = record.get("checked_at"), record.get("error")
        with mail.account(settings):
            provider = mail.provider()
            if key == default:
                status.update(
                    mail_provider=provider,
                    mail_checked_at=checked_at,
                    mail_error=error,
                )
            box = dict(
                id=key, label=mail.label(), provider=provider,
                checked_at=checked_at, error=error,
            )
            if org:
                box["connection"] = mail_settings.public_fields(settings)
            status["mailboxes"].append(box)
    for record in feeds.values():
        if record["workflow_id"] is None:
            continue
        record["id"] = record.pop("mailbox")
        try:
            settings = mail_settings.decrypt_connection(record.pop("encrypted_connection"))
        except mail.MailError as exc:
            status["mail_error"] = str(exc)
            continue
        record.update(label=settings["LABEL"], provider=settings["PROVIDER"])
        if org:
            record["connection"] = mail_settings.public_fields(settings)
        status["mailboxes"].append(record)
    return status


def deliver(c, identity, messages):
    if not messages:
        return
    by_sender = {}
    for message in messages:
        by_sender.setdefault(message["sender"].strip().casefold(), []).append(message)
    # Lock eligible workflows in a deterministic order, never across I/O.
    rows = c.execute(
        """SELECT e.* FROM email_rules e JOIN workflows w ON w.id=e.workflow_id
        WHERE w.enabled AND e.mailbox=%s AND e.sender=ANY(%s) ORDER BY w.id
        FOR SHARE OF w,e""",
        (identity, list(by_sender)),
    ).fetchall()
    for rule in rows:
        wid = rule["workflow_id"]
        for message in by_sender[rule["sender"]]:
            if message["received"] < rule["armed_at"]:
                continue
            subject = " ".join(message["subject"].replace("\x00", "").split())
            if rule["subject"].casefold() not in subject.casefold():
                continue
            value = subject if rule["input_mode"] == "subject" else rule["input"]
            error = None
            if not value or len(value) > 2000:
                error = "Empty or oversized email subject. Check the original message."
            else:
                try:
                    enqueue(
                        c,
                        wid,
                        Run(input=value),
                        f"email:{wid}",
                        "@mail:" + digest(identity + ":" + message["id"]),
                        source="email",
                    )
                except HTTPException as exc:
                    error = exc.detail
            if error:
                audit(c, "system", "email.skipped", wid, reason=error)
            c.execute(
                "UPDATE email_rules SET error=%s WHERE workflow_id=%s", (error, wid)
            )


def poll_mail():
    with pool.connection() as c:
        revision, _, accounts = mail_settings.load(c)
        due = c.execute(
            "SELECT mailbox FROM mail_feed WHERE workflow_id IS NOT NULL AND next_at<=now()"
        ).fetchall()
    for feed in due:
        poll_inbox(feed["mailbox"], None)
    for identity, settings in accounts.items():
        with mail.account(settings):
            poll_inbox(identity, revision)


def poll_inbox(identity, revision):
    marker = token()
    # Claim the inbox for a bounded period, with no transaction open during
    # network requests. Expired pollers cannot commit a stale cursor.
    with pool.connection() as c:
        if revision is not None:
            if c.execute("SELECT revision FROM mail_settings FOR SHARE").fetchone()["revision"] != revision:
                return
            c.execute(
                "INSERT INTO mail_feed(mailbox) VALUES(%s) ON CONFLICT DO NOTHING",
                (identity,),
            )
        row = c.execute(
            """UPDATE mail_feed SET lease=%s,next_at=now()+interval '3 minutes'
               WHERE mailbox=%s AND next_at<=now() RETURNING cursor,error,workflow_id,encrypted_connection""",
            (marker, identity),
        ).fetchone()
        if not row:
            return
    try:
        if revision is None:
            with mail.account(mail_settings.decrypt_connection(row["encrypted_connection"])):
                messages, cursor = mail.fetch(row["cursor"])
        else:
            messages, cursor = mail.fetch(row["cursor"])
        with pool.connection() as c:
            # Follow the same workflow -> feed lock order as edits and deletion.
            if revision is None:
                c.execute("SELECT id FROM workflows WHERE id=%s FOR SHARE", (row["workflow_id"],))
            if not c.execute(
                "SELECT lease FROM mail_feed WHERE lease=%s FOR UPDATE", (marker,)
            ).fetchone():
                return
            deliver(c, identity, messages)
            delay = 5 if cursor.get("more") else 60
            c.execute(
                """UPDATE mail_feed SET cursor=%s,checked_at=now(),error=NULL,lease=NULL,
                next_at=now()+%s*interval '1 second' WHERE lease=%s""",
                (Jsonb(cursor), delay, marker),
            )
            if row["error"]:
                audit(c, "system", "mail.recovered", identity)
    except Exception as exc:
        # Never log message contents, provider payloads or credentials.
        event("BACKGROUND_FAILED", "WARN", phase="poll_mail", exc=exc)
        logger.warning("Inbox poll failed (%s)", type(exc).__name__)
        safe = isinstance(exc, mail.MailError)
        reason = (
            str(exc)
            if safe
            else "Inbox check failed. Verify configuration and connectivity."
        )
        delay = min(3600, max(5, getattr(exc, "retry_after", 60)))
        with pool.connection() as c:
            changed = c.execute(
                """UPDATE mail_feed SET error=%s,lease=NULL,
                       next_at=now()+%s*interval '1 second' WHERE lease=%s""",
                (reason, delay, marker),
            )
            if changed.rowcount and not row["error"]:
                audit(c, "system", "mail.failed", identity)
