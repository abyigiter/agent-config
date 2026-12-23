"""Transactional queue operations called by the agent-queue launcher."""
import fcntl
import json
import math
import os
from pathlib import Path
import posixpath
import secrets
import sqlite3
import subprocess
import sys
import time

from factory_state import (STATES, atomic_file, check_directory, connect, event, is_paused,
                           pending_revision, project, read_run, snapshot, update_run)

TTL = 60


def move(db, item, state, rc=None, reason=""):
    run = db.execute("SELECT run FROM jobs WHERE id=?", (item,)).fetchone()[0]
    db.execute("UPDATE jobs SET state=?,rc=? WHERE id=?", (state, rc, item))
    db.execute("DELETE FROM leases WHERE item=?", (item,))
    event(db, "queue." + state, run, item, rc=rc, reason=reason)


PROVIDER_DEFAULT = "claude"


def shared_limits(base):
    limits = {"global": 4, "per_repo": 2}
    try:
        data = json.loads((base / "factory.json").read_text())
    except FileNotFoundError:
        return limits
    if not isinstance(data, dict):
        raise ValueError("expected an object in factory.json")
    for key in limits:
        value = data.get(key, limits[key])
        if type(value) is not int or value < 1:
            raise ValueError(f"expected a positive {key} limit in factory.json")
        limits[key] = value
    return limits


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


def parse_meta(args):
    meta = dict(paths=[], provider=PROVIDER_DEFAULT, max_seconds=None, max_retries=None,
                max_reviews=None, max_usd=None)
    workflow = []
    args = iter(args)
    for arg in args:
        if arg == "--":
            workflow.extend(args)
            break
        if arg not in ("--files", "--provider", "--max-seconds", "--max-retries", "--max-reviews", "--max-usd"):
            workflow.append(arg)
            continue
        value = next(args, None)
        if not value or value.startswith("--"):
            raise ValueError(f"{arg} needs a value")
        if arg == "--files":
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


def defer_reason(limits, running, global_running, paused, meta, provider):
    """Read-only: why a pending item cannot be admitted, or None when eligible."""
    if paused:
        return "queue paused"
    if global_running >= limits["global"]:
        return "global limit reached"
    if len(running) >= limits["per_repo"]:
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


def claim_item(db, root, item):
    row = db.execute("SELECT * FROM jobs WHERE id=?", (item,)).fetchone()
    if not row or row["state"] != "pending":
        return None
    if row["run"]:
        check_directory(root, row["run"])
        if read_run(db, row["run"])[0].get("status") != "running":
            move(db, item, "failed", 1, "inactive run")
            return None
    token = secrets.token_hex(16)
    db.execute("UPDATE jobs SET state='running' WHERE id=?", (item,))
    db.execute("INSERT INTO leases VALUES(?,?,?,'claimed','')", (item, token, time.time()))
    event(db, "queue.claimed", row["run"], item)
    return "\n".join((token, row["task"], row["args"], row["run"]))


def admit(root, item):
    db = connect(root)
    limits = shared_limits(root.parent)
    # All dispatchers take the same lock through COMMIT. Sibling databases may still be v1.
    with (root.parent / ".factory-admission.lock").open("a") as lock, db:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        total = 0
        for sibling_dir in root.parent.iterdir():
            if not sibling_dir.is_dir() or sibling_dir == root:
                continue
            sibling = connect(sibling_dir, readonly=True)
            if sibling is not None:
                try:
                    total += sibling.execute("SELECT count(*) FROM jobs WHERE state='running'").fetchone()[0]
                finally:
                    sibling.close()
            else:
                # Unmigrated legacy sibling: count its running jobs from the file queue.
                try:
                    _, jobs, _ = snapshot(sibling_dir)
                except (ValueError, OSError) as err:
                    raise ValueError(f"unreadable sibling repository {sibling_dir}: {err}")
                total += sum(1 for job in jobs.values() if job.get("state") == "running")
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM jobs WHERE id=? AND state='pending'", (item,)).fetchone():
            return ""
        running = [dict(row) for row in db.execute("""SELECT id,paths FROM jobs LEFT JOIN job_meta ON item=id
                                                      WHERE state='running'""").fetchall()]
        meta = db.execute("SELECT * FROM job_meta WHERE item=?", (item,)).fetchone()
        meta = dict(meta) if meta else None
        reason = defer_reason(limits, running, total + len(running), is_paused(db), meta,
                              meta["provider"] if meta else PROVIDER_DEFAULT)
        if reason:
            return "DEFER " + reason
        return claim_item(db, root, item) or ""


def live(phase, child, directory):
    if phase == "pid" and child.isdigit() and int(child) > 0:
        try:
            os.kill(int(child), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    if phase == "terminal" and child and not (Path(directory) / ".exited").exists():
        try:
            result = subprocess.check_output(["hc", "get", child], timeout=5, stderr=subprocess.DEVNULL)
            return json.loads(result).get("state") == "live"
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
    return False


def helpers_active(directory):
    if not directory or not (Path(directory) / ".helpers.lock").exists():
        return False
    with (Path(directory) / ".helpers.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def recover(db, root):
    stale = db.execute("""SELECT * FROM leases JOIN jobs ON jobs.id=leases.item
                         WHERE heartbeat <= ?""", (time.time() - TTL,)).fetchall()
    for row in stale:
        item, directory = row["item"], row["run"]
        with (root / "queue" / "leases" / (item + ".lock")).open("a") as lock:
            try:
                fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            alive = live(row["phase"], row["child"], directory)
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM leases WHERE item=? AND token=? AND heartbeat=?",
                                  (item, row["token"], row["heartbeat"])).fetchone():
                    continue
                run = db.execute("SELECT fields FROM runs WHERE dir=?", (directory,)).fetchone()
                status = json.loads(run[0]).get("status") if run else None
                if helpers_active(directory):
                    continue
                if status in ("done", "blocked", "failed"):
                    move(db, item, status, {"done": 0, "blocked": 4, "failed": 1}[status], "recovered")
                elif row["phase"] == "claimed" and (status == "running" or (not directory and row["token"] != "legacy")):
                    move(db, item, "pending", reason="expired before launch")
                elif not alive:
                    # Legacy run creation and binding were separate. Never infer ownership from the task text.
                    reason = "unbound legacy claim" if row["phase"] == "claimed" else "orphaned, execution uncertain"
                    print(f"{item} {reason}, inspect before retrying: {directory or 'no recorded run'}", file=sys.stderr)
                    if status == "running":
                        update_run(db, directory, {"status": "failed"})
                    move(db, item, "failed", 1, reason)
    for directory, in db.execute("SELECT dir FROM runs").fetchall():
        if Path(directory).is_dir():
            project(db, root, directory)


def transition(db, root, cmd, item, *args):
    row = db.execute("SELECT * FROM jobs WHERE id=?", (item,)).fetchone()

    if not row:
        raise ValueError(f"no item {item}")
    directory = row["run"]
    if cmd == "drop":
        if row["state"] not in ("pending", "blocked", "failed"):
            raise ValueError(f"item {item} is {row['state']}")
        db.execute("DELETE FROM jobs WHERE id=?", (item,))
        event(db, "queue.dropped", directory, item)
        return
    if cmd == "answer":
        if row["state"] != "blocked":
            raise ValueError(f"no blocked item {item}")
        check_directory(root, directory)
        update_run(db, directory, {"status": "running"})
        if "resume" not in row["args"].split():
            db.execute("UPDATE jobs SET args=trim(args || ' resume') WHERE id=?", (item,))
        atomic_file(Path(directory) / "answer.md", args[0] + "\n")
        move(db, item, "pending", reason="answered")
        return directory

    token, *args = args
    lease = db.execute("SELECT phase FROM leases WHERE item=? AND token=?", (item, token)).fetchone()
    if not lease or row["state"] != "running":
        raise ValueError(f"lost lease for {item}")
    if cmd == "finish":
        rc = int(args[0])
        state = {0: "done", 4: "blocked"}.get(rc, "failed")
        if directory and read_run(db, directory)[0].get("status") == "running":
            update_run(db, directory, {"status": state})
        if helpers_active(directory):
            return False
        move(db, item, state, rc)
        return directory
    if cmd == "heartbeat":
        db.execute("UPDATE leases SET heartbeat=? WHERE item=?", (time.time(), item))
        return
    if cmd == "launching" and lease[0] == "claimed":
        check_directory(root, directory)
        if directory != str(Path(args[0])) or read_run(db, directory)[0].get("status") != "running":
            raise ValueError(f"inactive run {directory}")
        child = ""
    elif cmd in ("pid", "terminal") and lease[0] == "launching":
        child = args[0]
    else:
        raise ValueError(f"invalid lease transition {lease[0]} -> {cmd}")
    db.execute("UPDATE leases SET phase=?,child=?,heartbeat=? WHERE item=?", (cmd, child, time.time(), item))
    event(db, "queue." + cmd, directory, item, child=child)


def main(root, cmd, *args):
    if cmd == "list":
        runs, jobs, _ = snapshot(root)
        for state in STATES:
            for item in sorted(jobs, reverse=True):
                job = jobs[item]
                if job["state"] != state:
                    continue
                print(f"{item}  {state}  {job['task'][:90]}")
                if state != "blocked" or job["run"] not in runs:
                    continue
                check_directory(root, job["run"])
                report = Path(job["run"]) / "report.md"
                if not report.is_symlink() and report.is_file():
                    for line in report.read_text(errors="replace").splitlines()[:6]:
                        print("    " + line)
        return
    if cmd in ("claim", "admit"):
        result = admit(root, *args)
        if result:
            print(result)
        return
    if cmd in ("pause", "resume", "drop-pending") and args:
        expected = args[1] if cmd == "drop-pending" else args[0]
        if root.name != expected:
            raise ValueError(f"expected repository {expected}, not {root.name}")
    db = connect(root)
    if cmd == "recover":
        db.execute("UPDATE checkout SET path=?", (args[0],))
        return recover(db, root)
    if cmd == "pending":
        for item, in db.execute("SELECT id FROM jobs WHERE state='pending' ORDER BY id"):
            print(item)
        return
    if cmd in ("pause", "resume"):
        with db:
            db.execute("BEGIN IMMEDIATE")
            if len(args) == 2:
                db.execute("UPDATE checkout SET path=? WHERE COALESCE(path, '')=''", (args[1],))
            paused = is_paused(db)
            if cmd == "pause" and not paused:
                event(db, "queue.paused")
            elif cmd == "resume" and paused:
                event(db, "queue.resumed")
        return
    if cmd == "drop-pending":
        item, _, task, revision = args
        directory = ""
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT task,state,run FROM jobs WHERE id=?", (item,)).fetchone()
            if not row:
                raise ValueError(f"no item {item}")
            if row["state"] != "pending":
                raise ValueError(f"item {item} is {row['state']}, not pending")
            if row["task"] != task or pending_revision(db, item) != revision:
                raise ValueError(f"item {item} changed, refresh the board")
            directory = row["run"]
            if directory and read_run(db, directory)[0].get("status") == "running":
                # An answered job owns a run that answer set back to running; retire it.
                update_run(db, directory, {"status": "abandoned"})
            db.execute("DELETE FROM jobs WHERE id=? AND state='pending'", (item,))
            event(db, "queue.dropped", directory, item)
        if directory and Path(directory).is_dir():
            project(db, root, directory)
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "add":
            item, task, src, checkout, *flags = args
            meta = parse_meta(flags)
            if src and db.execute("SELECT 1 FROM jobs WHERE src=?", (src,)).fetchone():
                return
            db.execute("UPDATE checkout SET path=?", (checkout,))
            db.execute("INSERT INTO jobs(id,state,task,args,src,run,rc) VALUES(?,'pending',?,?,?,'',NULL)",
                       (item, task, meta["workflow"], src))
            db.execute("INSERT INTO job_meta VALUES(?,?,?,?,?,?,?)",
                       (item, json.dumps(meta["paths"]), meta["provider"], meta["max_seconds"],
                        meta["max_retries"], meta["max_reviews"], meta["max_usd"]))
            event(db, "queue.added", item=item)
            result = item
        else:
            result = transition(db, root, cmd, *args)
    # Commit terminal status before waiting so detached helpers can observe it and exit.
    while cmd == "finish" and result is False:
        time.sleep(.2)
        with db:
            db.execute("BEGIN IMMEDIATE")
            result = transition(db, root, cmd, *args)
    if cmd in ("answer", "finish") and result:
        project(db, root, result)
        if cmd == "answer":
            print(f"{args[0]} queued again; run: agent-queue run")
    elif result:
        print(result)


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), *sys.argv[2:])
    except (ValueError, OSError, sqlite3.Error) as err:
        sys.exit(f"agent-queue: {err}")
