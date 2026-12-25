import asyncio
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.routing import iter_route_contexts

from server.core.audit import audit, request_id
from server.core.database import pool
from server.core.scope import set_workspace


def error(status, text):
    return JSONResponse({"detail": text}, status_code=status)


async def conflict(request, exc):
    return error(409, "Name already in use")


async def invalid(request, exc):
    return error(422, "Invalid request. Check field values and lengths.")


async def safety(request: Request, call_next):
    path = request.url.path
    if request.method not in ("GET", "HEAD"):
        if (
            not path.startswith(("/api/hooks/", "/api/agent/"))
            and request.headers.get("x-relaydesk") != "1"
        ):
            return error(403, "Missing browser request header")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return error(415, "Expected application/json")
        limit = 9 * 1024 * 1024 if path == "/api/agent/step" else 65536
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > limit:
                return error(413, "Request too large")
            body.extend(part)
        # Reuse the bounded bytes when Starlette forwards the request.
        request._body = request.state.raw = bytes(body)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store" if path.startswith("/api/") else "no-cache",
            "Content-Security-Policy": "default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; object-src 'none'; base-uri 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return response


def audit_target(request):
    # FastAPI keeps the original route in scope even when it is mounted at
    # multiple prefixes. Only log the matched template, never the incoming URL.
    route = request.scope.get("route")
    if route is not None:
        for context in iter_route_contexts(request.app.routes):
            if context.original_route is route and context.path_regex.fullmatch(
                request.url.path
            ):
                return context.path
    return "unknown"


def log_failure(request, status):
    route = audit_target(request)
    with pool.connection() as c:
        workspace = getattr(request.state, "workspace", None)
        if workspace is not None:
            set_workspace(c, workspace)
        audit(
            c,
            getattr(request.state, "actor", "anonymous"),
            "request.denied" if status in (401, 403) else "request.failed",
            route,
            outcome="failed",
            http_status=status,
            method=request.method
            if request.method
            in {"GET", "POST", "PATCH", "DELETE", "PUT", "HEAD", "OPTIONS"}
            else "other",
            **{
                k: v
                for k, v in request.path_params.items()
                if k in {"wid", "rid", "aid", "sid", "uid"}
                and str(v).isdigit()
                and len(str(v)) <= 19
            },
        )


async def trace(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    marker = request_id.set(uuid4().hex)
    try:
        try:
            response = await call_next(request)
        except Exception:
            await asyncio.to_thread(log_failure, request, 500)
            raise
        if response.status_code >= 400:
            await asyncio.to_thread(log_failure, request, response.status_code)
        response.headers["X-Request-ID"] = request_id.get()
        return response
    finally:
        request_id.reset(marker)
