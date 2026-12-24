"""Per-repository Factory storage. Legacy files are imported only on the first write."""
import fcntl
from contextlib import ExitStack, contextmanager, nullcontext
from graphlib import CycleError, TopologicalSorter
import json
import math
import os
from pathlib import Path
import posixpath
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

DB = "factory.sqlite3"
STATES = ("running", "blocked", "pending", "failed", "done")
PROVIDER_DEFAULT = "claude"
ABANDON_AGE = 24 * 3600


def normalize_path(path):
    if not path or path == "." or path.startswith("/") or "\\" in path:
        raise ValueError(f"invalid file path {path!r}")
    norm = posixpath.normpath(path)
    if norm == ".." or norm.startswith("../") or norm.startswith("/") or not norm or norm == ".":
        raise ValueError(f"path escapes the repository: {path}")
    return norm


def paths_conflict(a, b):
    """Equal paths and ancestor/descendant pairs conflict; sibling prefixes stay independent."""
    if a == b:
        return True
    sa, sb = a.split("/"), b.split("/")
    n = min(len(sa), len(sb))
    return sa[:n] == sb[:n]


def parse_meta(args, *, queue=False):
    """Split declaration flags (before `--`) from ordinary workflow arguments (the rest)."""
    meta = dict(paths=[], after=[], provider=PROVIDER_DEFAULT, max_seconds=None, max_retries=None,
                max_reviews=None, max_usd=None)
    workflow = []
    args = iter(args)
    for arg in args:
        if arg == "--":
            workflow.extend(args)
            break
        if arg.startswith("--after="):
            raise ValueError("use --after <job-id>")
        if arg not in ("--after", "--files", "--provider", "--max-seconds", "--max-retries", "--max-reviews", "--max-usd"):
            workflow.append(arg)
            continue
        value = next(args, None)
        if not value or value.startswith("--"):
            raise ValueError(f"{arg} needs a value")
        if arg == "--after":
            if not queue:
                raise ValueError("--after requires agent-queue add")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
                raise ValueError(f"invalid dependency {value!r}")
            if value in meta["after"]:
                raise ValueError(f"duplicate dependency {value}")
            meta["after"].append(value)
        elif arg == "--files":
            meta["paths"].append(normalize_path(value))
        elif arg == "--provider":
            meta["provider"] = value
        elif arg == "--max-usd":
            amount = float(value)
            if not math.isfinite(amount) or amount < 0:
                raise ValueError("invalid dollar cap")
            meta["max_usd"] = amount
        else:
            number = int(value)
            if not (1 if arg == "--max-seconds" else 0) <= number < 2**63:
                raise ValueError(f"invalid {arg} limit")
            meta[arg[2:].replace("-", "_")] = number
    meta["workflow"] = " ".join(workflow)
    return meta


def _budget_limit(budget):
    merged = {}
    for key in budget:
        if key not in ("max_seconds", "max_retries", "max_reviews", "max_usd"):
            raise ValueError(f"unknown key {key} in default_budget")
    for key in ("max_seconds", "max_retries", "max_reviews", "max_usd"):
        if key not in budget or budget[key] is None:
            continue
        value = budget[key]
        if key == "max_usd":
            if type(value) not in (int, float):
                raise ValueError(f"invalid default_budget.{key}")
            if not math.isfinite(value) or value < 0:
                raise ValueError("invalid dollar cap")
            merged[key] = float(value)
        else:
            if type(value) is not int:
                raise ValueError(f"invalid default_budget.{key}")
            if not (1 if key == "max_seconds" else 0) <= value < 2**63:
                raise ValueError(f"invalid {key} limit in default_budget")
            merged[key] = value
    return merged


def shared_limits(base):
    limits = {"global": 4, "per_repo": 2, "default_budget": {}}
    try:
        data = json.loads((base / "factory.json").read_text())
    except FileNotFoundError:
        return limits
    if not isinstance(data, dict):
        raise ValueError("expected an object in factory.json")
    for key in ("global", "per_repo"):
        value = data.get(key, limits[key])
        if type(value) is not int or value < 1:
            raise ValueError(f"expected a positive {key} limit in factory.json")
        limits[key] = value
    budget = data.get("default_budget")
    if budget is not None:
        if not isinstance(budget, dict):
            raise ValueError("expected an object in default_budget")
        limits["default_budget"] = _budget_limit(budget)
    return limits


def claude_cache_exhausted():
    """Claude Code's own usage cache (~/.claude/statusline/.usage-cache.json), written by
    herdr/mods/agent-usage/claude-statusline.mjs. Top-level `fiveHour`/`sevenDay` are peak
    percentages and their `*Resets` are Unix milliseconds."""
    path = Path.home() / ".claude" / "statusline" / ".usage-cache.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    now = time.time() * 1000
    for key in ("fiveHour", "sevenDay"):
        pct, resets = data.get(key), data.get(key + "Resets")
        if type(pct) in (int, float) and 0 <= pct <= 100 \
                and type(resets) in (int, float) and resets > now and pct >= 100:
            return True
    return False


def pi_provider():
    """Match the quota writer's provider keys, with project settings taking precedence."""
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR") or "~/.pi/agent").expanduser()
    for path in (Path(".pi/settings.json"), agent / "settings.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        provider = data.get("defaultProvider") if isinstance(data, dict) else None
        if isinstance(provider, str) and provider:
            if provider in ("anthropic", "claude-bridge"):
                return "claude"
            if provider in ("openai", "openai-codex"):
                return "codex"
            return provider
    return "pi"


def quota_exhausted(provider):
    cache = Path.home() / ".local/state/herdr-usage/quotas"
    account = os.environ.get("PI_HERDR_ACCOUNT") or None
    now = time.time() * 1000
    latest = {}
    for path in cache.glob("*.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("v") != 1 or data.get("provider") != provider:
            continue
        at = data.get("at")
        if data.get("account") != account or type(at) not in (int, float) or not 0 < at <= now:
            continue
        for name in ("week", "fiveHour"):
            window = data.get(name)
            if not isinstance(window, dict):
                continue
            pct, resets = window.get("pct"), window.get("resets")
            if type(pct) not in (int, float) or not 0 <= pct <= 100 or type(resets) is not int or resets <= now:
                continue
            if name not in latest or at > latest[name][0]:
                latest[name] = at, pct
            elif at == latest[name][0] and pct != latest[name][1]:
                latest[name] = at, None
    if any(pct == 100 for _, pct in latest.values()):
        return True
    return provider == "claude" and claude_cache_exhausted()


def defer_reason(limits, running, global_running, per_repo_running, paused, meta, provider):
    """Read-only: why a pending item cannot be admitted, or None when eligible.
    `running` is the list of running jobs with declared paths (for conflict checks)."""
    if paused:
        return "queue paused"
    if global_running >= limits["global"]:
        return "global limit reached"
    if per_repo_running >= limits["per_repo"]:
        return "repository limit reached"
    if meta and meta.get("paths"):
        declared = json.loads(meta["paths"])
        for job in running:
            if job.get("paths") and any(paths_conflict(mine, other)
                                          for mine in declared for other in json.loads(job["paths"])):
                return "conflicting files: " + job["id"]
    if quota_exhausted(provider):
        return "provider quota exhausted"
    return None


def live(phase, child, directory):
    if phase == "pid" and child.isdigit() and int(child) > 0:
        try:
            os.kill(int(child), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    if phase == "terminal" and child and not (directory and (Path(directory) / ".exited").exists()):
        try:
            result = subprocess.check_output(["hc", "get", child, "--json"], timeout=5, stderr=subprocess.DEVNULL)
            info = json.loads(result)
            return isinstance(info, dict) and info.get("state") == "live"
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
    return False


def _probe(directory, name, record_lock):
    """Read-only, non-creating lock probe: True when someone holds `name`.
    `record_lock` selects the primitive the holder uses: fcntl record locks (lockf, as zsh's
    `zsystem flock`) for `.main.lock`, BSD `flock` (as factory_budget) for `.helpers.lock`.
    A shared request conflicts with the holder's exclusive lock but never creates or writes."""
    path = Path(directory) / name if directory else None
    if not path or not path.exists():
        return False
    try:
        f = open(path, "r")
    except OSError:
        return False
    try:
        if record_lock:
            fcntl.lockf(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        else:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        f.close()
    return False


def helpers_active(directory):
    return _probe(directory, ".helpers.lock", record_lock=False)


def main_active(directory):
    """A standalone main process (agent-run) holds `.main.lock` for its whole lifetime."""
    return _probe(directory, ".main.lock", record_lock=True)


def owned_run_dirs(jobs):
    """Run directories referenced by any job, in any state. Queue ownership never counts as direct."""
    return {j.get("run") for j in jobs.values() if j.get("run")}


def direct_occupied(directory, fields, updated, owned, now=None):
    """One occupancy predicate for direct runs: a queue-owned run is never direct; a live main
    or helper (`.main.lock`/`.helpers.lock`) reserves the slot regardless of status; otherwise
    only a fresh `running` record within `ABANDON_AGE` occupies it. Used by capacity and
    declared-path reservation so they cannot disagree."""
    if directory in owned:
        return False
    now = time.time() if now is None else now
    # Do not touch the launcher's lock during startup. Fresh runs already own a slot.
    if fields.get("status") == "running" and updated >= now - ABANDON_AGE:
        return True
    return main_active(directory) or helpers_active(directory)


def running_declarations(runs, jobs, meta=None):
    """Every running owner that declared paths, for conflict checks: running queue jobs and
    direct runs that still hold their slot (see `direct_occupied`). Returns [{id, paths(JSON string)}]."""
    meta = meta or {}
    declared = []
    for jid, job in jobs.items():
        if job.get("state") != "running":
            continue
        m = meta.get(jid)
        paths = m.get("paths") if m else None
        if paths and paths != "[]":
            declared.append({"id": jid, "paths": paths})
    owned = owned_run_dirs(jobs)
    now = time.time()
    for directory, (fields, updated) in runs.items():
        if fields.get("paths") and direct_occupied(directory, fields, updated, owned, now):
            declared.append({"id": directory, "paths": fields["paths"]})
    return declared


def running_capacity(runs, jobs, now=None):
    """One capacity number for admission and the board: each running job (including unbound
    claims) plus each occupying direct run (see `direct_occupied`)."""
    now = time.time() if now is None else now
    running_jobs = sum(1 for j in jobs.values() if j.get("state") == "running")
    owned = owned_run_dirs(jobs)
    direct = sum(1 for directory, (fields, updated) in runs.items()
                 if direct_occupied(directory, fields, updated, owned, now))
    return running_jobs + direct


def stale_direct_run(directory, fields, updated, owned, now=None):
    """A direct running run that no longer occupies a slot is freed (abandoned) by the 24h rule."""
    return (directory not in owned and fields.get("status") == "running"
            and not direct_occupied(directory, fields, updated, owned, now))


def local_runs_jobs(db):
    runs = {d: (json.loads(data), updated) for d, data, updated in db.execute("SELECT * FROM runs")}
    jobs = {row["id"]: dict(row) for row in db.execute("SELECT * FROM jobs")}
    return runs, jobs


def sibling_running(root):
    try:
        runs, jobs, _ = snapshot(root)
    except (ValueError, OSError) as err:
        raise ValueError(f"unreadable sibling repository {root}: {err}")
    return running_capacity(runs, jobs)


@contextmanager
def admission(root):
    """Shared admission: open the local database (migrating if needed), take the shared lock,
    count sibling occupancy without migration, then BEGIN IMMEDIATE. Yields (db, limits,
    sibling_running); the caller commits by leaving the block. Lock held through commit."""
    db = connect(root)
    limits = shared_limits(root.parent)
    with (root.parent / ".factory-admission.lock").open("a") as lockf, db:
        fcntl.lockf(lockf, fcntl.LOCK_EX)
        siblings = 0
        for sibling_dir in root.parent.iterdir():
            if not sibling_dir.is_dir() or sibling_dir == root:
                continue
            siblings += sibling_running(sibling_dir)
        db.execute("BEGIN IMMEDIATE")
        yield db, limits, siblings


def abandon_stale(db, now=None):
    now = time.time() if now is None else now
    dirty = []
    for d, data in db.execute(
            """SELECT dir,fields FROM runs WHERE updated < ?
               AND NOT EXISTS (SELECT 1 FROM jobs WHERE run=dir AND state IN ('pending','running'))""",
            (now - ABANDON_AGE,)):
        # Never abandon a run whose main or helper processes still hold their lock.
        if json.loads(data).get("status") == "running" and not helpers_active(d) and not main_active(d):
            update_run(db, d, {"status": "abandoned"})
            dirty.append(d)
    return dirty


def allocate_run_dir(root, workflow, slug):
    ts = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while True:
        name = f"{workflow}-{slug}-{ts}" if n == 1 else f"{workflow}-{slug}-{ts}-{n}"
        directory = root / "runs" / name
        check_directory(root, str(directory))
        try:
            directory.mkdir(parents=True, exist_ok=False)
            return str(directory)
        except FileExistsError:
            n += 1


def start_direct_budget(db, directory):
    """Start the deadline for a directly created run; return a block reason, else None.
    Runs inside the create transaction so the block persists on commit."""
    row = db.execute("SELECT * FROM budgets WHERE dir=?", (directory,)).fetchone()
    if row is None:
        return None
    now = time.time()
    if row["max_usd"] is not None:
        return "dollar cap unsupported: requested dollar cap cannot be guaranteed"
    deadline = row["deadline"]
    if deadline is not None and now >= deadline:
        return "duration limit reached"
    if row["max_seconds"] is not None and deadline is None:
        deadline = now + row["max_seconds"]
        db.execute("UPDATE budgets SET started=?, deadline=? WHERE dir=?", (now, deadline, directory))
        event(db, "budget.started", directory, deadline=deadline)
    return None


def budget_block_reason(db, directory):
    """Read-only: why a run's existing budget refuses work, or None. Used on every resume so a
    release/freed run cannot bypass an expired deadline or unsupported dollar cap."""
    row = db.execute("SELECT * FROM budgets WHERE dir=?", (directory,)).fetchone()
    if row is None:
        return None
    if row["max_usd"] is not None:
        return "dollar cap unsupported: requested dollar cap cannot be guaranteed"
    if row["deadline"] is not None and row["deadline"] <= time.time():
        return "duration limit reached"
    return None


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


def migrate_v3(db):
    # Only the dependent owns an edge. Dropping its prerequisite must leave the wait intact.
    db.execute("""CREATE TABLE job_dependencies(
        item TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        prerequisite TEXT NOT NULL, PRIMARY KEY(item, prerequisite), CHECK(item <> prerequisite))""")
    # A runner that opened v2 before the upgrade can still try to claim on that connection.
    db.execute("""CREATE TRIGGER guard_dependencies BEFORE UPDATE OF state ON jobs
        WHEN NEW.state='running' AND EXISTS (
            SELECT 1 FROM job_dependencies d LEFT JOIN jobs j ON j.id=d.prerequisite
            WHERE d.item=NEW.id AND j.state IS NOT 'done')
        BEGIN SELECT RAISE(ABORT, 'unfinished dependency'); END""")
    db.execute("PRAGMA user_version=3")


def dependency_order(db):
    """Return prerequisites first, separating cycles and their descendants from independent work."""
    edges = {}
    for item, parent in db.execute("SELECT item, prerequisite FROM job_dependencies"):
        edges.setdefault(item, []).append(parent)
    order = TopologicalSorter(edges)
    try:
        order.prepare()
    except CycleError:
        # get_ready still returns the independent part of the graph.
        pass
    ordered = {}
    while order.is_active():
        ready = order.get_ready()
        for item in ready:
            if item in edges:
                ordered[item] = edges.pop(item)
        order.done(*ready)
    return ordered, edges


def dependency_reasons(db, jobs):
    if db.execute("PRAGMA user_version").fetchone()[0] < 3:
        return {}
    ordered, cyclic = dependency_order(db)
    reasons, failures = {}, {}
    for item, parents in ordered.items():
        waits, failed = [], set()
        for parent in parents:
            state = jobs[parent]["state"] if parent in jobs else "dropped"
            if state == "done":
                continue
            detail = f"{parent} ({state})"
            if state in ("pending", "running", "blocked"):
                waits.append(detail)
                failed.update(failures.get(parent, ()))
            else:
                failed.add(detail)
        if failed:
            failures[item] = failed
            reasons[item] = "unsatisfied dependencies: " + ", ".join(sorted(failed) + waits)
        elif waits:
            reasons[item] = "waiting for " + ", ".join(waits)
    for item, parents in cyclic.items():
        upstream = [p for p in parents if p in cyclic]
        # Only a path back to this job makes it a cycle member.
        seen, todo = set(), set(upstream)
        while todo:
            parent = todo.pop()
            if parent == item:
                reasons[item] = "cyclic dependency: " + ", ".join(upstream)
                break
            seen.add(parent)
            todo.update(p for p in cyclic[parent] if p in cyclic and p not in seen)
        else:
            reasons[item] = "blocked by upstream cycle via " + ", ".join(upstream)
    return reasons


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
    elif version not in (2, 3):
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
        reasons = dependency_reasons(db, jobs)
        for item, job in jobs.items():
            job["revision"] = revisions.get(item, "0")
            job["dependency_reason"] = reasons.get(item)
        paused = is_paused(db)
        meta, budgets = {}, {}
        if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
            meta = {row["item"]: dict(row) for row in db.execute("SELECT * FROM job_meta")}
            budgets = {row["dir"]: dict(row) for row in db.execute("SELECT * FROM budgets")}
        import factory_feature
        return {"runs": runs, "jobs": jobs, "repo": repo, "paused": paused, "meta": meta, "budgets": budgets,
                "features": factory_feature.snapshot(db, runs)}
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


class ReadmissionRequired(ValueError):
    """A metadata write must not silently make an abandoned run active again."""


class DeadlineExceeded(ValueError):
    """The supervisor or interactive caller must persist a block before reporting failure."""


def update_run(db, directory, changes, *, create=False, admitted=False, retiring=False):
    now = time.time()
    fields, updated = ({}, now) if create else read_run(db, directory)
    if (not admitted and updated < now - ABANDON_AGE and fields.get("status") == "running"
            and changes.get("status", "running") == "running"
            and not db.execute("SELECT 1 FROM jobs WHERE run=?", (directory,)).fetchone()
            and stale_direct_run(directory, fields, updated, set(), now)):
        raise ReadmissionRequired("stale run requires admission")
    check_pr(fields, changes.pop("expected_pr", None), changes.pop("expected_rev", None))
    if changes.pop("expected_steward", fields.get("steward")) != fields.get("steward"):
        raise ValueError("steward changed while checking PR")
    if "pr" in changes and changes["pr"] != fields.get("pr") and fields.get("pr"):
        # Preserve the run's round budget, but never carry a pending reply to a new PR.
        changes["steward_rev"] = str(int(fields.get("steward_rev") or "0") + 1)
        if not fields.get("steward_first_pr"):
            changes["steward_first_pr"] = fields["pr"]
        for key in ("pr_outcome", "pr_status", "steward", "steward_post", "steward_post_head", "steward_post_base",
                    "steward_terminal", "steward_started", "steward_poll"):
            if fields.get(key):
                changes.setdefault(key, "")
    if "status" in changes:
        old, new = fields.get("status"), changes["status"]
        if fields.get("budget_block") and new != "blocked" and not retiring:
            raise ValueError("cannot resume or finish a budget-blocked run")
        if old in ("running", "blocked") and new == "done" and db.execute(
                "SELECT 1 FROM budgets WHERE dir=? AND deadline<=?", (directory, time.time())).fetchone():
            raise DeadlineExceeded("duration limit reached")
        allowed = {None: ("running",), "running": ("done", "failed", "blocked", "abandoned"),
                   "blocked": ("running", "done", "failed"), "failed": ("running",)}
        if retiring:
            allowed.update(blocked=("abandoned",), failed=("abandoned",))
        if old != new and new not in allowed.get(old, ()):
            raise ValueError(f"invalid run transition {old} -> {new}")
    if not create and not admitted and all(fields.get(k) == v for k, v in changes.items()):
        return
    fields.update(changes)
    if not create and ("pr" in changes or "branch" in changes):
        import factory_feature
        factory_feature.validate_run(db, directory, fields)
    if create:
        db.execute("INSERT INTO runs VALUES(?,?,?)", (directory, json.dumps(fields), time.time()))
    else:
        db.execute("UPDATE runs SET fields=?, updated=? WHERE dir=?", (json.dumps(fields), now, directory))
    event(db, "run.created" if create else "run.updated", directory, changes=changes)


class Blocked(Exception):
    """A budget boundary refused work; the launcher maps it to exit 4."""


def bind_budget(db, directory, item="", meta=None, defaults=None):
    """Bind one persistent budget row: explicit job values merged over factory.json defaults.
    Emits `budget.bound` only when a new row is inserted, so reentry/recovery/answer preserve
    existing counters and deadlines."""
    defaults = defaults or {}
    merged = {key: defaults.get(key) for key in ("max_seconds", "max_retries", "max_reviews", "max_usd")}
    if meta is not None:
        for key in merged:
            if meta.get(key) is not None:
                merged[key] = meta[key]
    cursor = db.execute(
        "INSERT OR IGNORE INTO budgets(dir,max_seconds,max_retries,max_reviews,max_usd) VALUES(?,?,?,?,?)",
        (directory, merged["max_seconds"], merged["max_retries"], merged["max_reviews"], merged["max_usd"]))
    if cursor.rowcount:
        event(db, "budget.bound", directory, item, max_seconds=merged["max_seconds"],
              max_retries=merged["max_retries"], max_reviews=merged["max_reviews"], max_usd=merged["max_usd"])
        return True
    return False


def block(db, directory, reason):
    fields, _ = read_run(db, directory)
    if fields.get("status") == "running":
        update_run(db, directory, {"status": "blocked", "budget_block": reason})
    event(db, "budget.blocked", directory, reason=reason)


def resume_block(db, directory, reason):
    """Persist a budget refusal on resume even when the run is already blocked/failed (the
    transition table forbids those to `blocked`)."""
    fields, _ = read_run(db, directory)
    if fields.get("status") == "running":
        update_run(db, directory, {"status": "blocked", "budget_block": reason})
    else:
        update_run(db, directory, {"budget_block": reason})
    event(db, "budget.blocked", directory, reason=reason)


def budget_main(root, directory, sub, expected=None, revision=None):
    check_directory(root, directory)
    db = connect(root)
    blocked = None
    with db:
        db.execute("BEGIN IMMEDIATE")
        fields, updated = read_run(db, directory)
        check_pr(fields, expected, revision)
        if (sub != "expire" and stale_direct_run(directory, fields, updated, set())
                and not db.execute("SELECT 1 FROM jobs WHERE run=?", (directory,)).fetchone()):
            raise Blocked("stale run requires admission")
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


def _parse_pairs(pairs):
    changes = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not re.fullmatch("[a-z_][a-z0-9_]*", key):
            raise ValueError(f"invalid field {pair}")
        changes[key] = value.replace("\n", " ")
    return changes


def run_admission(limits, siblings, db, provider, meta=None):
    runs, jobs = local_runs_jobs(db)
    per_repo = running_capacity(runs, jobs)
    job_meta = {row["item"]: dict(row) for row in db.execute("SELECT * FROM job_meta")}
    running = running_declarations(runs, jobs, job_meta)
    reason = defer_reason(limits, running, siblings + per_repo, per_repo, is_paused(db), meta, provider)
    if reason:
        raise Blocked(reason)


def reenter(root, directory):
    check_directory(root, directory)
    db = connect(root, readonly=True)
    try:
        if db is None:
            runs, jobs, _ = legacy(root)
            fields, updated = runs.get(directory, (None, 0))
            job_state = next((j["state"] for j in jobs.values() if j["run"] == directory), None)
            budget_row = None
        else:
            row = db.execute("SELECT fields,updated FROM runs WHERE dir=?", (directory,)).fetchone()
            fields = json.loads(row[0]) if row else None
            updated = row[1] if row else 0
            job_state = db.execute("SELECT state FROM jobs WHERE run=? LIMIT 1", (directory,)).fetchone()
            if job_state:
                job_state = job_state[0]
            if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
                budget_row = db.execute("SELECT * FROM budgets WHERE dir=?", (directory,)).fetchone()
            else:
                budget_row = None
    finally:
        if db is not None:
            db.close()
    if not fields or fields.get("status") != "running":
        raise ValueError(f"cannot reenter run {directory}: not an active running run")
    if job_state and job_state != "running":
        raise ValueError(f"run {directory} belongs to a {job_state} queue item; resume it through agent-queue")
    if not job_state and updated < time.time() - ABANDON_AGE \
            and not helpers_active(directory) and not main_active(directory):
        raise ValueError(f"cannot reenter run {directory}: stale, freed by the abandonment rule")
    # Enforce an already-started budget; budget_main persists the block and raises Blocked on expiry.
    if budget_row is not None:
        budget_main(root, directory, "check", None, None)


def handoff(root, directory):
    """A standalone launcher may reuse a run only when the queue supervisor handed it off:
    the job owns the run, its lease is actively launching, and the child-only token matches."""
    check_directory(root, directory)
    name = os.environ.get("FACTORY_HANDOFF_FILE", "")
    if not re.fullmatch(r"\.handoff-[a-z0-9_]+", name):
        raise ValueError("missing supervisor handoff")
    channel = Path(directory) / name
    db = connect(root, readonly=True)
    try:
        if db is None:
            raise ValueError("no queue ownership for this run")
        job = db.execute("SELECT id FROM jobs WHERE run=?", (directory,)).fetchone()
        if not job:
            raise ValueError(f"run {directory} has no queue job; nothing handed it off")
        lease = db.execute("SELECT phase,token FROM leases WHERE item=?", (job[0],)).fetchone()
        if not lease or channel.read_bytes() != lease["token"].encode():
            raise ValueError("handoff token does not match the supervisor lease")
        if lease["phase"] not in ("launching", "pid", "terminal"):
            raise ValueError("the supervisor lease is not in the launching window")
        channel.unlink()
        meta = db.execute("SELECT provider FROM job_meta WHERE item=?", (job[0],)).fetchone()
        return meta[0] if meta else PROVIDER_DEFAULT
    finally:
        db.close()


def resume_run(root, directory, changes):
    """A direct run that was released (blocked/failed) or freed (stale) needs fresh admission
    before any further update, and every resume re-enforces its existing budget. Successful stale
    readmission refreshes the occupancy timestamp even when the status is unchanged."""
    caller = subprocess.check_output([Path(__file__).with_name("agent-state"), "key"], text=True).strip()
    if caller != root.name:
        raise ValueError("cannot resume a run from another repository")
    blocked = None
    with admission(root) as (db, limits, siblings):
        fields, updated = read_run(db, directory)
        job = db.execute("SELECT state FROM jobs WHERE run=? LIMIT 1", (directory,)).fetchone()
        if job is not None and job[0] != "running":
            raise ValueError(f"run {directory} belongs to a {job[0]} queue item; resume it through agent-queue")
        admitted = False
        blocked = fields.get("budget_block") or budget_block_reason(db, directory)
        if job is None:
            status = fields.get("status")
            stale = stale_direct_run(directory, fields, updated, set())
            if not blocked and (status in ("blocked", "failed") or stale):
                meta = {"paths": fields["paths"]} if fields.get("paths") else None
                run_admission(limits, siblings, db, fields.get("provider") or PROVIDER_DEFAULT, meta)
                bind_budget(db, directory, defaults=limits.get("default_budget"))
                blocked = start_direct_budget(db, directory)
                admitted = True
        if blocked:
            if not fields.get("budget_block"):
                resume_block(db, directory, blocked)
        else:
            update_run(db, directory, changes, admitted=admitted)
    project(db, root, directory)
    if blocked:
        raise Blocked(blocked)


def main(root, cmd, *args):
    if args and cmd in ("create", "set", "events", "get", "owner", "budget", "reenter", "handoff"):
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
    if cmd == "reenter":
        reenter(root, args[0])
        return
    if cmd == "handoff":
        print(handoff(root, args[0]))
        return
    if cmd in ("find", "owner", "used"):
        runs, jobs, _ = snapshot(root)
        owned = owned_run_dirs(jobs)
        if cmd == "find":
            prefix, days = args
            cutoff = time.time() - float(days) * 86400
            matches = [(t, d) for d, (s, t) in runs.items()
                       if d not in owned and t > cutoff and s.get("status") == "running"
                       and not stale_direct_run(d, s, t, owned)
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
    if cmd == "start":
        workflow, task, slug, provider = args[:4]
        rest = list(args[4:])
        if "--" in rest:
            sep = rest.index("--")
            decls, pairs = rest[:sep], rest[sep + 1:]
        else:
            decls, pairs = rest, []
        meta = parse_meta(decls)
        changes = _parse_pairs(pairs)
        if "--provider" in decls:
            provider = meta["provider"]
        if provider == "pi":
            provider = pi_provider()
        changes.update(workflow=workflow, task=task[:200], status="running", step="0", provider=provider)
        if meta["paths"]:
            changes["paths"] = json.dumps(meta["paths"])
        admission_meta = {"paths": json.dumps(meta["paths"])} if meta["paths"] else None
        budget_meta = {k: meta[k] for k in ("max_seconds", "max_retries", "max_reviews", "max_usd")}
        binding = None
        if changes.get("terminal"):
            import factory_feature
            binding = factory_feature.candidate(root, changes, task)
        blocked = None
        with admission(root) as (db, limits, siblings):
            dirty = abandon_stale(db)
            run_admission(limits, siblings, db, provider, admission_meta)
            feature = factory_feature.automatic(db, binding, changes) if binding else None
            directory = allocate_run_dir(root, workflow, slug)
            update_run(db, directory, changes, create=True)
            if feature:
                db.execute("INSERT INTO feature_runs VALUES(?,?)", (directory, feature))
            bind_budget(db, directory, defaults=limits.get("default_budget"), meta=budget_meta)
            blocked = start_direct_budget(db, directory)
            if blocked:
                block(db, directory, blocked)
            dirty.append(directory)
        for d in dirty:
            if Path(d).is_dir():
                project(db, root, d)
        if blocked:
            raise Blocked(blocked)
        print(directory)
        return
    directory, *pairs = args
    changes = _parse_pairs(pairs)
    if cmd == "set":
        if {"provider", "paths", "budget_block", "feature_refs", "feature_prs"} & changes.keys():
            raise ValueError("cannot set scheduler-owned fields")
        with pr_lock(directory) if ("pr" in changes or "steward_rev" in changes) else nullcontext():
            if changes.get("status") != "running":
                db = connect(root)
                blocked = None
                try:
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        try:
                            update_run(db, directory, changes)
                        except DeadlineExceeded as err:
                            blocked = str(err)
                            resume_block(db, directory, blocked)
                except ReadmissionRequired:
                    pass  # Retry under the shared lock, outside the local write transaction.
                else:
                    project(db, root, directory)
                    if blocked:
                        raise Blocked(blocked)
                    return
            return resume_run(root, directory, changes)
    db = connect(root)
    dirty = [directory]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "create":
            dirty.extend(abandon_stale(db))
        update_run(db, directory, changes, create=cmd == "create")
        if cmd == "create" and "FACTORY_CLAIM" in os.environ:
            item, _, token = os.environ["FACTORY_CLAIM"].partition(":")
            if not token:
                token = sys.stdin.readline().strip()
            bound = db.execute("""UPDATE jobs SET run=? WHERE id=? AND state='running' AND run=''
                AND EXISTS (SELECT 1 FROM leases WHERE item=? AND token=? AND phase='claimed')""",
                (directory, item, item, token))
            if bound.rowcount != 1:
                raise ValueError(f"lost claim for {item}")
            event(db, "queue.bound", directory, item)
            meta = db.execute("SELECT * FROM job_meta WHERE item=?", (item,)).fetchone()
            bind_budget(db, directory, item, meta=dict(meta) if meta else None,
                        defaults=shared_limits(root.parent).get("default_budget"))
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
