"""Transactional triggers for the shared run queue. All stored instants are UTC."""

import logging
import os
import re
from datetime import timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cronsim import CronSim, CronSimError
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from . import mail
from .auth import admin
from .db import FLOW, audit, digest, one, pool, token
from .queueing import Run, enqueue

router = APIRouter()
logger = logging.getLogger(__name__)


class Trigger(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    enabled: Literal[True]


class Remove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Literal[False]


class Schedule(Trigger):
    cron: str = Field(min_length=1, max_length=100)
    timezone: str = Field(min_length=1, max_length=80)
    input: str = Field(min_length=1, max_length=2000)


class Email(Trigger):
    sender: str = Field(min_length=3, max_length=254)
    subject: str = Field(default="", max_length=180)
    input_mode: Literal["fixed", "subject"]
    input: str = Field(default="", max_length=2000)


def next_slot(expression, zone, after):
    if len(expression.split()) != 5:
        raise HTTPException(422, "Use five cron fields, from minute through weekday")
    try:
        start = after.astimezone(ZoneInfo(zone))
        return next(CronSim(expression, start)).astimezone(timezone.utc)
    except (
        CronSimError,
        ValueError,
        ZoneInfoNotFoundError,
        StopIteration,
        OverflowError,
    ):
        raise HTTPException(422, "Invalid cron expression or IANA time zone") from None


def locked_workflow(c, wid):
    return one(
        c,
        """SELECT s.kind,clock_timestamp() AS instant FROM workflows w
        JOIN skills s ON w.skill_id=s.id WHERE w.id=%s FOR UPDATE OF w""",
        wid,
    )


def validate_input(flow, value):
    if not value or (flow["kind"] == "google" and len(value) > 300):
        raise HTTPException(422, "Supply an input (up to 300 characters for Google)")


@router.post("/workflows/{wid}/schedule")
def schedule(wid: int, data: Schedule | Remove, u=Depends(admin)):
    with pool.connection() as c:
        flow = locked_workflow(c, wid)
        before = c.execute(
            "SELECT cron,timezone FROM schedules WHERE workflow_id=%s", (wid,)
        ).fetchone()
        if not data.enabled:
            c.execute("DELETE FROM schedules WHERE workflow_id=%s", (wid,))
            audit(c, u["username"], "schedule.removed", wid, before=before, after=None)
            return {"enabled": False}
        validate_input(flow, data.input)
        due = next_slot(data.cron, data.timezone, flow["instant"])
        c.execute(
            """INSERT INTO schedules(workflow_id,cron,timezone,input,next_at)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT(workflow_id) DO UPDATE SET
            cron=excluded.cron,timezone=excluded.timezone,input=excluded.input,
            next_at=excluded.next_at,error=NULL""",
            (wid, data.cron, data.timezone, data.input, due),
        )
        audit(
            c,
            u["username"],
            "schedule.saved",
            wid,
            before=before,
            after=data.model_dump(include={"cron", "timezone"}),
        )
        return one(c, f"SELECT {FLOW} FROM workflows WHERE id=%s", wid)["schedule"]


@router.post("/workflows/{wid}/email")
def email(wid: int, data: Email | Remove, u=Depends(admin)):
    with pool.connection() as c:
        flow = locked_workflow(c, wid)
        before = c.execute(
            "SELECT input_mode FROM email_rules WHERE workflow_id=%s", (wid,)
        ).fetchone()
        if not data.enabled:
            c.execute("DELETE FROM email_rules WHERE workflow_id=%s", (wid,))
            audit(c, u["username"], "email.removed", wid, before=before, after=None)
            return {"enabled": False}
        if not mail.provider():
            raise HTTPException(409, "Configure a mailbox on the server first")
        if not c.execute(
            "SELECT checked_at FROM mail_feed WHERE mailbox=%s AND checked_at IS NOT NULL",
            (mail.identity(),),
        ).fetchone():
            raise HTTPException(
                409, "Wait for the first successful mailbox check. See Settings."
            )
        if not re.fullmatch(r"[^\s,;<>@]+@[^\s,;<>@]+", data.sender):
            raise HTTPException(422, "Enter one exact sender address")
        if data.input_mode == "fixed":
            validate_input(flow, data.input)
        c.execute(
            """INSERT INTO email_rules(workflow_id,mailbox,sender,subject,input_mode,input)
             VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(workflow_id) DO UPDATE SET
             mailbox=excluded.mailbox,sender=excluded.sender,subject=excluded.subject,
             input_mode=excluded.input_mode,input=excluded.input,armed_at=clock_timestamp(),error=NULL""",
            (
                wid,
                mail.identity(),
                data.sender.casefold(),
                data.subject,
                data.input_mode,
                data.input if data.input_mode == "fixed" else "",
            ),
        )
        audit(
            c,
            u["username"],
            "email.saved",
            wid,
            before=before,
            after=data.model_dump(include={"input_mode"}),
        )
        return one(c, f"SELECT {FLOW} FROM workflows WHERE id=%s", wid)["email"]


def resume(c, wid):
    # A pause is intentional. Skip events that occurred during it.
    row = c.execute(
        "SELECT cron,timezone,clock_timestamp() AS instant FROM schedules WHERE workflow_id=%s",
        (wid,),
    ).fetchone()
    if row:
        c.execute(
            "UPDATE schedules SET next_at=%s,error=NULL WHERE workflow_id=%s",
            (next_slot(row["cron"], row["timezone"], row["instant"]), wid),
        )
    c.execute(
        "UPDATE email_rules SET armed_at=clock_timestamp(),error=NULL WHERE workflow_id=%s",
        (wid,),
    )


def dispatch_schedules():
    # Consistent lock order with pause and configuration: workflow first.
    # Limit batches so another replica can independently drain later rows.
    with pool.connection() as c:
        rows = c.execute("""SELECT s.workflow_id,now() AS instant FROM schedules s
             JOIN workflows w ON w.id=s.workflow_id
             WHERE w.enabled AND s.next_at<=now() ORDER BY s.next_at,w.id LIMIT 50
             FOR UPDATE OF w SKIP LOCKED""").fetchall()
        for row in rows:
            wid = row["workflow_id"]
            # Recheck the schedule after acquiring the parent lock, since an
            # edit may have committed between the query snapshot and the lock.
            current = c.execute(
                "SELECT * FROM schedules WHERE workflow_id=%s AND next_at<=now()",
                (wid,),
            ).fetchone()
            if not current:
                continue
            slot = current["next_at"]
            following = next_slot(current["cron"], current["timezone"], row["instant"])
            error = None
            try:
                enqueue(
                    c,
                    wid,
                    Run(input=current["input"]),
                    f"schedule:{wid}",
                    f"@schedule:{int(slot.timestamp())}",
                    source="schedule",
                )
            except HTTPException as exc:
                error = exc.detail
                audit(c, "system", "schedule.skipped", wid, reason=error)
            c.execute(
                "UPDATE schedules SET next_at=%s,error=%s WHERE workflow_id=%s",
                (following, error, wid),
            )


def mail_status(c):
    provider = mail.provider()
    status = {"mail_provider": provider, "mail_checked_at": None, "mail_error": None}
    if not provider:
        if os.getenv("MAIL_PROVIDER", "").strip():
            status["mail_error"] = "Incomplete or unsupported mailbox configuration"
        return status
    record = c.execute(
        "SELECT checked_at,error FROM mail_feed WHERE mailbox=%s", (mail.identity(),)
    ).fetchone()
    if record:
        status.update(mail_checked_at=record["checked_at"], mail_error=record["error"])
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
    if not mail.provider():
        return
    identity = mail.identity()
    marker = token()
    # Claim the inbox for a bounded period, with no transaction open during
    # network requests. Expired pollers cannot commit a stale cursor.
    with pool.connection() as c:
        row = c.execute(
            """UPDATE mail_feed SET lease=%s,next_at=now()+interval '3 minutes',
            cursor=CASE WHEN mailbox=%s THEN cursor END,
            checked_at=CASE WHEN mailbox=%s THEN checked_at END,
            error=CASE WHEN mailbox=%s THEN error END,mailbox=%s
            WHERE next_at<=now() OR mailbox IS DISTINCT FROM %s
            RETURNING cursor,error""",
            (marker, identity, identity, identity, identity, identity),
        ).fetchone()
        if not row:
            return
        c.execute(
            """UPDATE email_rules SET error='Mailbox changed. Review and save the rule again.'
                  WHERE mailbox<>%s AND error IS NULL""",
            (identity,),
        )
    try:
        messages, cursor = mail.fetch(row["cursor"])
        with pool.connection() as c:
            if not c.execute(
                "SELECT lease FROM mail_feed WHERE lease=%s FOR UPDATE", (marker,)
            ).fetchone():
                return
            deliver(c, identity, messages)
            delay = 5 if cursor.get("more") else 60
            c.execute(
                """UPDATE mail_feed SET cursor=%s,checked_at=now(),error=NULL,lease=NULL,
                next_at=now()+%s*interval '1 second'""",
                (Jsonb(cursor), delay),
            )
            if row["error"]:
                audit(c, "system", "mail.recovered", "inbox")
    except Exception as exc:
        # Never log message contents, provider payloads or credentials.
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
                audit(c, "system", "mail.failed", "inbox")
