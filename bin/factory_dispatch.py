"""One checkout's queue supervisors and opt-in polling loop."""
import argparse
from collections import deque
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

import factory_queue as queue
from factory_state import connect, is_paused, live, main_active, read_run, snapshot

HERE = Path(__file__).resolve().parent
SELF = [sys.executable, "-B", __file__]
DEFER = 3
STARTUP_GRACE = 10


def execute(root, item, token, directory, task, args, handoff, parent):
    def record(cmd, *values):
        queue.main(root, cmd, item, token, *values)

    record("launching", directory)
    env = dict(AGENT_STATE_DIR=str(root.parent), AGENT_STATE_RUN=directory,
               FACTORY_HANDOFF_FILE=handoff.name)
    cmd = [str(HERE / "agent-run"), "do", task, "--"]
    if args:
        cmd.append(args)
    log = Path(directory) / "queue.log"
    if parent:
        # hc sends argv to the helper, whose environment comes from Herdr, not this process.
        unset = []
        for key in ("PI_HERDR_ACCOUNT", "PI_CODING_AGENT_DIR"):
            if os.getenv(key):
                env[key] = os.environ[key]
            else:
                unset.extend(["-u", key])
        output = subprocess.check_output([
            "hc", "run", "--json", "--bg", "--rm", "--parent", parent, "--no-notify",
            "--cwd", os.getcwd(), "--label", "hc-agent.role=factory", "--", "env", *unset,
            *(f"{key}={value}" for key, value in env.items()), *cmd], timeout=30)
        result = json.loads(output)
        terminal = result.get("address") if isinstance(result, dict) else None
        if not isinstance(terminal, str) or not terminal or terminal == parent:
            raise ValueError("no worker terminal returned")
        record("terminal", terminal)
        print(f"{item}  helper {terminal}  {task}", flush=True)
        # A turn ending or a report appearing does not mean the helper exited.
        heartbeat = time.monotonic()
        # Herdr can return an address before get can see it or agent-run takes its lock.
        startup = heartbeat + STARTUP_GRACE
        while (live("terminal", terminal, None) or main_active(directory)
               or (handoff.exists() and time.monotonic() < startup)):
            if time.monotonic() - heartbeat >= 10:
                record("heartbeat")
                heartbeat = time.monotonic()
            time.sleep(1)
    else:
        with log.open("w") as out:
            proc = subprocess.Popen(cmd, env={**os.environ, **env}, stdout=out, stderr=subprocess.STDOUT)
        record("pid", str(proc.pid))
        print(f"{item}  log {log}  {task}", flush=True)
        while True:
            try:
                proc.wait(timeout=10)
                break
            except subprocess.TimeoutExpired:
                record("heartbeat")
    status = read_run(connect(root, readonly=True), directory)[0].get("status")
    return {"done": 0, "blocked": 4}.get(status, 1)


def work(root, item):
    # Separate processes keep POSIX record locks independent of the recovery scan.
    with (root / "queue" / "leases" / (item + ".lock")).open("a") as lock:
        try:
            fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return DEFER
        parent = os.getenv("HC_AGENT_MAIN") or os.getenv("HC_TERMINAL_ID")
        if parent and not live("terminal", parent, None):
            print(f"{item} deferred (Herdr parent {parent} unavailable, restart dispatcher)", file=sys.stderr)
            return DEFER
        claim = queue.admit(root, item, launch=True)
        if isinstance(claim, str):
            if claim:
                print(f"{item} deferred ({claim[6:]})", file=sys.stderr)
            return DEFER
        token, task, args, directory = claim
        try:
            if not directory:
                env = dict(os.environ, FACTORY_CLAIM=item)
                env.pop("AGENT_STATE_RUN", None)
                directory = subprocess.check_output([HERE / "agent-state", "run", "do", task],
                                                    input=token, env=env, text=True).strip()
            # hc retains argv. Only the random basename of this mode-0600 file crosses Herdr.
            fd, name = tempfile.mkstemp(dir=directory, prefix=".handoff-")
            handoff = Path(name)
            try:
                with os.fdopen(fd, "w") as channel:
                    channel.write(token)
                rc = execute(root, item, token, directory, task, args, handoff, parent)
            finally:
                handoff.unlink(missing_ok=True)
        except (ValueError, OSError, subprocess.SubprocessError) as err:
            reason = type(err).__name__ if isinstance(err, subprocess.SubprocessError) else err
            print(f"{item} launch failed: {reason}", file=sys.stderr)
            rc = 1
        queue.main(root, "finish", item, token, str(rc))
        state = {0: "done", 4: "blocked"}.get(rc, "failed")
        print(f"{item}  {state}  {task}  (report: {directory}/report.md)")
        return 0


def polling(q):
    # Only the persistent poller holds this lock. A mode left on disk can outlive its owner.
    with (q / "dispatch.poll.lock").open("a") as probe:
        try:
            fcntl.flock(probe, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def poll(root, mode, limit, stop, ready=None, selector=None):
    stopping = False

    def shutdown(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, shutdown)
    db = connect(root)
    queue.recover(db, root, checkout=os.getcwd())
    if mode == "start":
        poll_lock = (root / "queue/dispatch.poll.lock").open("a")
        fcntl.flock(poll_lock, fcntl.LOCK_EX)
    if ready:
        ready.write("ready\n")
        ready.close()
    recover_at = time.monotonic() + queue.TTL
    active = {}
    delay = 1
    scan = 0
    failed = False
    pending = deque()
    while True:
        for item, proc in list(active.items()):
            rc = proc.poll()
            if rc is None:
                continue
            del active[item]
            if rc == 0 and mode != "once":
                delay, scan = 1, 0
            elif rc not in (0, DEFER):
                failed = True
        if stopping or (stop and stop.exists()) or (failed and mode != "start"):
            break
        now = time.monotonic()
        if now >= recover_at:
            queue.recover(db, root, repair=False)
            recover_at = now + queue.TTL
        if not pending and now >= scan and len(active) < limit:
            if not is_paused(db):
                rows = db.execute("SELECT id FROM jobs WHERE state='pending' AND (? IS NULL OR id=?) ORDER BY id",
                                  (selector, selector))
                pending.extend(item for item, in rows if item not in active)
                if pending and subprocess.check_output([HERE / "agent-state", "key"], text=True).strip() != root.name:
                    raise ValueError("checkout changed repositories, stopping dispatcher")
            scan = now + delay if mode == "start" else float("inf")
            delay = min(15, delay * 2)
        if pending and is_paused(db):
            pending.clear()
        while pending and len(active) < limit and not stopping and not (stop and stop.exists()):
            item = pending.popleft()
            active[item] = subprocess.Popen([*SELF, root, "work", item])
        if not active and not pending and mode != "start":
            break
        time.sleep(.2 if active else min(1, max(0, scan - now)))
    for proc in active.values():
        proc.wait()
    return int(failed)


def main(root, mode, *args, submit=None):
    if mode == "work":
        return work(root, *args)
    parser = argparse.ArgumentParser(prog="agent-queue dispatch " + mode)
    parser.add_argument("-j", type=int, default=2)
    parser.add_argument("--repo", default=root.name)
    parser.add_argument("--job", metavar="ID")
    options = parser.parse_args(args)
    if options.j < 1 or root.name != options.repo:
        parser.error("invalid concurrency or repository mismatch")
    if options.job is not None and mode != "drain":
        parser.error("--job is only valid with agent-queue dispatch drain")
    if options.job is not None:
        if not options.job.strip():
            parser.error("--job needs a job ID")
        _, jobs, _ = snapshot(root)
        row = jobs.get(options.job)
        if not row:
            parser.error(f"no such job {options.job}")
        if row["state"] != "pending":
            parser.error(f"job {options.job} is {row['state']}, not pending")
    q = root / "queue"
    (q / "leases").mkdir(parents=True, exist_ok=True)
    stop = q / "dispatch.stop"
    # Foreground runs may coexist and rescan the queue. A scoped launch must
    # exclude them until its own poller exits, including across the fork.
    extra_fds = ()
    if mode == "run" or submit is not None or options.job is not None:
        scope = (q / "dispatch.scope.lock").open("a")
        access = fcntl.LOCK_SH if mode == "run" else fcntl.LOCK_EX
        try:
            fcntl.flock(scope, access | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("dispatcher busy, retry after the current run exits")
        extra_fds = (scope.fileno(),)
    if mode != "run":
        lock = (q / "dispatch.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if submit is not None or options.job is not None:
                raise ValueError("dispatcher busy, retry from this chat after it exits")
            if mode == "stop":
                stop.touch()
            elif mode == "drain" and (stop.exists() or not polling(q)):
                raise ValueError("dispatcher busy, retry agent-queue dispatch drain after it exits")
            elif mode not in ("status", "drain"):
                raise ValueError("dispatcher already running")
            print("stopping" if stop.exists() else "running")
            return 0
        if mode in ("status", "stop"):
            print("stopped")
            return 0
        stop.unlink(missing_ok=True)
    checkout = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()
    os.chdir(checkout)
    if mode in ("start", "drain"):
        # Only publish manager work after excluding pollers with a different Herdr parent.
        if submit is not None:
            options.job = submit()
            if not options.job:
                raise ValueError("missing manager job ID")
        # Pass the already-held lock across exec. Never signal a PID read from disk.
        read_fd, write_fd = os.pipe()
        with os.fdopen(read_fd) as response:
            poll_argv = [*SELF, root, "poll", mode, str(options.j), str(write_fd)]
            if options.job is not None:
                poll_argv.append(options.job)
            with os.fdopen(write_fd, "w"), (q / "dispatch.log").open("a") as log:
                proc = subprocess.Popen(poll_argv,
                                        pass_fds=(lock.fileno(), write_fd, *extra_fds), stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            result = response.read().strip()
        if result != "ready":
            proc.wait()
            raise ValueError(result or f"dispatcher failed to initialize, see {q / 'dispatch.log'}")
        if submit is None:
            print(f"started {proc.pid} (log: {q / 'dispatch.log'})")
        return 0
    return poll(root, mode, options.j, None if mode == "run" else stop)


if __name__ == "__main__":
    ready = None
    try:
        root = Path(sys.argv[1]).absolute()
        if sys.argv[2] == "poll":
            ready = os.fdopen(int(sys.argv[5]), "w")
            selector = sys.argv[6] if len(sys.argv) > 6 else None
            sys.exit(poll(root, sys.argv[3], int(sys.argv[4]), root / "queue/dispatch.stop", ready, selector))
        sys.exit(main(root, *sys.argv[2:]))
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as err:
        if ready and not ready.closed:
            ready.write(str(err))
            ready.close()
        sys.exit(f"agent-queue: {err}")
