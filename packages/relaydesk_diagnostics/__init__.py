"""Local, bounded telemetry. Only schema-checked values reach either sink."""

import atexit
import json
import os
import queue
import re
import sys
import threading
import time
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from uuid import uuid4

SOURCES = {"agent", "host", "app", "migrate", "db", "native"}
CODES = set(
    """
START STOP STARTUP_FAILED RUN_EVENT INTERRUPTED HELPER_FAILED CONFIG_INVALID PERMISSION_MISSING READY LOCKED
APP_MISSING VERSION_MISMATCH CONNECTED RETRY AUTH_DENIED REQUEST_OK REQUEST_FAILED
NETWORK_TIMEOUT NETWORK_ERROR LEASE_LOST STOP_REQUESTED DEADLINE STEP_FAILED RUN_STARTED
RUN_FAILED RUN_FINISHED PROVIDER_FAILED PROVIDER_OK PROVIDER_TIMEOUT RATE_LIMIT
DB_UNAVAILABLE AUDIT_FAILED INTERNAL_ERROR BACKGROUND_FAILED MIGRATION_FAILED MIGRATED
DROPPED CHECKS_FAILED CHECKS_OK QUEUED CANCELLED APPROVED REJECTED
PENDING SKIPPED UNCERTAIN REQUESTED SUCCEEDED FAILED STARTED
""".split()
)
ENUMS = {
    "source": SOURCES,
    "run_event": set(
        """queued started pending approved rejected cancelled failed succeeded uncertain
        step duplicate reserved model_failed redacted approval_requested approval_expired
        approval_rejected approval_escalated approval_approved approval_consumed
        cleanup_requested cleanup_checking cleanup_issued cleanup_closed
        cleanup_skipped cleanup_failed cleanup_interrupted
        power_target_unavailable power_failed power_stopped power_timeout power_accepted
        power_released power_requested""".split()
    ),
    "code": CODES,
    "level": {"INFO", "WARN", "ERROR", "FATAL", "DEBUG"},
    "phase": set(
        "login sso api claim verify finish heartbeat step action host poll start checks load apps forget desktop managed database cleanup expire dispatch_schedules poll_mail migration run openai power".split()
    ),
    "provider": set(
        "redfish ipmi parallels hyperv proxmox vsphere azure aws wol tart libvirt".split()
    ),
    "mode": {"desktop", "full", "managed"},
    "module": set(
        "middleware main audit database scope migrate client transport polling execution worker lease bridge profile commands lifecycle inference routes service queueing actions model".split()
    ),
    "kind": set(
        "ValueError TypeError TimeoutError ConnectionError OSError RuntimeError ImportError PoolTimeout OperationalError IntegrityError KeyError AttributeError Other".split()
    ),
}
NUMBERS = {
    "seq",
    "duration_ms",
    "status",
    "attempt",
    "step",
    "count",
    "line",
    "run",
}
LIMIT = 50 * 1024 * 1024
WEEK = 7 * 86400
SESSION = uuid4().hex
_source = None
_pending = queue.Queue(512)
_lost = 0
_seq = count(1)
_debug_until = 0.0
_version = None


def utc(t=None):
    return datetime.fromtimestamp(
        time.time() if t is None else t, timezone.utc
    ).isoformat(timespec="milliseconds")


def clean(row):
    if (
        not isinstance(row, dict)
        or type(row.get("schema")) is not int
        or row["schema"] != 1
    ):
        raise ValueError
    result = {"schema": 1}
    for key in ("source", "code", "level", "utc"):
        if key not in row:
            raise ValueError
    for key, value in row.items():
        if key in ENUMS and isinstance(value, str) and value in ENUMS[key]:
            result[key] = value
        elif key in NUMBERS and type(value) is int and 0 <= value < 2**63:
            result[key] = value
        elif (
            key == "version"
            and isinstance(value, str)
            and re.fullmatch(r"\d{1,6}\.\d{1,6}\.\d{1,6}", value)
        ):
            result[key] = value
        elif (
            key in ("session", "request_id")
            and isinstance(value, str)
            and re.fullmatch("[0-9a-f]{32}", value)
        ):
            result[key] = value
        elif (
            key == "utc"
            and isinstance(value, str)
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00", value)
        ):
            datetime.fromisoformat(value)
            result[key] = value
    if not all(k in result for k in ("source", "code", "level", "utc")):
        raise ValueError
    return result


def directory(source):
    if source in ("app", "migrate"):
        return Path("/app/diagnostics") / source
    return Path.home() / ".relaydesk-diagnostics" / source


def prune(folder, now):
    for marker in folder.glob("*.active"):
        if marker.stat().st_mtime < now - WEEK:
            marker.unlink(missing_ok=True)
    total = 0
    files = sorted(
        folder.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True
    )
    for f in files:
        stat = f.stat()
        total += stat.st_size
        if stat.st_mtime < now - WEEK or total > LIMIT:
            f.unlink(missing_ok=True)


def interrupted():
    """Only a hint. A second worker may still be active on this account."""
    if _source != "agent":
        return False
    try:
        folder = directory("agent")
        return any(
            marker.stem != SESSION and marker.stat().st_mtime >= time.time() - WEEK
            for marker in folder.glob("*.active")
        )
    except OSError:
        return False


def write(folder, row):
    line = json.dumps(row, separators=(",", ":")) + "\n"
    if row["source"] in ("app", "migrate"):
        try:
            print(line, end="", flush=True)
        except (OSError, ValueError):
            pass
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.parent.is_symlink():
        raise OSError
    if row["source"] == "agent":
        marker = folder / (SESSION + ".active")
        if row.get("phase") == "poll" and row["code"] == "STARTED":
            marker.touch(mode=0o600, exist_ok=False)
        elif row["code"] == "STOP":
            marker.unlink(missing_ok=True)
    # Day boundaries keep old events from living in a continually appended file.
    path = folder / (row["utc"][:10] + "-" + SESSION + ".jsonl")
    if path.exists() and (
        path.stat().st_size + len(line) > 1024 * 1024
        or path.stat().st_mtime < time.time() - WEEK
    ):
        path.rename(folder / (uuid4().hex + ".jsonl"))
        prune(folder, time.time())
    if path.is_symlink():
        raise OSError
    with os.fdopen(
        os.open(
            path,
            os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        ),
        "a",
        encoding="utf-8",
    ) as out:
        out.write(line)


def _writer(folder):
    global _lost
    next_clean = 0
    while True:
        row = _pending.get()
        try:
            if row is None:
                return
            write(folder, row)
            if time.monotonic() >= next_clean:
                prune(folder, time.time())
                next_clean = time.monotonic() + 60
        except Exception:
            _lost += 1
        finally:
            _pending.task_done()


def version():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for candidate in (
        base / "VERSION",
        Path(__file__).resolve().parent.parent / "VERSION",
    ):
        if candidate.is_file():
            value = candidate.read_text().strip()
            if re.fullmatch(r"\d+\.\d+\.\d+", value):
                return value
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("relaydesk")
    except PackageNotFoundError:
        return "unknown"


def start(source, phase=None):
    global _source, _version, _debug_until
    if _source or os.getenv("RELAYDESK_DIAGNOSTICS") == "off":
        return
    try:
        thread = threading.Thread(
            target=_writer, args=(directory(source),), daemon=True
        )
        thread.start()
        _source = source
        if os.getenv("RELAYDESK_DIAGNOSTICS") == "debug":
            _debug_until = time.monotonic() + 900
        atexit.register(stop, thread)
        _version = version()
        event("START", phase=phase)
    except Exception:
        _source = None


def stop(thread):
    event("STOP")
    try:
        _pending.put(None, timeout=0.1)
        thread.join(timeout=1)
    except queue.Full:
        pass


def event(code, level="INFO", exc=None, **fields):
    global _lost
    if not _source or (level == "DEBUG" and time.monotonic() >= _debug_until):
        return
    try:
        if exc is not None:
            kind = type(exc).__name__
            fields["kind"] = kind if kind in ENUMS["kind"] else "Other"
            if exc.__traceback__:
                trace = exc.__traceback__
                while trace:
                    module = trace.tb_frame.f_globals.get("__name__", "")
                    if module.split(".")[0] in {
                        "server",
                        "agent",
                        "host",
                        "relaydesk_client",
                    }:
                        fields["module"] = module.split(".")[-1]
                        fields["line"] = trace.tb_lineno
                    trace = trace.tb_next
        row = dict(
            fields,
            schema=1,
            utc=utc(),
            session=SESSION,
            seq=next(_seq),
            version=_version,
            source=_source,
            level=level,
            code=code,
        )
        if _lost:
            _pending.put_nowait(
                clean(
                    dict(
                        schema=1,
                        utc=utc(),
                        source=_source,
                        level="WARN",
                        code="DROPPED",
                        count=_lost,
                    )
                )
            )
            _lost = 0
        _pending.put_nowait(clean(row))
    except Exception:
        _lost += 1
