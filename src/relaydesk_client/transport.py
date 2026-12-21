import json
from http.client import HTTPException
from urllib import error, parse, request

from relaydesk_client.errors import ApiError, StepStopped, Unauthorized, model_failure


class RefuseRedirects(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def origin(url):
    p = parse.urlsplit(url)
    if (
        not p.hostname
        or p.username is not None
        or p.path not in ("", "/")
        or p.query
        or p.fragment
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
                return json.loads(body)
        except error.HTTPError as ex:
            code = ex.code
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
        except (OSError, HTTPException, ValueError, RecursionError):
            raise ApiError("Console unavailable or invalid response.") from None
