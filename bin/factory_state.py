"""Per-repository Factory storage. Legacy files are imported only on the first write."""
import fcntl
from contextlib import ExitStack, contextmanager, nullcontext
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
    create_v2_tables(db)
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
    db.execute("PRAGMA user_version=2")


def create_v2_tables(db):
    db.execute("""CREATE TABLE job_meta(item TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                paths TEXT NOT NULL, provider TEXT, max_seconds INTEGER, max_retries INTEGER,
                max_reviews INTEGER, max_usd REAL)""")
    db.execute("""CREATE TABLE budgets(dir TEXT PRIMARY KEY REFERENCES runs(dir), max_seconds INTEGER,
                max_retries INTEGER, max_reviews INTEGER, max_usd REAL, started REAL, deadline REAL,
                retries INTEGER NOT NULL DEFAULT 0, reviews INTEGER NOT NULL DEFAULT 0,
                worker_started INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE actions(key TEXT PRIMARY KEY, repo TEXT NOT NULL, op TEXT NOT NULL,
                target TEXT NOT NULL, request TEXT NOT NULL, state TEXT NOT NULL, result TEXT,
                pr TEXT, updated REAL NOT NULL)""")


def migrate_v2(db):
    # v1 gained no tables beyond initialize's; v2 adds job metadata, budgets and shipping actions.
    create_v2_tables(db)
    db.execute("PRAGMA user_version=2")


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
    elif version == 1:
        # v1 read-only snapshots (board, list, stats) keep working without the v2 tables.
        if not readonly:
            # A v1 database copied under another root must not be migrated into it.
            if db.execute("SELECT root FROM checkout").fetchone()[0] != str(root.resolve()):
                raise ValueError(f"database belongs to a different state root: {path}")
            with (root / ".factory.lock").open("a") as lock, db:
                fcntl.lockf(lock, fcntl.LOCK_EX)
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] == 1:
                    migrate_v2(db)
    elif version != 2:
        raise ValueError(f"unsupported Factory schema {version} in {root}")
    if db.execute("SELECT root FROM checkout").fetchone()[0] != str(root.resolve()):
        raise ValueError(f"database belongs to a different state root: {path}")
    return db


def read_snapshot(db):
    runs = {d: (json.loads(data), updated) for d, data, updated in db.execute("SELECT * FROM runs")}
    jobs = {row["id"]: dict(row) for row in db.execute("SELECT * FROM jobs")}
    return runs, jobs, db.execute("SELECT path FROM checkout").fetchone()[0]


def snapshot(root):
    db = connect(root, readonly=True)
    if db is None:
        return legacy(root)
    try:
        db.execute("BEGIN")
        return read_snapshot(db)
    finally:
        db.close()


def is_paused(db):
    """Pause state is the latest queue.paused/queue.resumed event, defaulting to active."""
    row = db.execute("SELECT kind FROM events WHERE kind IN ('queue.paused','queue.resumed')"
                     " ORDER BY id DESC LIMIT 1").fetchone()
    return row is not None and row[0] == "queue.paused"


def pending_revisions(db):
    # A job can return to pending with the same ID and task after an answer or recovery.
    return dict(db.execute("SELECT item, CAST(MAX(id) AS TEXT) FROM events "
                           "WHERE kind IN ('queue.added','queue.pending') GROUP BY item"))


def pending_revision(db, item):
    return pending_revisions(db).get(item, "0")


def board_snapshot(root):
    """Runs, jobs, checkout, pause, metadata and budgets in one read transaction.

    File-only and v1 repositories are read without creating or migrating anything."""
    db = connect(root, readonly=True)
    if db is None:
        runs, jobs, repo = legacy(root)
        return {"runs": runs, "jobs": jobs, "repo": repo, "paused": False, "meta": {}, "budgets": {}}
    try:
        db.execute("BEGIN")
        runs, jobs, repo = read_snapshot(db)
        revisions = pending_revisions(db)
        for item, job in jobs.items():
            job["revision"] = revisions.get(item, "0")
        paused = is_paused(db)
        meta, budgets = {}, {}
        if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
            meta = {row["item"]: dict(row) for row in db.execute("SELECT * FROM job_meta")}
            budgets = {row["dir"]: dict(row) for row in db.execute("SELECT * FROM budgets")}
        return {"runs": runs, "jobs": jobs, "repo": repo, "paused": paused, "meta": meta, "budgets": budgets}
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


@contextmanager
def pr_lock(directory):
    # Serialize PR reassignment with dispatch without holding SQLite across network calls.
    with (Path(directory) / ".pr.lock").open("a") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        yield


def check_pr(fields, expected, revision=None):
    if expected is not None and fields.get("pr") != expected:
        raise ValueError("PR changed while monitoring")
    if revision is not None and (fields.get("steward_rev") or "0") != revision:
        raise ValueError("watcher changed while monitoring")


def update_run(db, directory, changes, *, create=False):
    fields = {} if create else read_run(db, directory)[0]
    check_pr(fields, changes.pop("expected_pr", None), changes.pop("expected_rev", None))
    if changes.pop("expected_steward", fields.get("steward")) != fields.get("steward"):
        raise ValueError("steward changed while checking PR")
    if "pr" in changes and changes["pr"] != fields.get("pr") and fields.get("pr"):
        # Preserve the run's round budget, but never carry a pending reply to a new PR.
        changes["steward_rev"] = str(int(fields.get("steward_rev") or "0") + 1)
        if not fields.get("steward_first_pr"):
            changes["steward_first_pr"] = fields["pr"]
        for key in ("pr_outcome", "steward", "steward_post", "steward_terminal", "steward_started", "steward_poll"):
            if fields.get(key):
                changes.setdefault(key, "")
    if "status" in changes:
        old, new = fields.get("status"), changes["status"]
        if fields.get("budget_block") and new != "blocked":
            raise ValueError("cannot resume or finish a budget-blocked run")
        if old == "running" and new == "done" and db.execute(
                "SELECT 1 FROM budgets WHERE dir=? AND deadline<=?", (directory, time.time())).fetchone():
            raise ValueError("duration limit reached")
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


class Blocked(Exception):
    """A budget boundary refused work; the launcher maps it to exit 4."""


def bind_budget(db, directory, item):
    meta = db.execute("SELECT * FROM job_meta WHERE item=?", (item,)).fetchone()
    if not meta:
        return
    db.execute("INSERT OR IGNORE INTO budgets(dir,max_seconds,max_retries,max_reviews,max_usd)"
               " VALUES(?,?,?,?,?)", (directory, meta["max_seconds"], meta["max_retries"],
                                       meta["max_reviews"], meta["max_usd"]))

    event(db, "budget.bound", directory, item, max_seconds=meta["max_seconds"],
          max_retries=meta["max_retries"], max_reviews=meta["max_reviews"], max_usd=meta["max_usd"])


def block(db, directory, reason):
    fields, _ = read_run(db, directory)
    if fields.get("status") == "running":
        update_run(db, directory, {"status": "blocked", "budget_block": reason})
    event(db, "budget.blocked", directory, reason=reason)


def budget_main(root, directory, sub, expected=None, revision=None):
    check_directory(root, directory)
    db = connect(root)
    blocked = None
    with db:
        db.execute("BEGIN IMMEDIATE")
        fields, _ = read_run(db, directory)
        check_pr(fields, expected, revision)
        row = db.execute("SELECT * FROM budgets WHERE dir=?", (directory,)).fetchone()
        if not row:
            return
        now = time.time()
        deadline = row["deadline"]
        if row["max_usd"] is not None:
            blocked = "dollar cap unsupported: requested dollar cap cannot be guaranteed"
        elif sub == "expire" or (deadline is not None and now >= deadline):
            blocked = "duration limit reached"
        elif fields.get("budget_block"):
            blocked = fields["budget_block"]
        elif sub == "start" and deadline is None and row["max_seconds"] is not None:
            deadline = now + row["max_seconds"]
            db.execute("UPDATE budgets SET started=?, deadline=? WHERE dir=?", (now, deadline, directory))
            event(db, "budget.started", directory, deadline=deadline)
        elif sub in ("worker", "retry", "review"):
            if sub == "worker":
                if not row["worker_started"]:
                    db.execute("UPDATE budgets SET worker_started=1 WHERE dir=?", (directory,))
                    event(db, "budget.worker", directory)
                    return deadline
                sub = "retry"
            counter = "retries" if sub == "retry" else "reviews"
            limit = row["max_" + counter]
            if limit is not None and row[counter] >= limit:
                blocked = f"{sub} limit reached"
            else:
                db.execute(f"UPDATE budgets SET {counter}={counter}+1 WHERE dir=?", (directory,))
                event(db, f"budget.{sub}", directory)
        if blocked:
            block(db, directory, blocked)
    # Raising inside the transaction would discard the block.
    if blocked:
        project(db, root, directory)
        raise Blocked(blocked)
    return deadline


def history(root, directory=None):
    db = connect(root, readonly=True)
    if db is not None:
        for row in db.execute("SELECT * FROM events WHERE (? IS NULL OR run=?) ORDER BY id", (directory, directory)):
            print(json.dumps(dict(row, data=json.loads(row["data"]))))


def main(root, cmd, *args):
    if args and cmd in ("create", "set", "events", "get", "owner", "budget"):
        directory = str(Path(args[0]))
        check_directory(root, directory)
        args = (directory, *args[1:])
    if cmd == "events":
        return history(root, *args)
    if cmd == "budget":
        deadline = budget_main(root, *args)
        if deadline is not None:
            print(deadline)
        return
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
    reassign = cmd == "set" and ("pr" in changes or "steward_rev" in changes)
    with (pr_lock(directory) if reassign else nullcontext()), db:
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
            bind_budget(db, directory, item)
    for d in dirty:
        if Path(d).is_dir():
            project(db, root, d)


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), *sys.argv[2:])
    except Blocked as err:
        print(f"agent-state: {err}", file=sys.stderr)
        sys.exit(4)
    except (ValueError, KeyError, OSError, sqlite3.Error) as err:
        print(f"agent-state: {err}", file=sys.stderr)
        sys.exit(2)
