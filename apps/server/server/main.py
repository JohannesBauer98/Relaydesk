import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from psycopg.errors import DataError, NumericValueOutOfRange, UniqueViolation
from relaydesk_diagnostics import event, start

from server.core.audit import audit
from server.core.controls import controls
from server.core.database import pool
from server.maintenance import cleanup

from . import auth, events, identity, power, state, triggers
from .agents import routes as agents
from .core.middleware import conflict, invalid, safety, trace
from .integrations import mail_settings, sso
from .integrations.openai import settings as openai_settings
from .runs import routes as runs
from .skills import export as skill_files
from .skills import routes as skills
from .webhooks import routes as webhooks
from .workers import routes as workers
from .workflows import routes as workflows
from .workspaces import routes as workspaces


async def periodic(action, seconds):
    while True:
        try:
            await asyncio.to_thread(action)
            Path("/tmp/relaydesk-" + action.__name__).touch()
        except Exception as exc:
            event("BACKGROUND_FAILED", "ERROR", phase=action.__name__, exc=exc)
        await asyncio.sleep(seconds)


@asynccontextmanager
async def lifespan(app):
    start("app")
    try:
        pool.open(wait=True)
    except Exception as exc:
        event("DB_UNAVAILABLE", "FATAL", exc=exc)
        raise RuntimeError("Database unavailable") from None
    try:
        with pool.connection() as c:
            if controls.sso_only and (not auth.SECURE or not sso.enabled(c)):
                raise RuntimeError(
                    "SSO-only access requires secure cookies and configured SSO"
                )
            c.execute("SELECT id FROM users LIMIT 1")
            audit(c, "system", "service.started", "control")
            skill_files.rebuild(c)
    except Exception as exc:
        event("STARTUP_FAILED", "FATAL", phase="start", exc=exc)
        pool.close()
        raise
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
        # Running decisions can still write their final audit event after cancellation.
        await asyncio.to_thread(workers.inference.shutdown, cancel_futures=True)
        pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

app.add_exception_handler(UniqueViolation, conflict)
for exc in (DataError, NumericValueOutOfRange, RequestValidationError):
    app.add_exception_handler(exc, invalid)
app.middleware("http")(safety)
app.middleware("http")(trace)


@app.get("/api/health")
def health():
    with pool.connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


for router in (
    workspaces.router,
    power.inbound_router,
    webhooks.inbound_router,
    auth.router,
    identity.router,
    state.router,
    agents.router,
    skills.router,
    workflows.router,
    webhooks.router,
    runs.router,
    openai_settings.router,
    mail_settings.router,
    events.router,
    power.router,
    workers.router,
    triggers.router,
    sso.router,
):
    app.include_router(router, prefix="/api")
for scoped in (
    state,
    agents,
    skills,
    workflows,
    webhooks,
    runs,
    openai_settings,
    events,
    power,
    triggers,
):
    app.include_router(
        scoped.router,
        prefix="/api/workspaces/{workspace_id}",
        dependencies=[Depends(auth.workspace_path)],
    )

root = Path(__file__).resolve().parents[1]
console = root.parent / "console" if root.parent.name == "apps" else root / "console"
app.mount("/", StaticFiles(directory=console, html=True))
