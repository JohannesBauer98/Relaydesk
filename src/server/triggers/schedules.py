"""Transactional triggers for the shared run queue. All stored instants are UTC."""

from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cronsim import CronSim, CronSimError
from fastapi import HTTPException

from server.core.audit import audit
from server.core.database import pool
from server.runs.queueing import Run, enqueue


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
