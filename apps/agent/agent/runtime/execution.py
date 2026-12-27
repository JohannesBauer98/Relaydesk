import base64
import hashlib
import json
from contextlib import contextmanager

from relaydesk_client.errors import (
    FocusChanged,
    Stop,
)
from relaydesk_diagnostics import event

from agent.permissions.actions import shortcut_key, validate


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


def repeated_cycle(history, screen, threshold):
    """Match complete cycles ending back at their starting screen."""
    if not threshold:
        return False
    for length in range(1, len(history) // threshold + 1):
        if history[-length][0] != screen:
            continue
        cycle = history[-length:]
        if history[-length * threshold :] == cycle * threshold:
            return True
    return False


def computer(target, lease):
    direct = getattr(target, "full_desktop", False) is True
    multi_app = getattr(target, "multi_app", False) is True
    feedback = ""
    resuming = False
    paused_focus = None
    cleanup_image = None
    focus_failures = 0
    budget, threshold = lease.remaining_steps, lease.loop_detection
    if type(budget) is not int or not 1 <= budget <= 200:
        raise Stop("Invalid workflow step limit.")
    if type(threshold) is not int or not 0 <= threshold <= 200:
        raise Stop("Invalid workflow loop threshold.")
    history = []
    for number in range(1, budget + 1):
        event("STARTED", phase="step", step=number, run=lease.auth.get("id"))
        lease.check()
        try:
            image, width, height = target.capture()
        except FocusChanged:
            if resuming or cleanup_image is not None or not multi_app or focus_failures >= 2:
                raise
            focus_failures += 1
            history.clear()
            target.clear_focus()
            image, width, height = target.capture()
            feedback = "Focus changed. Reselect an approved app from the launcher."
        if not image or len(image) > 6 * 1024 * 1024 or max(width, height) > 4096:
            raise Stop("Image out of bounds. Use a smaller window.")
        lease.check()
        if threshold:
            screen = hashlib.sha256(image).digest()
            if repeated_cycle(history, screen, threshold):
                cycles = "cycle" if threshold == 1 else "cycles"
                raise Stop(
                    f"Loop detected after {threshold} consecutive {cycles} without visible progress."
                )
        modifier = (
            getattr(target, "shortcut_modifier", None) if multi_app or direct else None
        )
        preparing = getattr(lease, "pause_for_approval", False) is True
        # Ownership is a fact about this observation, independent of whether
        # the current phase allows closing the window.
        owned = bool(modifier and getattr(target, "can_close", False) is True)
        can_close = owned and not preparing
        if resuming:
            if (direct or cleanup_image is not None) and target.focus != paused_focus:
                raise Stop("Desktop window changed during approval.")
            if cleanup_image is not None and (not can_close or image != cleanup_image):
                raise Stop("Window changed before cleanup.")
            target.verify_focus()
            resuming = False
        encoded = base64.b64encode(image).decode("ascii")
        step = lease.api.step(
            {
                **lease.auth,
                **({"full_desktop": True} if direct else {}),
                **({"multi_app": True} if multi_app else {}),
                "image": encoded,
                "feedback": feedback,
                **({"window_owned": owned} if preparing and modifier else {}),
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
            if cleanup_image is not None and (
                step.get("close_window") is not True or not step["result"]
                or step["actions"] != [{"type": "keypress", "keys": [modifier, "w"]}]
            ):
                raise Stop("Only verified window closure is allowed during cleanup.")
            if step["result"] is not None:
                if preparing:
                    if step.get("close_window") or step["actions"]:
                        raise Stop("Cannot close a window before approval.")
                    if multi_app and not target.focus:
                        raise Stop("Select an approved application before pausing.")
                    target.verify_focus()
                    paused_focus = target.focus if direct or multi_app else None
                    lease.wait_for_approval(step["result"], encoded)
                    target.verify_focus()
                    # Reobserve the same window before the next decision. Never
                    # execute an action from the old observation after a pause.
                    resuming = True
                    if lease.cleanup_only is True:
                        if not owned:
                            raise Stop("Cannot close a pre-existing window.")
                        cleanup_image = image
                        feedback = "Window cleanup only."
                    else:
                        feedback = "Approval granted. Verify the target on this fresh screenshot."
                    history.clear()
                    continue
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
                if preparing and shortcut_key(action.get("keys"), modifier) == "w":
                    raise Stop("Cannot close a window before approval.")
            if multi_app or direct:
                actions = actions[:1]
            for index, action in enumerate(actions, 1):
                with reported(lease, step=number, index=index):
                    if action["type"] == "wait":
                        lease.halt.wait(1)
                        lease.check()
                    elif action["type"] != "screenshot":
                        target.act(action)
                        if not multi_app or modifier:
                            # A new observation or launcher reselection alone
                            # does not prove that input can reach the target.
                            focus_failures = 0
        except FocusChanged:
            if cleanup_image is not None or (preparing and step["result"] is not None) or not (direct or multi_app) or focus_failures >= 2:
                raise
            focus_failures += 1
            history.clear()
            if multi_app:
                target.clear_focus()
            feedback = "Focus changed. The previous action was skipped. Reassess the current screen."
            continue
        if threshold:
            # Keep only local fingerprints of completed actions and their input screen.
            batch = json.dumps(actions, sort_keys=True).encode()
            history.append((screen, hashlib.sha256(batch).digest()))
        feedback = "Completed: " + ", ".join(a["type"] for a in actions)
        if any(a["type"] not in ("wait", "screenshot") for a in actions):
            lease.halt.wait(0.35)
    lease.check()
    raise Stop("Workflow step limit reached.")
