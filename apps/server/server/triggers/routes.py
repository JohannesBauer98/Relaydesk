"""Transactional triggers for the shared run queue. All stored instants are UTC."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from server.auth import admin
from server.core.audit import audit
from server.core.database import FLOW, one, pool
from server.integrations import mail, mail_settings
from server.workflows.repository import locked_workflow

from .schedules import next_slot

router = APIRouter()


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
    mailbox: str | None = Field(default=None, max_length=64)
    connection: mail_settings.Imap | mail_settings.Graph | None = None
    connection_revision: int | None = Field(default=None, ge=0)
    sender: str = Field(min_length=3, max_length=254)
    subject: str = Field(default="", max_length=180)
    input_mode: Literal["fixed", "subject"]
    input: str = Field(default="", max_length=2000)


def validate_input(value):
    if not value:
        raise HTTPException(422, "Supply an input")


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
        validate_input(data.input)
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
    if u["workspace_id"] != 1:
        raise HTTPException(403, "Email triggers are available only in the initial workspace")
    with pool.connection() as c:
        locked_workflow(c, wid)
        before = c.execute(
            "SELECT input_mode FROM email_rules WHERE workflow_id=%s", (wid,)
        ).fetchone()
        if not data.enabled:
            c.execute("DELETE FROM email_rules WHERE workflow_id=%s", (wid,))
            audit(c, u["username"], "email.removed", wid, before=before, after=None)
            return {"enabled": False}
        try:
            mailbox, encrypted = mail_settings.workflow_connection(c, wid, data, u)
            if mailbox is None:
                _, default, accounts = mail_settings.load(c, lock=True)
                mailbox = data.mailbox or default
                if mailbox not in accounts:
                    raise HTTPException(409, "Select a configured mailbox")
                if not c.execute(
                    "SELECT 1 FROM mail_feed WHERE mailbox=%s AND checked_at IS NOT NULL",
                    (mailbox,),
                ).fetchone():
                    raise HTTPException(409, "Wait for the first successful mailbox check")
        except mail.MailError as exc:
            raise HTTPException(409, str(exc)) from None
        if not re.fullmatch(r"[^\s,;<>@]+@[^\s,;<>@]+", data.sender):
            raise HTTPException(422, "Enter one exact sender address")
        if data.input_mode == "fixed":
            validate_input(data.input)
        c.execute(
            """INSERT INTO email_rules(workflow_id,mailbox,sender,subject,input_mode,input)
             VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(workflow_id) DO UPDATE SET
             mailbox=excluded.mailbox,sender=excluded.sender,subject=excluded.subject,
             input_mode=excluded.input_mode,input=excluded.input,armed_at=clock_timestamp(),error=NULL""",
            (
                wid,
                mailbox,
                data.sender.casefold(),
                data.subject,
                data.input_mode,
                data.input if data.input_mode == "fixed" else "",
            ),
        )
        if encrypted:
            mail_settings.save_connection(c, wid, mailbox, encrypted)
        audit(
            c,
            u["username"],
            "email.saved",
            wid,
            connection_changed=bool(encrypted),
            secret_changed=bool(data.connection and data.connection.secret is not None),
            before=before,
            after=data.model_dump(include={"input_mode"}),
        )
        return one(c, f"SELECT {FLOW} FROM workflows WHERE id=%s", wid)["email"]
