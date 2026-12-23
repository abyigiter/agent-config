"""Transactional queue operations called by the agent-queue launcher."""
import fcntl
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import time

from factory_state import (STATES, atomic_file, check_directory, connect, event, project, read_run,
                           snapshot, update_run)

TTL = 60


def move(db, item, state, rc=None, reason=""):
    run = db.execute("SELECT run FROM jobs WHERE id=?", (item,)).fetchone()[0]
    db.execute("UPDATE jobs SET state=?,rc=? WHERE id=?", (state, rc, item))
    db.execute("DELETE FROM leases WHERE item=?", (item,))
    event(db, "queue." + state, run, item, rc=rc, reason=reason)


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
    if cmd == "claim":
        if not row or row["state"] != "pending":
            return
        if row["run"]:
            check_directory(root, row["run"])
            if read_run(db, row["run"])[0].get("status") != "running":
                move(db, item, "failed", 1, "inactive run")
                return
        token = secrets.token_hex(16)
        db.execute("UPDATE jobs SET state='running' WHERE id=?", (item,))
        db.execute("INSERT INTO leases VALUES(?,?,?,'claimed','')", (item, token, time.time()))
        event(db, "queue.claimed", row["run"], item)
        return "\n".join((token, row["task"], row["args"], row["run"]))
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
        move(db, item, state, rc)
        if directory and read_run(db, directory)[0].get("status") == "running":
            update_run(db, directory, {"status": state})
            return directory
        return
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
    db = connect(root)
    if cmd == "recover":
        db.execute("UPDATE checkout SET path=?", (args[0],))
        return recover(db, root)
    if cmd == "pending":
        for item, in db.execute("SELECT id FROM jobs WHERE state='pending' ORDER BY id"):
            print(item)
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "add":
            item, task, flags, src, checkout = args
            if src and db.execute("SELECT 1 FROM jobs WHERE src=?", (src,)).fetchone():
                return
            db.execute("UPDATE checkout SET path=?", (checkout,))
            db.execute("INSERT INTO jobs VALUES(?,'pending',?,?,?,'',NULL)", (item, task, flags, src))
            event(db, "queue.added", item=item)
            result = item
        else:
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
