"""Review and save a local support bundle without starting any worker."""

import argparse
import heapq
import io
import json
import os
import platform
import re
import sys
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from . import WEEK, clean, directory, utc

MAX_ROWS = 8000
MAX_BYTES = 5 * 1024 * 1024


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


def local_rows(source):
    folder = directory(source)
    if folder.is_symlink() or folder.parent.is_symlink():
        return
    for path in sorted(folder.glob("*.jsonl"), key=lambda path: path.name):
        try:
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_mtime < time.time() - WEEK
            ):
                continue
            with path.open("rb") as stream:
                while line := stream.readline(2048):
                    yield line
        except OSError:
            yield b""


def parse(lines, sources, counts):
    for line in lines:
        try:
            row = clean(json.loads(line))
            if row["source"] not in sources:
                raise ValueError
            yield row
        except (ValueError, TypeError, RecursionError):
            counts["invalid"] += 1


def pack(files):
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    data = stream.getvalue()
    if len(data) > MAX_BYTES:
        raise ValueError("Bundle too large")
    return data


def bundle(lines, sources, now=None, environment=None):
    now = now or time.time()
    counts = Counter()

    recent = []
    errors = deque(maxlen=500)
    sessions = {}
    oldest, latest = utc(now - WEEK), utc(now + 60)
    for index, row in enumerate(parse(lines, sources, counts)):
        if row["utc"] < oldest or row["utc"] > latest:
            counts["outside_retention"] += 1
            continue
        if row["code"] == "DROPPED":
            counts["dropped"] += row.get("count", 1)
        if len(recent) == MAX_ROWS:
            counts["overflow"] += 1
        item = (row["utc"], index, row)
        if len(recent) < MAX_ROWS:
            heapq.heappush(recent, item)
        else:
            heapq.heappushpop(recent, item)
        if row["level"] in ("ERROR", "FATAL", "WARN"):
            errors.append(row)
        if row["code"] in ("START", "STOP") and "session" in row:
            sessions.setdefault(row["session"], set()).add(row["code"])
    # Preserve failures even under a flood of low-priority events.
    unique = {id(row): row for _, _, row in recent}
    unique.update({id(row): row for row in errors})
    rows = sorted(unique.values(), key=lambda row: (row["utc"], row.get("seq", 0)))
    last = max(
        (
            r["utc"]
            for r in rows
            if r["level"] in ("WARN", "ERROR", "FATAL")
            and r["code"] != "CONTAINER_STATUS"
        ),
        default=utc(now),
    )
    anchor = datetime.fromisoformat(last).timestamp()
    since, until = utc(anchor - 600), utc(min(anchor + 300, now))
    selected = [
        r for r in rows if since <= r["utc"] <= until or r["code"] == "CONTAINER_STATUS"
    ]
    counts["outside_window"] = len(rows) - len(selected)
    aliases = {}
    timeline = []
    groups = Counter()
    for r in selected:
        if "run" in r:
            r["run"] = aliases.setdefault(r["run"], f"run-{len(aliases) + 1}")
        key = (
            r.get("version"),
            r["source"],
            r["code"],
            r.get("phase"),
            r.get("kind"),
            r.get("module"),
            r.get("line"),
        )
        if r["level"] in ("WARN", "ERROR", "FATAL"):
            groups[key] += 1
        if (
            timeline
            and r["code"] in ("RETRY", "NETWORK_ERROR", "NETWORK_TIMEOUT")
            and all(
                timeline[-1].get(k) == r.get(k)
                for k in ("source", "phase", "code", "session", "run", "status")
            )
        ):
            previous = timeline.pop()
            r["first"] = previous.get("first", previous["utc"])
            r["count"] = previous.get("count", 1) + 1
        timeline.append(r)
    case = "RD-" + uuid4().hex[:12].upper()
    present = sorted({r["source"] for r in timeline})
    missing = sorted(set(sources) - set(present))
    manifest = dict(
        schema=1,
        case=case,
        since=since,
        until=until,
        sources=present,
        missing=missing,
        counts=dict(counts),
        sessions_without_stop=sum(v == {"START"} for v in sessions.values()),
    )
    env = environment or dict(os=platform.system(), architecture=platform.machine())
    env["version"] = version()
    env["observed_versions"] = sorted(
        {r["version"] for r in selected if "version" in r}
    )
    env["modes"] = sorted({r["mode"] for r in selected if "mode" in r})
    problem = next(
        (r for r in timeline if r["level"] in ("WARN", "ERROR", "FATAL")), None
    )
    ok = next(
        (
            r
            for r in reversed(timeline)
            if r["level"] == "INFO"
            and r["code"] not in ("START", "STOP", "CONTAINER_STATUS")
            and (not problem or r["utc"] <= problem["utc"])
        ),
        None,
    )
    first = problem["code"] if problem else "None recorded"
    advice = {
        "AUTH_DENIED": "Check the registration or sign-in permissions.",
        "DB_UNAVAILABLE": "Ask the operator to check database health.",
        "PERMISSION_MISSING": "Recheck desktop permissions.",
        "LOCKED": "Unlock the session locally.",
    }.get(first, "Review the first failure and associated request IDs.")
    if any(
        r["code"]
        in (
            "INTERRUPTED",
            "LEASE_LOST",
            "STOP_REQUESTED",
            "DEADLINE",
            "RUN_FAILED",
            "UNCERTAIN",
        )
        for r in timeline
    ):
        advice = "Side effects may be incomplete. Inspect the target before retrying."
    summary = [
        f"Relaydesk {env['version']} · {case}",
        f"{since} to {until}",
        f"Sources: {', '.join(present) or 'none'}",
        f"Missing locally: {', '.join(missing) or 'none'}",
        "Remote systems are not collected.",
        f"First warning or error: {first}",
        f"Last successful phase before it: {ok['code'] if ok else 'unknown'}",
        advice,
        f"Sessions without a stop marker: {manifest['sessions_without_stop']} (may still be running)",
        "Occurrences by version, source, code, phase, exception and location:",
    ]
    summary.extend(
        f"{count} × {' / '.join(str(v) for v in key if v is not None)}"
        for key, count in groups.most_common(30)
    )
    files = {
        "summary.txt": "\n".join(summary) + "\n",
        "timeline.jsonl": "".join(json.dumps(r) + "\n" for r in timeline),
        "manifest.json": json.dumps(manifest, indent=2),
        "environment.json": json.dumps(env, indent=2),
    }
    return (
        f"Relaydesk-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{case}.zip",
        files,
    )


def save(name, data, folder):
    path = folder / name
    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
    ) as stream:
        try:
            stream.write(data)
            stream.flush()
        except OSError:
            stream.close()
            path.unlink(missing_ok=True)
            raise
    return path


def local(source):
    def entries():
        yield from local_rows(source)
        if source == "agent":
            marker = Path.home() / ".relaydesk-helper-failure"
            try:
                if (
                    not marker.is_symlink()
                    and marker.is_file()
                    and marker.stat().st_size < 16
                ):
                    stamp = marker.stat().st_mtime
                    code = int(marker.read_text())
                    yield json.dumps(
                        dict(
                            schema=1,
                            source="native",
                            utc=utc(stamp),
                            code="HELPER_FAILED",
                            level="ERROR",
                            exit_code=code,
                        )
                    )
            except (ValueError, OSError):
                pass

    return bundle(entries(), {source, "native"} if source == "agent" else {source})


def cli(source, argv):
    parser = argparse.ArgumentParser(
        description="Review local diagnostics or save a private ZIP without connecting."
    )
    parser.add_argument("action", choices=("preview", "export"))
    parser.add_argument("--output", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        name, files = local(source)
        data = pack(files)
        print(files["summary.txt"], len(data), "bytes")
        if args.action == "preview":
            for key, content in files.items():
                if key != "summary.txt":
                    print(key, content)
        else:
            print(save(name, data, args.output))
    except (OSError, ValueError):
        parser.error("Cannot create diagnostics. Check storage and permissions.")
    return 0
