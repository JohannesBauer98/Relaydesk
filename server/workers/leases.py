"""Lease protocol. Never keep a database transaction open during inference."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server.agents.validation import validate_paths
from server.core.audit import audit
from server.core.database import digest, one


def authenticate(c, request, poll=None):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    agent = one(
        c,
        """SELECT id,platform,connected,approved_apps,manual_apps FROM agents WHERE digest=%s AND enabled FOR UPDATE""",
        digest(auth[7:]),
        code=401,
        detail="Unknown or disabled agent",
    )
    request.state.actor = f"agent:{agent['id']}"
    if not agent["connected"]:
        audit(c, request.state.actor, "agent.connected", agent["id"])
    if poll:
        manual = None
        if poll.mode == "managed":
            if poll.desktop_apps is None or poll.desktop_readiness is None:
                raise HTTPException(422, "Missing desktop inventory or readiness")
            paths = poll.desktop_apps.paths
            validate_paths({poll.platform: paths}, {poll.platform})
            approved = set(agent["approved_apps"]).intersection(paths)
            approved.difference_update(agent["manual_apps"] or {})
            if poll.platform == "macos" and poll.checked_apps is not None:
                manual = agent["manual_apps"] or {}
                for path, status in manual.items():
                    if status == "unavailable":
                        continue
                    if path not in poll.checked_apps:
                        manual[path] = "pending"
                        continue
                    result = "approved" if poll.checked_apps[path] else "unavailable"
                    if result != status:
                        manual[path] = result
                        audit(
                            c,
                            request.state.actor,
                            "agent.app_checked",
                            agent["id"],
                            path=path,
                            result=result,
                        )
                    if result == "approved":
                        approved.add(path)
            agent["approved_apps"] = sorted(approved)
        else:
            paths = None
            agent["approved_apps"] = []
        c.execute(
            """UPDATE agents SET last_seen=now(),connected=true,readiness=%s,poll_mode=%s,
               desktop_apps=%s,approved_apps=%s,desktop_readiness=%s,manual_apps=%s WHERE id=%s""",
            (
                poll.readiness,
                poll.mode,
                Jsonb(paths) if paths is not None else None,
                Jsonb(agent["approved_apps"]),
                poll.desktop_readiness,
                Jsonb(manual) if manual is not None else None,
                agent["id"],
            ),
        )
        agent["manual_apps"] = manual
    else:
        c.execute(
            "UPDATE agents SET last_seen=now(),connected=true WHERE id=%s",
            (agent["id"],),
        )
    return agent


ACTIVE = """id=%s AND agent_id=%s AND lease=%s AND status='running'
          AND expires>clock_timestamp() AND deadline>clock_timestamp()"""


def active(data, aid):
    return data.id, aid, digest(data.lease)
