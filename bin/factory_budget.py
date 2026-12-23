"""Supervise only the task's process group, leaving its Herdr shell alive."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from factory_state import Blocked, budget_main, check_directory, connect, pr_lock, read_run


def stop_group(proc):
    # The leader can exit on TERM while a descendant ignores it.
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        # Keep the leader unreaped so its PID cannot be reused during the grace period.
        time.sleep(1)
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        # macOS can report EPERM for a group whose leader has already exited.
        if proc.poll() is None:
            raise
    proc.wait()


def supervise(cmd, deadline, active=None):
    interrupted = None

    def cancel(signum, _frame):
        nonlocal interrupted
        interrupted = signum

    # Defer cancellation until Popen has returned and cleanup owns the child.
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, cancel)
    if active and not active():
        raise Blocked("task already finished")
    proc = subprocess.Popen(cmd, start_new_session=True)
    try:
        # Observe exit without releasing the process group ID while descendants can still run.
        while not os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
            if interrupted:
                sys.exit(128 + interrupted)
            remaining = deadline - time.time()
            if remaining <= 0 or (active and not active()):
                return None
            time.sleep(min(.25, remaining))
    finally:
        stop_group(proc)
    return proc.returncode


def main(root, directory, mode, *cmd):
    expected = revision = None
    if mode == "--steward":
        expected, revision, mode, *cmd = cmd
        if mode == "--hc":
            # Discovery and waits happen outside the lock. Only serialize the actual handoff.
            check_directory(root, directory)
            with pr_lock(directory):
                budget_main(root, directory, "check", expected, revision)
                return subprocess.call(["hc", *cmd])
    if mode not in ("--", "--task", "--helper") or not cmd:
        raise ValueError("invalid launch mode or missing command")
    lock = Path(directory) / ".helpers.lock"
    helper = mode == "--helper"
    deadline = budget_main(root, directory, "check" if helper else "start", expected, revision)
    if deadline is None:
        if helper:
            raise Blocked("missing task deadline")
        os.execvp(cmd[0], cmd)
    if mode == "--task" or (helper and os.getenv("HC_AGENT_ROLE") != "steward"):
        # Herdr can publish terminal status before either main or role processes exit.
        with lock.open("a") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            db = connect(root, readonly=True)
            rc = supervise(cmd, deadline, lambda: read_run(db, directory)[0].get("status") == "running")
        if helper or time.time() < deadline:
            return 4 if rc is None else rc
    else:
        rc = supervise(cmd, deadline)
    if time.time() >= deadline:
        # Each detached role holds a shared lock until its process group stops.
        with lock.open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            budget_main(root, directory, "expire", expected, revision)
        return 4
    return rc


if __name__ == "__main__":
    if len(sys.argv) < 5:
        sys.exit("usage: factory_budget.py <root> <run-dir> --|--task|--helper <command...>")
    try:
        sys.exit(main(Path(sys.argv[1]), sys.argv[2], *sys.argv[3:]))
    except (Blocked, ValueError) as err:
        print(f"agent-budget: {err}", file=sys.stderr)
        sys.exit(4)
