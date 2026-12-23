"""Per-repository Factory storage. Legacy files are imported only on the first write."""
import fcntl
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time

DB = "factory.sqlite3"
STATES = ("running", "blocked", "pending", "failed", "done")


def check_directory(root, directory):
    path = Path(directory)
    if not path.name or path.resolve() != root.resolve() / "runs" / path.name:
        raise ValueError(f"run outside repository state root: {path}")


def legacy(root):
    runs, jobs = {}, {}
    for path in (root / "runs").glob("*/state.md"):
        check_directory(root, path.parent)
        lines = path.read_bytes().decode(errors="replace").split("\n")
        fields = dict(line.split(": ", 1) for line in lines if ": " in line)
        runs[str(path.parent)] = (fields, path.stat().st_mtime)
    queue = root / "queue"
    for state in ("pending", "running", "blocked", "failed", "done"):
        for path in (queue / state).glob("*"):
            if path.name.startswith(".") or not path.is_file():
                continue
            if path.name in jobs:
                raise ValueError(f"duplicate legacy queue item {path.name}")
            # The legacy writer delimited records with LF. CR and Unicode separators are task text.
            data = path.read_bytes()
            raw = data.decode(errors="replace")
            task, *lines = raw.split("\n")
            fields = dict(line.split("=", 1) for line in lines if "=" in line)
            directory = str(Path(fields["run"])) if fields.get("run") else ""
            reason = ""
            if not task.strip() or raw.encode() != data:
                reason = "invalid legacy record"
            elif not raw.endswith("\n") or not lines[0].startswith("args="):
                reason = "incomplete legacy record"
            elif directory and directory not in runs:
                reason = "unknown legacy run"
            elif state == "pending" and not directory and (queue / "leases" / (path.name + ".info")).exists():
                # Legacy recovery could return a claim to pending without clearing its lease.
                reason = "unbound legacy claim"
            jobs[path.name] = dict(origin=state, reason=reason, state="failed" if reason else state,
                                   task=task, args=fields.get("args", ""), src=fields.get("src", ""),
                                   run="" if reason else directory, rc=1 if reason else fields.get("rc"))
    repo = queue / "repo"
    return runs, jobs, repo.read_text(errors="replace").strip() if repo.exists() else ""


def event(db, kind, run="", item="", **data):
    db.execute("INSERT INTO events(at,kind,run,item,data) VALUES(?,?,?,?,?)",
               (time.time(), kind, run, item, json.dumps(data)))


def initialize(db, root, locks):
    runs, jobs, repo = legacy(root)
    db.execute("CREATE TABLE runs(dir TEXT PRIMARY KEY, fields TEXT NOT NULL, updated REAL NOT NULL)")
    db.execute("""CREATE TABLE jobs(id TEXT PRIMARY KEY, state TEXT NOT NULL, task TEXT NOT NULL,
                args TEXT, src TEXT, run TEXT, rc INTEGER)""")
    db.execute("""CREATE TABLE leases(item TEXT PRIMARY KEY REFERENCES jobs(id), token TEXT NOT NULL,
                heartbeat REAL NOT NULL, phase TEXT NOT NULL, child TEXT)""")
    db.execute("""CREATE TABLE events(id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL,
                run TEXT, item TEXT, data TEXT NOT NULL)""")
    db.execute("CREATE TABLE checkout(path TEXT, root TEXT NOT NULL)")
    db.execute("INSERT INTO checkout VALUES(?,?)", (repo, str(root.resolve())))
    for directory, (fields, updated) in runs.items():
        db.execute("INSERT INTO runs VALUES(?,?,?)", (directory, json.dumps(fields), updated))
        event(db, "run.imported", directory, status=fields.get("status"))
    for item, job in jobs.items():
        db.execute("INSERT INTO jobs VALUES(:id,:state,:task,:args,:src,:run,:rc)", dict(job, id=item))
        if job["origin"] in ("pending", "running"):
            base = root / "queue" / "leases" / item
            base.parent.mkdir(exist_ok=True)
            # A legacy worker locks pending before moving it. Hold through COMMIT.
            lock = locks.enter_context(Path(str(base) + ".lock").open("a"))
            try:
                fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError(f"legacy supervisor still running for {item}")
            if not (root / "queue" / job["origin"] / item).is_file():
                raise ValueError(f"legacy item {item} moved during import")
        if job["state"] == "running":
            info = Path(str(base) + ".info")
            phase, _, child = info.read_text(errors="replace").strip().partition(" ") if info.exists() else ("", "", "")
            db.execute("INSERT INTO leases VALUES(?,?,?,?,?)",
                       (item, "legacy", info.stat().st_mtime if info.exists() else 0, phase, child))
        event(db, "queue.imported", job["run"], item, state=job["state"], reason=job["reason"])
    if legacy(root) != (runs, jobs, repo):
        raise ValueError("legacy state changed during migration, retry with old runners stopped")
    db.execute("PRAGMA user_version=1")


def connect(root, *, readonly=False):
    path = root / DB
    if readonly and not path.exists():
        return None
    target = path.absolute().as_uri() + "?mode=ro" if readonly else str(path)
    db = sqlite3.connect(target, timeout=15, isolation_level=None, uri=readonly)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        if readonly:
            db.close()
            return None
        # Serialize the first WAL setup as well as import across simultaneous CLI starts.
        with (root / ".factory.lock").open("a") as lock, ExitStack() as locks, db:
            fcntl.lockf(lock, fcntl.LOCK_EX)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("PRAGMA user_version").fetchone()[0]:
                initialize(db, root, locks)
    elif version != 1:
        raise ValueError(f"unsupported Factory schema {version} in {root}")
    if db.execute("SELECT root FROM checkout").fetchone()[0] != str(root.resolve()):
        raise ValueError(f"database belongs to a different state root: {path}")
    return db


def snapshot(root):
    db = connect(root, readonly=True)
    if db is None:
        return legacy(root)
    try:
        db.execute("BEGIN")
        runs = {d: (json.loads(data), updated) for d, data, updated in db.execute("SELECT * FROM runs")}
        jobs = {row["id"]: dict(row) for row in db.execute("SELECT * FROM jobs")}
        return runs, jobs, db.execute("SELECT path FROM checkout").fetchone()[0]
    finally:
        db.close()


def atomic_file(path, text, updated=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(text)
    if updated is not None:
        os.utime(f.name, (updated, updated))
    os.replace(f.name, path)


def read_run(db, directory):
    row = db.execute("SELECT fields,updated FROM runs WHERE dir=?", (directory,)).fetchone()
    if not row:
        raise ValueError(f"unknown run {directory}")
    return json.loads(row[0]), row[1]


def project(db, root, directory):
    check_directory(root, directory)
    path = Path(directory) / "state.md"
    # A delayed writer must publish the newest committed version, never its old copy.
    with (path.parent / ".state.lock").open("a") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        fields, updated = read_run(db, directory)
        text = "".join(f"{k}: {v}\n" for k, v in fields.items())
        if not path.exists() or path.read_bytes() != text.encode() or abs(path.stat().st_mtime - updated) > 0.001:
            atomic_file(path, text, updated)


def update_run(db, directory, changes, *, create=False):
    fields = {} if create else read_run(db, directory)[0]
    if "status" in changes:
        old, new = fields.get("status"), changes["status"]
        allowed = {None: ("running",), "running": ("done", "failed", "blocked", "abandoned"),
                   "blocked": ("running", "done", "failed"), "failed": ("running",)}
        if old != new and new not in allowed.get(old, ()):
            raise ValueError(f"invalid run transition {old} -> {new}")
    if not create and all(fields.get(k) == v for k, v in changes.items()):
        return
    fields.update(changes)
    if create:
        db.execute("INSERT INTO runs VALUES(?,?,?)", (directory, json.dumps(fields), time.time()))
    else:
        db.execute("UPDATE runs SET fields=?, updated=? WHERE dir=?", (json.dumps(fields), time.time(), directory))
    event(db, "run.created" if create else "run.updated", directory, changes=changes)


def history(root, directory=None):
    db = connect(root, readonly=True)
    if db is not None:
        for row in db.execute("SELECT * FROM events WHERE (? IS NULL OR run=?) ORDER BY id", (directory, directory)):
            print(json.dumps(dict(row, data=json.loads(row["data"]))))


def main(root, cmd, *args):
    if args and cmd in ("create", "set", "events", "get", "owner"):
        directory = str(Path(args[0]))
        check_directory(root, directory)
        args = (directory, *args[1:])
    if cmd == "events":
        return history(root, *args)
    if cmd == "get":
        directory, key = args
        db = connect(root, readonly=True)
        fields = read_run(db, directory)[0] if db else legacy(root)[0][directory][0]
        print(fields.get(key, ""))
        return
    if cmd in ("find", "owner", "used"):
        runs = snapshot(root)[0]
        if cmd == "find":
            prefix, days = args
            cutoff = time.time() - float(days) * 86400
            matches = [(t, d) for d, (s, t) in runs.items() if t > cutoff and s.get("status") == "running"
                       and re.fullmatch(re.escape(prefix) + r"-\d{8}-\d{6}(-\d+)?", Path(d).name)]
            if matches:
                print(max(matches)[1])
            return
        for d, (s, _) in runs.items():
            if s.get("status") != "running" and not s.get("steward", "").startswith(("fixing", "watching")):
                continue
            if cmd == "used":
                print(s.get("worktree", ""))
            elif d != args[0] and (s.get("branch") == args[1] or s.get("worktree") == args[2]):
                print(d)
                break
        return
    directory, *pairs = args
    changes = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not re.fullmatch("[a-z_][a-z0-9_]*", key):
            raise ValueError(f"invalid field {pair}")
        changes[key] = value.replace("\n", " ")
    db = connect(root)
    dirty = [directory]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "create":
            for d, data in db.execute("""SELECT dir,fields FROM runs WHERE updated < ?
                    AND NOT EXISTS (SELECT 1 FROM jobs WHERE run=dir AND state IN ('pending','running'))""", (time.time()-86400,)):
                if json.loads(data).get("status") == "running":
                    update_run(db, d, {"status": "abandoned"})
                    dirty.append(d)
        update_run(db, directory, changes, create=cmd == "create")
        if cmd == "create" and "FACTORY_CLAIM" in os.environ:
            item, token = os.environ["FACTORY_CLAIM"].split(":", 1)
            bound = db.execute("""UPDATE jobs SET run=? WHERE id=? AND state='running' AND run=''
                AND EXISTS (SELECT 1 FROM leases WHERE item=? AND token=? AND phase='claimed')""",
                (directory, item, item, token))
            if bound.rowcount != 1:
                raise ValueError(f"lost claim for {item}")
            event(db, "queue.bound", directory, item)
    for d in dirty:
        if Path(d).is_dir():
            project(db, root, d)


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), *sys.argv[2:])
    except (ValueError, KeyError, OSError, sqlite3.Error) as err:
        print(f"agent-state: {err}", file=sys.stderr)
        sys.exit(2)
