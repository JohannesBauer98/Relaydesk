import json
import os
import stat
import time
from http.client import HTTPException
from pathlib import Path
from urllib import error, parse, request

from relaydesk_diagnostics import event

from relaydesk_client.errors import ApiError, StepStopped, Unauthorized, model_failure


class RefuseRedirects(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def token_from_file(path: Path) -> str:
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("Use chmod 600 on the token file.")
    try:
        return path.read_text(encoding="utf-8").strip()
    except UnicodeError:
        raise ValueError("Cannot read the UTF-8 token file.") from None


def valid_token(token: str) -> bool:
    return bool(token) and token.isascii() and token.isprintable()


def origin(url: str) -> str:
    # urlsplit strips some whitespace. Reject it before parsing the address
    # so a saved profile and a standalone client always target the same origin.
    if not url.isprintable() or any(c.isspace() or c in "\\%?#" for c in url):
        raise ValueError("Invalid server address.")
    p = parse.urlsplit(url)
    if (
        not p.hostname
        or p.username is not None
        or p.path not in ("", "/")
        or p.port == 0
        or p.netloc.endswith(":")
    ):
        raise ValueError("Provide the console origin without a path or credentials.")
    if p.scheme != "https" and not (
        p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("Use HTTPS except for a local loopback console.")
    return url.rstrip("/")


class Transport:
    def __init__(self, url, token):
        self.base = origin(url) + "/api/agent/"
        self.token = token

    def post(self, endpoint, payload):
        started = time.monotonic()

        def record(code, level, response=None, status=None):
            headers = getattr(response, "headers", None)
            event(
                code,
                level,
                phase=endpoint,
                status=status,
                request_id=headers.get("X-Request-ID") if headers else None,
                run=payload.get("id"),
                duration_ms=int(1000 * (time.monotonic() - started)),
            )

        req = request.Request(
            self.base + endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        try:
            # No environment proxy or redirects for requests carrying the device token.
            opener = request.build_opener(request.ProxyHandler({}), RefuseRedirects())
            with opener.open(req, timeout=70 if endpoint == "step" else 7) as r:
                body = r.read(1_000_001)
                if len(body) > 1_000_000:
                    raise ApiError("Console response too large.")
                size = r.headers.get("Content-Length")
                if isinstance(size, str) and int(size) != len(body):
                    raise ApiError("Incomplete console response.")
                result = json.loads(body)
                record(
                    "REQUEST_OK",
                    "DEBUG" if endpoint in ("host", "claim", "heartbeat") else "INFO",
                    r,
                    200,
                )
                return result
        except error.HTTPError as ex:
            code = ex.code
            record(
                "AUTH_DENIED" if code in (401, 403) else "REQUEST_FAILED",
                "ERROR",
                ex,
                code,
            )
            message = model_failure(ex) if endpoint == "step" and code == 502 else None
            ex.close()
            if message:
                raise StepStopped(message) from None
            if endpoint == "step" and code == 409:
                raise StepStopped(
                    "Model step refused. Check lease, cancellation or step limit."
                ) from None
            kind = Unauthorized if code in (401, 403, 422) else ApiError
            raise kind(f"Console refused {endpoint} (HTTP {code}).") from None
        except ApiError:
            record("REQUEST_FAILED", "ERROR")
            raise
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            record(
                "NETWORK_TIMEOUT"
                if isinstance(getattr(exc, "reason", exc), TimeoutError)
                else "NETWORK_ERROR",
                "WARN",
            )
            raise ApiError("Console unavailable or invalid response.") from None
