import asyncio
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.errors import DataError, NumericValueOutOfRange, UniqueViolation

from . import auth, control, events, openai_settings, power, skill_files, sso, triggers, worker
from .db import audit, cleanup, pool, request_id


async def periodic(action, seconds):
    while True:
        try:
            await asyncio.to_thread(action)
        except Exception as exc:
            logging.warning("%s failed (%s)", action.__name__, type(exc).__name__)
        await asyncio.sleep(seconds)


@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)
    with pool.connection() as c:
        c.execute("SELECT id FROM users LIMIT 1")
        audit(c, "system", "service.started", "control")
        skill_files.rebuild(c)
    tasks = [
        asyncio.create_task(periodic(fn, interval))
        for fn, interval in (
            (cleanup, 5),
            (power.expire, 5),
            (triggers.dispatch_schedules, 3),
            (triggers.poll_mail, 5),
        )
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def error(status, text):
    return JSONResponse({"detail": text}, status_code=status)


@app.exception_handler(UniqueViolation)
async def conflict(request, exc):
    return error(409, "Name already in use")


@app.exception_handler(DataError)
@app.exception_handler(NumericValueOutOfRange)
@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return error(422, "Invalid request. Check field values and lengths.")


@app.middleware("http")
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


def log_failure(request, status):
    route = getattr(request.scope.get("route"), "path", "unknown")
    with pool.connection() as c:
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


@app.middleware("http")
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


@app.get("/api/health")
def health():
    with pool.connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


for router in (
    auth.router,
    control.router,
    openai_settings.router,
    events.router,
    power.router,
    worker.router,
    triggers.router,
    sso.router,
):
    app.include_router(router, prefix="/api")
app.mount("/", StaticFiles(directory="ui", html=True))
