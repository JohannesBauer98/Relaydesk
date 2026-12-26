import re
import time

import httpx
from relaydesk_diagnostics import event

from server.core.audit import request_id

from .errors import ModelError
from .pricing import _estimate_cost


def _send(api_key, request, metadata):
    started = time.monotonic()
    code = "PROVIDER_FAILED"
    try:
        response = httpx.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + api_key.strip()},
            json=request,
            timeout=httpx.Timeout(45, connect=8),
        )
        metadata["http_status"] = response.status_code
        upstream = response.headers.get("x-request-id", "")
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", upstream):
            metadata["openai_request_id"] = upstream
        response.raise_for_status()
        body = response.json()
        code = "PROVIDER_OK"
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            code = "RATE_LIMIT"
        raise ModelError(
            f"OpenAI request failed (HTTP {exc.response.status_code}).", code=code
        ) from None
    except httpx.TimeoutException:
        code = "PROVIDER_TIMEOUT"
        metadata["failure"] = "timeout"
        raise ModelError("OpenAI connection or response error.", code=code) from None
    except (httpx.HTTPError, ValueError, RecursionError):
        raise ModelError("OpenAI connection or response error.", code=code) from None
    finally:
        event(
            code,
            "INFO" if code == "PROVIDER_OK" else "ERROR",
            phase="openai",
            request_id=request_id.get(),
            status=metadata.get("http_status"),
            duration_ms=int(1000 * (time.monotonic() - started)),
        )
    if isinstance(body, dict):
        rid = body.get("id")
        if isinstance(rid, str) and re.fullmatch(r"resp_[a-zA-Z0-9_-]{1,128}", rid):
            metadata["response_id"] = rid
        usage = body.get("usage")
        if isinstance(usage, dict):
            for field in ("input_tokens", "output_tokens", "total_tokens"):
                if type(usage.get(field)) is int and 0 <= usage[field] < 2**63:
                    metadata[field] = usage[field]
            details = usage.get("input_tokens_details")
            cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
            if type(cached) is int and 0 <= cached <= metadata.get("input_tokens", -1):
                metadata["cached_input_tokens"] = cached
                if body.get("service_tier", "default") == "default":
                    _estimate_cost(metadata)
    return body
