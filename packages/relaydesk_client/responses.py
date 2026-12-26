"""Validate wire envelopes before a caller changes local state."""

from .errors import ApiError


def require(condition):
    if not condition:
        raise ApiError("Invalid console response.")


def paths(value, limit):
    return (
        isinstance(value, list)
        and len(value) <= limit
        and all(isinstance(path, str) and 0 < len(path) <= 1024 for path in value)
    )


def claim(reply):
    require("job" in reply and "manual_apps" not in reply)
    job = reply["job"]
    if job is not None:
        require(
            isinstance(job, dict)
            and type(job.get("id")) is int
            and job["id"] > 0
            and isinstance(job.get("lease"), str)
            and 0 < len(job["lease"]) <= 100
            and type(job.get("timeout")) is int
            and 0 < job["timeout"] <= 1800
            and job.get("kind") == "computer"
            and type(job.get("pause_for_approval", False)) is bool
            and type(job.get("trace_actions", False)) is bool
            and (job.get("app_paths") is None or paths(job["app_paths"], 64))
        )
    return reply


def step(reply):
    actions = reply.get("actions")
    result = reply.get("result")
    require(
        "result" in reply
        and isinstance(actions, list)
        and type(reply.get("close_window", False)) is bool
    )
    if result is None:
        require(
            not reply.get("close_window")
            and 1 <= len(actions) <= 8
            and all(isinstance(a, dict) for a in actions)
        )
    else:
        require(
            isinstance(result, str)
            and 0 < len(result.strip()) <= 12000
            and (not actions or reply.get("close_window") is True)
        )
    return reply


def commands(reply, targets):
    items = reply.get("commands")
    require(isinstance(items, list) and len(items) <= len(targets))
    allowed = {t["key"]: t["actions"] for t in targets}
    seen = set()
    for item in items:
        require(isinstance(item, dict))
        key, command = item.get("target"), item.get("id")
        require(
            isinstance(key, str)
            and key in allowed
            and isinstance(command, str)
            and 0 < len(command) <= 64
            and command not in seen
            and item.get("action") in allowed[key]
        )
        seen.add(command)
        del allowed[key]
    return items
