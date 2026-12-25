import base64
import struct
import zlib

from .actions import _allowed, _without_empty_modifiers
from .errors import ModelError
from .policy import (
    MAX_ACTIONS,
    MAX_IMAGE_CHARS,
)


def _dimensions(image: str) -> tuple[int, int]:
    if not isinstance(image, str) or len(image) > MAX_IMAGE_CHARS:
        raise ModelError("Expected a base64 PNG of at most 8 MiB encoded.")
    try:
        data = base64.b64decode(image, validate=True)
    except ValueError:
        raise ModelError("Invalid screenshot encoding.") from None
    # Inspect the PNG envelope without expanding untrusted compressed pixels.
    if (
        len(data) < 57
        or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
        or zlib.crc32(data[12:29]) != int.from_bytes(data[29:33], "big")
    ):
        raise ModelError("Expected a PNG screenshot.")
    width, height = struct.unpack(">II", data[16:24])
    if not (1 <= width <= 4096 and 1 <= height <= 4096):
        raise ModelError("Screenshot dimensions must be within 4096 × 4096.")
    return width, height


def _decision(
    body: dict, width: int, height: int, *, launcher=False, modifier=None
) -> dict:
    if (
        not isinstance(body, dict)
        or body.get("status") != "completed"
        or body.get("error")
    ):
        raise ModelError("OpenAI did not complete this decision.")
    items = body.get("output")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ModelError("Invalid OpenAI output.")
    if body.get("pending_safety_checks") or any(
        i.get("pending_safety_checks") for i in items
    ):
        raise ModelError("OpenAI requested a safety check. Stopped for human review.")
    decisions = [item for item in items if item.get("type") != "reasoning"]
    if len(decisions) != 1 or decisions[0].get("status") != "completed":
        raise ModelError("Expected one completed decision from OpenAI.")
    item = decisions[0]
    if item.get("type") == "computer_call":
        actions = item.get("actions")
        if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS:
            raise ModelError("Invalid OpenAI action count.")
        actions = [_without_empty_modifiers(a) for a in actions]
        if not all(_allowed(a, width, height, modifier) for a in actions):
            raise ModelError("OpenAI requested an unsupported or unsafe action.")
        return {"actions": actions, "result": None}
    if item.get("type") == "message" and item.get("role") == "assistant":
        content = item.get("content")
        if (
            isinstance(content, list)
            and len(content) == 1
            and isinstance(content[0], dict)
            and content[0].get("type") == "output_text"
        ):
            text = content[0].get("text")
            if isinstance(text, str) and text.strip().startswith("RESULT:"):
                result = text.strip().removeprefix("RESULT:").strip()
                if 1 <= len(result) <= 12000 and all(
                    c.isprintable() or c in "\n\r\t" for c in result
                ):
                    return {"actions": [], "result": result}
    if launcher:
        raise ModelError(
            "No app selected. Check that the required app is in the agent launcher "
            "and the skill allows selecting it."
        )
    raise ModelError("OpenAI could not confirm completion. Review the target app.")


def _validate(body, width, height, history, multi_app, modifier=None, *, direct=False):
    decision = _decision(
        body, width, height, launcher=multi_app and not history, modifier=modifier
    )
    if decision["result"] is not None:
        return decision, []
    if multi_app or direct:
        decision["actions"] = decision["actions"][:1]
    item = next(i for i in body["output"] if i["type"] == "computer_call")
    if not item.get("call_id"):
        raise ModelError("Missing computer call identifier.")
    if history and decision["actions"] == history[-1]["actions"] == [
        {"type": "screenshot"}
    ]:
        raise ModelError("Repeated screenshot requests. Check the target window.")
    # Keep only validated actions and replace typed content before persisting.
    summary = [
        {"type": "type", "text": "[redacted]"} if a["type"] == "type" else a
        for a in decision["actions"]
    ]
    record = {
        "type": "computer_call",
        "actions": summary,
        "status": "completed",
        "call_id": item["call_id"],
        "pending_safety_checks": [],
    }
    if item.get("id"):
        record["id"] = item["id"]
    return decision, [*history, record]
