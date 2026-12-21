import base64
from contextlib import contextmanager

from agent.permissions.actions import validate
from relaydesk_client.errors import (
    FocusChanged,
    Stop,
)


@contextmanager
def reported(lease, **fields):
    lease.check()
    lease.report("started", **fields)
    try:
        # A cancellation may arrive while the start receipt is in flight.
        lease.check()
        yield
    except Exception:
        lease.report("failed", **fields)
        raise
    lease.report("completed", **fields)


def computer(target, lease):
    direct = getattr(target, "full_desktop", False) is True
    multi_app = getattr(target, "multi_app", False) is True
    feedback = ""
    focus_changes = 0
    for number in range(1, 31):
        lease.check()
        try:
            image, width, height = target.capture()
        except FocusChanged:
            if not multi_app or focus_changes >= 2:
                raise
            focus_changes += 1
            target.clear_focus()
            image, width, height = target.capture()
            feedback = "Focus changed. Reselect an approved app from the launcher."
        if not image or len(image) > 6 * 1024 * 1024 or max(width, height) > 4096:
            raise Stop("Image out of bounds. Use a smaller window.")
        lease.check()
        modifier = (
            getattr(target, "shortcut_modifier", None) if multi_app or direct else None
        )
        can_close = bool(modifier and getattr(target, "can_close", False) is True)
        step = lease.api.post(
            "step",
            {
                **lease.auth,
                **({"full_desktop": True} if direct else {}),
                **({"multi_app": True} if multi_app else {}),
                "image": base64.b64encode(image).decode("ascii"),
                "feedback": feedback,
                **({"can_close_window": True} if can_close else {}),
                **(
                    {"shortcut_modifier": modifier}
                    if modifier in ("cmd", "ctrl")
                    else {}
                ),
            },
        )
        lease.check()
        try:
            if step["result"] is not None:
                if step.get("close_window") is True:
                    if not can_close:
                        raise Stop("Cannot close a pre-existing window.")
                    with reported(lease, step=number, index=1):
                        target.shortcut("w")
                    lease.check()
                return step["result"]
            actions = step["actions"]
            if not 1 <= len(actions) <= 8:
                raise Stop("Invalid action count.")
            for action in actions:
                validate(action, width, height, modifier)
            if multi_app or direct:
                actions = actions[:1]
            for index, action in enumerate(actions, 1):
                with reported(lease, step=number, index=index):
                    if action["type"] == "wait":
                        lease.halt.wait(1)
                        lease.check()
                    elif action["type"] != "screenshot":
                        target.act(action)
        except FocusChanged:
            if not (direct or multi_app) or focus_changes >= 2:
                raise
            focus_changes += 1
            if multi_app:
                target.clear_focus()
            feedback = "Focus changed. The previous action was skipped. Reassess the current screen."
            continue
        feedback = "Completed: " + ", ".join(a["type"] for a in actions)
        if any(a["type"] not in ("wait", "screenshot") for a in actions):
            lease.halt.wait(0.35)
    raise Stop("Local step limit reached.")
