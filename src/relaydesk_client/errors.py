import json
import re
from http.client import HTTPException


class Stop(Exception):
    """Only fixed messages, safe to send to the console."""


class FocusChanged(Stop):
    """No input was sent. Request a fresh observation instead of replaying."""


class ApiError(Stop):
    pass


class Unauthorized(ApiError):
    pass


class StepStopped(Stop):
    """The control plane has already stopped or invalidated this lease."""


def model_failure(exc):
    # Never echo arbitrary proxy responses or model content into a terminal.
    generic = "Model step failed (HTTP 502). Check Runs in the console."
    try:
        detail = json.loads(exc.read(1024)).get("detail")
    except (OSError, HTTPException, ValueError, AttributeError, RecursionError):
        return generic
    if isinstance(detail, str) and (
        re.fullmatch(r"OpenAI request failed [(]HTTP [0-9]{3}[)][.]", detail)
        or detail
        in (
            "OpenAI connection or response error.",
            "OpenAI did not complete this decision.",
            "OpenAI requested a safety check. Stopped for human review.",
            "OpenAI requested an unsupported or unsafe action.",
            "OpenAI could not confirm completion. Review the target app.",
            "No app selected. Check that the required app is in the agent launcher "
            "and the skill allows selecting it.",
            "Configure the OpenAI API key and computer-use model.",
        )
    ):
        return detail
    return generic
