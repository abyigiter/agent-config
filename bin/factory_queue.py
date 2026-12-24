"""Transactional queue operations called by the agent-queue launcher."""
import fcntl
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import time

from factory_state import (PROVIDER_DEFAULT, STATES, abandon_stale, admission, atomic_file, bind_budget,
                           board_snapshot, check_directory, connect, defer_reason, dependency_order, dependency_reasons,
                           event, helpers_active, is_paused, live, local_runs_jobs, main_active, migrate_v3,
                           parse_meta, pending_revision, pi_provider, project, quota_exhausted, read_run,
                           running_capacity, running_declarations, update_run)

TTL = 60


def common_dir(checkout):
    result = subprocess.run(["git", "-C", checkout, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"cannot verify queue checkout {checkout}")
    return str(Path(result.stdout.rstrip("\n")).resolve())


def check_checkout(db, checkout):
    # The board path may move between worktrees. Pin the shared Git directory once under BEGIN IMMEDIATE.
    current = common_dir(checkout)
    owner = db.execute("SELECT data FROM events WHERE kind='queue.owner' ORDER BY id LIMIT 1").fetchone()
    if owner:
        expected = json.loads(owner[0])["common_dir"]
    else:
        previous = db.execute("SELECT path FROM checkout").fetchone()[0]
        expected = common_dir(previous) if previous else current
    if current != expected:
        raise ValueError(f"queue belongs to a different repository: {expected}")
    return current if not owner else None


def bind_checkout(db):
    unclaimed = check_checkout(db, ".")
    if unclaimed:
        event(db, "queue.owner", common_dir=unclaimed)


def validate_dependencies(db, item, after):
    for parent in after:
        if parent == item:
            raise ValueError(f"cyclic dependency on {item}")
        if not db.execute("SELECT 1 FROM jobs WHERE id=?", (parent,)).fetchone():
            raise ValueError(f"unknown dependency {parent}")
    # Edges only point to existing jobs. Never reconnect an edge to a reused ID.
    if db.execute("PRAGMA user_version").fetchone()[0] == 3:
        if db.execute("SELECT 1 FROM job_dependencies WHERE prerequisite=?", (item,)).fetchone():
            raise ValueError(f"cannot reuse dependency ID {item}")
        if after:
            _, cyclic = dependency_order(db)
            for parent in after:
                if parent in cyclic:
                    raise ValueError(f"cyclic dependency on {parent}")
    elif after:
        migrate_v3(db)


def move(db, item, state, rc=None, reason=""):
    run = db.execute("SELECT run FROM jobs WHERE id=?", (item,)).fetchone()[0]
    db.execute("UPDATE jobs SET state=?,rc=? WHERE id=?", (state, rc, item))
    db.execute("DELETE FROM leases WHERE item=?", (item,))
    event(db, "queue." + state, run, item, rc=rc, reason=reason)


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
    return token, row["task"], row["args"], row["run"]


def admit(root, item, *, launch=False):
    with admission(root) as (db, limits, siblings):
        bind_checkout(db)
        if not db.execute("SELECT 1 FROM jobs WHERE id=? AND state='pending'", (item,)).fetchone():
            return ""
        runs, jobs = local_runs_jobs(db)
        reason = dependency_reasons(db, jobs).get(item)
        if reason:
            return "DEFER " + reason
        per_repo = running_capacity(runs, jobs)
        job_meta = {row["item"]: dict(row) for row in db.execute("SELECT * FROM job_meta")}
        running = running_declarations(runs, jobs, job_meta)
        meta = job_meta.get(item)
        provider = meta["provider"] if meta else PROVIDER_DEFAULT
        if launch and provider not in ("codex", "claude", "pi"):
            return f"DEFER unsupported provider {provider!r}"
        reason = defer_reason(limits, running, siblings + per_repo, per_repo, is_paused(db), meta, provider)
        if not reason and provider == "pi" and quota_exhausted(pi_provider()):
            reason = "provider quota exhausted"
        if reason:
            return "DEFER " + reason
        claim = claim_item(db, root, item)
        if claim and jobs[item]["run"]:
            bind_budget(db, jobs[item]["run"], item, meta, limits.get("default_budget"))
        return claim or ""


def recover(db, root, *, checkout=None, repair=True):
    # Persist the 24-hour abandonment rule before reconciling leases and projecting runs.
    with db:
        db.execute("BEGIN IMMEDIATE")
        bind_checkout(db)
        if checkout:
            db.execute("UPDATE checkout SET path=?", (checkout,))
        dirty = abandon_stale(db)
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
                if alive or helpers_active(directory) or main_active(directory):
                    continue
                if status in ("done", "blocked", "failed"):
                    move(db, item, status, {"done": 0, "blocked": 4, "failed": 1}[status], "recovered")
                elif row["phase"] == "claimed" and (status == "running" or (not directory and row["token"] != "legacy")):
                    move(db, item, "pending", reason="expired before launch")
                else:
                    # Legacy run creation and binding were separate. Never infer ownership from the task text.
                    reason = "unbound legacy claim" if row["phase"] == "claimed" else "orphaned, execution uncertain"
                    print(f"{item} {reason}, inspect before retrying: {directory or 'no recorded run'}", file=sys.stderr)
                    if status == "running":
                        update_run(db, directory, {"status": "failed"})
                        dirty.append(directory)
                    move(db, item, "failed", 1, reason)
    if repair:
        dirty = [row[0] for row in db.execute("SELECT dir FROM runs")]
    for directory in dirty:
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
        if directory and read_run(db, directory)[0].get("status") in ("running", "blocked", "failed"):
            # Dropping job_meta must not turn the linked run into a resumable direct run.
            update_run(db, directory, {"status": "abandoned"}, retiring=True)
        db.execute("DELETE FROM jobs WHERE id=?", (item,))
        event(db, "queue.dropped", directory, item)
        return directory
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
        if helpers_active(directory) or main_active(directory):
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
        meta = db.execute("SELECT provider FROM job_meta WHERE item=?", (item,)).fetchone()
        update_run(db, directory, {"provider": meta[0] if meta else PROVIDER_DEFAULT, "terminal": ""})
        child = ""
    elif cmd in ("pid", "terminal") and lease[0] == "launching":
        child = args[0]
        if cmd == "terminal":
            update_run(db, directory, {"terminal": child})
    else:
        raise ValueError(f"invalid lease transition {lease[0]} -> {cmd}")
    db.execute("UPDATE leases SET phase=?,child=?,heartbeat=? WHERE item=?", (cmd, child, time.time(), item))
    event(db, "queue." + cmd, directory, item, child=child)
    if cmd in ("launching", "terminal"):
        return directory


def main(root, cmd, *args):
    if cmd == "list":
        snap = board_snapshot(root)
        runs, jobs = snap["runs"], snap["jobs"]
        for state in STATES:
            for item in sorted(jobs, reverse=True):
                job = jobs[item]
                if job["state"] != state:
                    continue
                print(f"{item}  {state}  {job['task'][:90]}")
                if state == "pending" and job.get("dependency_reason"):
                    print("    " + job["dependency_reason"])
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
            print(result if isinstance(result, str) else "\n".join(result))
        return
    if cmd in ("pause", "resume", "drop-pending") and args:
        expected = args[1] if cmd == "drop-pending" else args[0]
        if root.name != expected:
            raise ValueError(f"expected repository {expected}, not {root.name}")
    db = connect(root)
    if cmd == "recover":
        return recover(db, root, checkout=args[0])
    if cmd == "pending":
        for item, in db.execute("SELECT id FROM jobs WHERE state='pending' ORDER BY id"):
            print(item)
        return
    if cmd in ("pause", "resume"):
        with db:
            db.execute("BEGIN IMMEDIATE")
            bind_checkout(db)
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
            bind_checkout(db)
            row = db.execute("SELECT task,state,run FROM jobs WHERE id=?", (item,)).fetchone()
            if not row:
                raise ValueError(f"no item {item}")
            if row["state"] != "pending":
                raise ValueError(f"item {item} is {row['state']}, not pending")
            if row["task"] != task or pending_revision(db, item) != revision:
                raise ValueError(f"item {item} changed, refresh the board")
            directory = transition(db, root, "drop", item)
        if directory and Path(directory).is_dir():
            project(db, root, directory)
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd in ("add", "answer", "drop"):
            bind_checkout(db)
        if cmd == "add":
            item, task, src, checkout, *flags = args
            meta = parse_meta(flags, queue=True)
            if src and db.execute("SELECT 1 FROM jobs WHERE src=?", (src,)).fetchone():
                return
            after = meta["after"]
            validate_dependencies(db, item, after)
            db.execute("UPDATE checkout SET path=?", (checkout,))
            db.execute("INSERT INTO jobs(id,state,task,args,src,run,rc) VALUES(?,'pending',?,?,?,'',NULL)",
                       (item, task, meta["workflow"], src))
            db.execute("INSERT INTO job_meta VALUES(?,?,?,?,?,?,?)",
                       (item, json.dumps(meta["paths"]), meta["provider"], meta["max_seconds"],
                        meta["max_retries"], meta["max_reviews"], meta["max_usd"]))
            if after:
                db.executemany("INSERT INTO job_dependencies VALUES(?,?)", [(item, p) for p in after])
            event(db, "queue.added", item=item, after=after)
            result = item
        else:
            result = transition(db, root, cmd, *args)
    # Commit terminal status before waiting so detached helpers can observe it and exit.
    while cmd == "finish" and result is False:
        time.sleep(.2)
        with db:
            db.execute("BEGIN IMMEDIATE")
            result = transition(db, root, cmd, *args)
    if cmd in ("answer", "finish", "drop", "launching", "terminal") and result:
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
