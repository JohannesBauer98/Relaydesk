"""Outbound host inventory, admin bindings and demand-driven power operations."""

from server.agents.release import VERSION
from server.core.audit import audit
from server.core.controls import controls
from server.core.database import pool, token


def event(c, row, action, outcome="succeeded"):
    if row["run_id"]:
        audit(
            c,
            "host:" + str(row["host_id"]),
            "run.power_" + action,
            row["run_id"],
            outcome=outcome,
            agent_id=row["agent_id"],
            operation=row["operation"],
        )
    else:
        audit(
            c,
            "host:" + str(row["host_id"]),
            "agent.power_" + action,
            row["agent_id"],
            outcome=outcome,
            operation=row["operation"],
        )


def reconcile(c, row, target, receipts):
    """Only acknowledged startups with uninterrupted observations can own idle shutdown."""
    phase = row["phase"]
    valid = target and target.fingerprint == row["fingerprint"]
    status = target.status if valid else "unknown"
    receipt = receipts.get(row["command"])
    owned = row["owned_since"]
    rid = row["run_id"]
    command = row["command"]
    if not row["enabled"]:
        phase, command, owned, rid = None, None, None, None
    elif not valid:
        if phase != "failed":
            event(c, row, "target_unavailable", "failed")
        phase, command, owned, rid = "failed", None, None, None
    elif phase in ("starting", "waiting", "stopping"):
        if receipt is False:
            phase, command, owned = "failed", None, None
            event(c, row, "failed", "failed")
        elif phase == "stopping" and status in ("suspended", "off"):
            phase, command, owned = None, None, None
            event(c, row, "stopped")
        elif row["expired"]:
            phase, command, owned = "timeout", None, None
            event(c, row, "timeout", "failed")
        elif receipt is True:
            command = None
            if phase == "starting":
                phase = "waiting"
                if row["operation"] != "wake" and not row["stale"]:
                    owned = row["requested_at"]
            event(c, row, "accepted")
    if rid and not row["queued"] and phase != "starting":
        if phase == "waiting":
            event(c, row, "released")
        phase, rid, command = None, None, None
    if (
        status != "running"
        and phase != "waiting"
        and not (receipt and status == "transitioning")
    ):
        owned = None
    if phase == "waiting" and row["status"] == "running" and status != "running":
        owned = None
    c.execute(
        """UPDATE power SET phase=%s,status=%s,run_id=%s,command=%s,owned_since=%s
        WHERE agent_id=%s""",
        (phase, status, rid, command, owned, row["agent_id"]),
    )


def dispatch(c, row, operation, rid=None):
    command = token()
    phase = "starting" if rid else "stopping"
    c.execute(
        """UPDATE power SET command=%s,operation=%s,phase=%s,run_id=%s,
                 deadline=now()+startup_timeout*interval '1 second',owned_since=NULL
                 WHERE agent_id=%s""",
        (command, operation, phase, rid, row["agent_id"]),
    )
    event(c, dict(row, run_id=rid, operation=operation), "requested", "requested")
    return dict(id=command, target=row["target"], action=operation)


def demand(c, row):
    series = VERSION.rsplit(".", 1)[0] + ".%"
    # A run lock serializes competing hosts. An awake compatible worker gets first refusal.
    return c.execute(
        """
        SELECT r.id FROM runs r JOIN pool p ON p.workflow_id=r.workflow_id
        JOIN workflows w ON w.id=r.workflow_id JOIN skills s ON s.id=w.skill_id
        JOIN agents fr ON fr.id=p.agent_id
        WHERE p.agent_id=%s AND w.enabled AND r.status='queued'
          AND (r.approval IS NULL OR r.agent_id=p.agent_id)
          AND (%s::int[] IS NULL OR w.id=ANY(%s::int[]))
          AND NOT %s AND (w.approval IS NULL OR (w.approval->>'mode'='continue' AND fr.approval_pause))
          AND (%s=0 OR r.approval IS NOT NULL OR r.created_at>clock_timestamp()-%s*interval '1 second')
          AND (NOT %s OR fr.poll_mode='managed')
          AND (NOT %s OR fr.agent_version=%s)
          AND s.kind='computer'
          AND (fr.agent_version IS NULL OR fr.agent_version LIKE %s)
          AND (w.app_paths IS NULL OR
               (w.app_paths ? fr.platform AND (fr.poll_mode IS NULL OR fr.poll_mode='managed'
                OR (fr.poll_mode='desktop' AND fr.path_filter))))
          AND (fr.poll_mode IS DISTINCT FROM 'managed'
               OR (fr.approved_apps <> '[]' AND (w.app_paths IS NULL
                   OR (w.app_paths -> fr.platform) <@ fr.approved_apps)))
          AND NOT EXISTS (SELECT FROM power b WHERE b.run_id=r.id AND b.phase IN ('starting','waiting'))
          AND NOT EXISTS (
            SELECT FROM pool q JOIN agents a ON a.id=q.agent_id
            LEFT JOIN power b ON b.agent_id=a.id
            WHERE q.workflow_id=r.workflow_id AND a.enabled
              AND (w.approval IS NULL OR a.approval_pause)
              AND (r.approval IS NULL OR r.agent_id=a.id)
              AND (NOT %s OR a.poll_mode='managed')
              AND (NOT %s OR a.agent_version=%s)
              AND a.last_seen>now()-interval '30 seconds'
              AND b.phase IS DISTINCT FROM 'stopping'
              AND (a.agent_version IS NULL OR a.agent_version LIKE %s)
              AND (a.readiness IS NULL OR a.readiness='ready')
              AND (w.app_paths IS NULL OR
                   (w.app_paths ? a.platform AND (a.poll_mode='managed'
                    OR (a.poll_mode='desktop' AND a.path_filter))))
              AND CASE WHEN a.poll_mode='managed'
                       THEN a.desktop_readiness='ready' AND a.approved_apps <> '[]'
                            AND (w.app_paths IS NULL OR (w.app_paths -> a.platform) <@ a.approved_apps)
                       ELSE b.agent_id IS NULL
                            OR a.readiness='ready' END
              AND NOT EXISTS (SELECT FROM runs x WHERE x.agent_id=a.id AND x.status IN ('running','awaiting_approval')))
        ORDER BY r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
        (row["agent_id"], controls.workflows, controls.workflows, controls.simulation_only,
         controls.queue_seconds, controls.queue_seconds, controls.managed_only, controls.exact_version,
         VERSION, series, controls.managed_only, controls.exact_version, VERSION, series),
    ).fetchone()


def schedule(c, host, inventory):
    rows = c.execute(
        """
        SELECT p.*,a.enabled,a.poll_mode,coalesce(a.last_seen>now()-interval '30 seconds',false) AS online,
          EXISTS(SELECT FROM runs WHERE agent_id=a.id AND status IN ('running','awaiting_approval')) AS busy
        FROM power p JOIN agents a ON a.id=p.agent_id WHERE host_id=%s ORDER BY p.agent_id""",
        (host["id"],),
    ).fetchall()
    active = {
        t.key for t in inventory.values() if t.status in ("running", "transitioning")
    }
    pending = {r["target"] for r in rows if r["phase"] in ("starting", "waiting")}
    slots = min(
        host["max_starts"] - len(pending), host["max_running"] - len(active | pending)
    )
    commands = []
    for row in rows:
        t = inventory.get(row["target"])
        if not t or row["phase"] or not row["enabled"] or row["busy"]:
            continue
        if (
            row["owned_since"]
            and t.status == "running"
            and row["idle_action"] in t.actions
            and row["online"]
        ):
            # Fail closed after a lost lease, cancellation, failure or uncertain result.
            safe = c.execute(
                """
                SELECT 1 FROM runs WHERE agent_id=%s AND started_at>=%s
                HAVING count(*)>0 AND bool_and(status IN ('succeeded','approved','rejected','pending'))
                    AND max(finished_at)<now()-%s*interval '1 minute'
                    AND NOT EXISTS (SELECT FROM runs r JOIN pool p ON p.workflow_id=r.workflow_id
                                    WHERE p.agent_id=%s AND r.status='queued')""",
                (
                    row["agent_id"],
                    row["owned_since"],
                    row["idle_minutes"],
                    row["agent_id"],
                ),
            ).fetchone()
            if safe:
                commands.append(dispatch(c, row, row["idle_action"]))
        elif slots > 0 and not row["online"]:
            action = None
            if row["auto_resume"] and t.status == "suspended":
                action = "resume"
            elif row["auto_start"]:
                action = {"off": "start", "unknown": "wake"}.get(t.status)
            if action in t.actions:
                job = demand(c, row)
                if job:
                    commands.append(dispatch(c, row, action, job["id"]))
                    slots -= 1
    return commands


def expire():
    """Release startup slots even when a host stops polling completely."""
    with pool.connection() as c:
        for row in c.execute("""
            UPDATE power SET phase='timeout',command=NULL,owned_since=NULL
            WHERE agent_id IN (SELECT agent_id FROM power
              WHERE deadline<=now() AND phase IN ('starting','waiting','stopping')
              ORDER BY agent_id FOR UPDATE SKIP LOCKED)
            RETURNING *"""):
            event(c, row, "timeout", "failed")
