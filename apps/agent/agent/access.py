"""Local consent belongs to one verified profile revision, never the console."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from agent.discovery import MAX_APPS


class GrantLimit(ValueError):
    """The local profile already contains the maximum number of grants."""


@contextmanager
def database():
    directory = Path.home() / ".relaydesk"
    directory.mkdir(mode=0o700, exist_ok=True)
    file = directory / "access.sqlite3"
    if not file.exists():
        file.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(file, timeout=1)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS grants (
            revision TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY(revision,path))""")
        yield db


def grants(db, revision):
    return {
        row[0]
        for row in db.execute("SELECT path FROM grants WHERE revision=?", (revision,))
    }


def allowed(revision):
    try:
        with database() as db:
            return grants(db, revision)
    except (OSError, sqlite3.Error):
        return set()


def clear(revision):
    if revision:
        with database() as db:
            db.execute("DELETE FROM grants WHERE revision=?", (revision,))


def prune(db, revision, inventory):
    selected = grants(db, revision)
    for missing in selected.difference(inventory.values()):
        db.execute(
            "DELETE FROM grants WHERE revision=? AND path=?", (revision, missing)
        )
    return selected.intersection(inventory.values())


def reconcile(revision, inventory):
    if revision:
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            prune(db, revision, inventory)


def apps(revision, request):
    from agent.discovery import LocalCatalog, discover

    path = request.get("path")
    if path is not None:
        if type(request.get("allow")) is not bool or not isinstance(path, str):
            raise ValueError()
        # A revoke needs no discovery. An addition must match a local registration.
        if (
            request["allow"]
            and path not in discover(managed=True, target=path).values()
        ):
            raise ValueError()
        with database() as db:
            if request["allow"]:
                db.execute(
                    "INSERT OR IGNORE INTO grants VALUES (?,?)", (revision, path)
                )
            else:
                db.execute(
                    "DELETE FROM grants WHERE revision=? AND path=?", (revision, path)
                )
            selected = grants(db, revision)
            if len(selected) > MAX_APPS:
                raise GrantLimit()
            return {"allowed": sorted(selected)}

    catalog = LocalCatalog(managed=True)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        selected = prune(db, revision, catalog.apps)
    entries = [
        dict(name=name, path=target, allowed=target in selected, **catalog.details.get(target, {}))
        for name, target in sorted(
            catalog.apps.items(), key=lambda item: (item[1] not in selected, item[0].casefold())
        )
    ]
    result = {"apps": entries}
    if catalog.unavailable:
        result["unavailable"] = catalog.unavailable
    return result


class AccessGuard:
    """Stop at the next lease check if a required local grant was withdrawn."""

    def __init__(self, stop, revision, paths):
        self.stop = stop
        self.revision = revision
        self.paths = set(paths)

    def exists(self):
        return self.stop.exists() or not self.paths.issubset(allowed(self.revision))
