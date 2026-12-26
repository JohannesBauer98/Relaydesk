"""Lease protocol. Never keep a database transaction open during inference."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from server.agents.release import compatible
from server.agents.validation import validate_paths
from server.core.audit import audit
from server.core.database import digest, one


def authenticate(c, request, poll=None):
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Agent credentials required")
    agent = one(
        c,
        """SELECT id,workspace_id,platform,connected,approved_apps,poll_mode,
                  readiness,desktop_readiness,agent_version,path_filter,approval_pause,
                  last_seen > now()-interval '9 seconds' AS recent,
                  apps_reported_at > now()-interval '9 seconds' AS reported
           FROM agents WHERE digest=%s AND enabled FOR UPDATE""",
        digest(auth[7:]),
        code=401,
        detail="Unknown or disabled agent",
    )
    request.state.actor = f"agent:{agent['id']}"
    request.state.workspace = agent["workspace_id"]
    if not agent["connected"]:
        audit(c, request.state.actor, "agent.connected", agent["id"])
    if poll:
        paths = []
        if poll.mode == "managed":
            if poll.allowed_apps is None or poll.desktop_readiness is None:
                raise HTTPException(
                    422, "Update the agent and report local app access."
                )
            paths = sorted(poll.allowed_apps.paths)
            validate_paths({poll.platform: paths}, {poll.platform})
        elif poll.allowed_apps is not None:
            raise HTTPException(422, "App access requires managed mode.")
        fields = ("approval_pause", "path_filter", "agent_version", "readiness", "desktop_readiness")
        changes = {key: getattr(poll, key) for key in fields if agent[key] != getattr(poll, key)}
        if agent["approved_apps"] != paths or agent["poll_mode"] != poll.mode:
            audit(
                c,
                request.state.actor,
                "agent.apps_updated",
                agent["id"],
                before=agent["approved_apps"],
                after=paths,
                previous_mode=agent["poll_mode"],
                mode=poll.mode,
            )
        elif not changes and agent["connected"] and agent["recent"] and agent["reported"]:
            return agent
        if changes:
            audit(
                c, request.state.actor, "agent.status_changed", agent["id"],
                compatible=compatible(poll.agent_version), **changes,
            )
        agent["approved_apps"] = paths
        c.execute(
            """UPDATE agents SET last_seen=now(),connected=true,approval_pause=%s,path_filter=%s,agent_version=%s,readiness=%s,poll_mode=%s,
               approved_apps=%s,desktop_readiness=%s,apps_reported_at=now() WHERE id=%s""",
            (
                poll.approval_pause,
                poll.path_filter,
                poll.agent_version,
                poll.readiness,
                poll.mode,
                Jsonb(paths),
                poll.desktop_readiness,
                agent["id"],
            ),
        )
    elif not agent["connected"] or not agent["recent"]:
        c.execute(
            "UPDATE agents SET last_seen=now(),connected=true WHERE id=%s",
            (agent["id"],),
        )
    return agent
