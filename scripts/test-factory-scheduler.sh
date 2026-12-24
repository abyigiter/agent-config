#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B - <<'PY'
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    base = home / "state"
    env = dict(os.environ, HOME=str(home), AGENT_STATE_DIR=str(base),
               PATH=f"{home}:{Path.cwd()}/bin:{os.environ['PATH']}")
    for key in ("AGENT_STATE_RUN", "HC_TERMINAL_ID", "HC_AGENT_MAIN", "CODEX_THREAD_ID", "PI_HERDR_ACCOUNT", "FACTORY_CLAIM"):
        env.pop(key, None)

    def run(repo, *cmd):
        r = subprocess.run(cmd, env=env, cwd=repo, capture_output=True, text=True, timeout=20)
        assert r.returncode == 0, (cmd, r.stdout, r.stderr)
        return r.stdout.strip()

    def add(repo, task, *args):
        return run(repo, "agent-queue", "add", task, "noship", *args)

    def admit(pair):
        repo, item = pair
        return run(repo, "python3", "-B", Path.cwd()/"bin/factory_queue.py", base/repo.name, "admit", item)

    def db(repo):
        return sqlite3.connect(base/repo.name/"factory.sqlite3")

    repos = [home / f"repo{i}" for i in range(4)]
    for repo in repos:
        repo.mkdir()
        run(repo, "git", "init", "-q", "-b", "main")

    jobs = [(repo, add(repo, f"job{i}")) for repo in repos[:3] for i in range(3)]
    with ThreadPoolExecutor(len(jobs)) as pool:
        results = list(pool.map(admit, jobs))
    counts = [db(r).execute("SELECT count(*) FROM leases").fetchone()[0] for r in repos[:3]]
    assert sum(counts) == 4 and max(counts) == 2, counts
    assert sum(s.startswith("DEFER") for s in results) == 5
    print("ok   independent claimers respect both global and per-repository limits")

    repo = repos[-1]
    (base/"factory.json").write_text('{"global":11,"per_repo":20}')
    first = add(repo, "first", "--files", "a/../file")
    assert not admit((repo, first)).startswith("DEFER")
    second = add(repo, "conflict", "--files", "./file")
    assert "conflict" in admit((repo, second))
    # ancestor/descendant conflicts in either order; sibling prefixes stay independent
    anc = add(repo, "ancestor", "--files", "src/auth")
    assert not admit((repo, anc)).startswith("DEFER")
    desc = add(repo, "descendant", "--files", "src/auth/login")
    assert "conflict" in admit((repo, desc))
    desc2 = add(repo, "desc2", "--files", "lib/util")
    assert not admit((repo, desc2)).startswith("DEFER")
    anc2 = add(repo, "anc2", "--files", "lib")
    assert "conflict" in admit((repo, anc2))
    sib = add(repo, "sibling", "--files", "src/auth2")
    assert not admit((repo, sib)).startswith("DEFER")
    later = add(repo, "later", "--files", "docs/readme")
    assert not admit((repo, later)).startswith("DEFER")
    cache = home / ".local/state/herdr-usage/quotas"
    cache.mkdir(parents=True)
    now = int(time.time()*1000)
    reading = dict(v=1,provider="claude",at=now,week=dict(pct=100,resets=now+60000))
    quota = add(repo, "deferred")
    statusline = home / ".claude/statusline/.usage-cache.json"
    statusline.parent.mkdir(parents=True)
    statusline.write_text(json.dumps(dict(fiveHour=100, fiveHourResets=now+60000)))
    assert "quota" in admit((repo, quota))
    statusline.write_text(json.dumps(dict(fiveHour=100, fiveHourResets=now-1000)))
    (cache/"pi-claude.json").write_text(json.dumps(reading))
    assert "quota" in admit((repo, quota))
    pi_dir = home / ".pi/agent"
    pi_dir.mkdir(parents=True)
    (pi_dir/"settings.json").write_text('{"defaultProvider":"anthropic"}')
    (home/"pi").write_text('#!/bin/sh\ntouch "$HOME/pi-launched"\n')
    (home/"pi").chmod(0o755)
    refused = subprocess.run(["agent-run", "--pi", "implement", "quota"], cwd=repo, text=True,
                             env=dict(env, PI_CODING_AGENT_DIR=str(pi_dir)), capture_output=True, timeout=20)
    assert refused.returncode == 4 and "quota" in refused.stderr and not refused.stdout
    assert not (home/"pi-launched").exists()
    print("ok   normalized file conflicts and exhausted quota defer before a run exists")

    # A real v1 snapshot has no policy, budget or action tables.
    with db(repo) as conn:
        conn.executescript("DROP TABLE job_meta; DROP TABLE budgets; DROP TABLE actions; PRAGMA user_version=1;")
        lease = conn.execute("SELECT * FROM leases").fetchall()
        events = conn.execute("SELECT * FROM events ORDER BY id").fetchall()
    assert "running" in run(repo, "agent-queue", "list")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda i: add(repo, f"migrate{i}"), range(3)))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert conn.execute("SELECT * FROM leases").fetchall() == lease
    assert conn.execute("SELECT * FROM events ORDER BY id").fetchall()[:len(events)] == events
    print("ok   concurrent v1 upgrade preserves active leases and event history")

    # Keep the main runner's two modes on the same fake backend and isolated state base.
    (home / "herdr-app").write_text("#!/bin/sh\necho '{}'\n")
    (home / "herdr-app").chmod(0o755)
    (home / "claude").write_text("#!/bin/sh\nexit 99\n")
    (home / "claude").chmod(0o755)
    fake = home / "codex"
    fake.write_text("""#!/bin/sh
echo "$*" >> "$HOME/launches"
case "$*" in
    *active-helper*)
        trap "" TERM
        sleep 30 &
        echo "$$ $!" > "$HOME/helper-pids"
        agent-state set "$AGENT_STATE_RUN" status=done
        wait ;;
    *slow*) exec sleep 30 ;;
    *question*) agent-state set "$AGENT_STATE_RUN" status=blocked ;;
    *) agent-state set "$AGENT_STATE_RUN" status=done ;;
esac
""")
    fake.chmod(0o755)
    for mode in ("headless", "herdr"):
        repo = home / mode
        repo.mkdir()
        run(repo, "git", "init", "-q", "-b", "main")
        if mode == "herdr":
            env["HC_TERMINAL_ID"] = "fake-parent"
            (home/"fake-parent").touch()
            app = home/"hc"
            app.write_text("""#!/usr/bin/env python3
import json, os, subprocess, sys, uuid
from pathlib import Path
args = sys.argv[1:]
if args[0] == "get":
    if not (Path.home()/args[1]).exists(): sys.exit(1)
    print(json.dumps({"state": "live"}))
else:
    assert args[0] == "run" and "--bg" in args and "--rm" in args and "--no-notify" in args
    assert args[args.index("--parent")+1] == "fake-parent" and "--outlive-parent" not in args
    address = "t" + uuid.uuid4().hex
    (Path.home()/address).touch()
    with (Path.home()/"helper-output").open("a") as out:
        cmd = ["sh", "-c", '"$@"; mv "$HOME/$HC_TERMINAL_ID" "$HOME/exited"', "_", *args[args.index("--")+1:]]
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                         cwd=args[args.index("--cwd")+1], env=dict(os.environ, HC_TERMINAL_ID=address))
    print(json.dumps({"address": address}))
""")
            app.chmod(0o755)
        (home/"launches").write_text("")
        add(repo, "unavailable")
        add(repo, "money", "--provider", "codex", "--max-usd", "1")
        add(repo, "slow", "--provider", "codex", "--max-seconds", "1")
        add(repo, "eligible", "--provider", "codex")
        run(repo, "agent-queue", "run", "-j", "1")
        states = dict(db(repo).execute("SELECT task,state FROM jobs"))
        assert states == dict(unavailable="pending", money="blocked", slow="blocked", eligible="done"), states
        launches = (home/"launches").read_text().splitlines()
        assert len(launches) == 2 and "slow" in launches[0] and "eligible" in launches[1], launches
        assert all("--max" not in s and "--provider" not in s for s in launches)
        print("ok  ", mode, "no USD launch, timeout enforced, later work proceeds")

    add(repo, "active-helper", "--provider", "codex", "--max-seconds", "60")
    run(repo, "agent-queue", "run")
    for pid in (home/"helper-pids").read_text().split():
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            continue
        raise AssertionError("slot released before the main helper stopped")
    print("ok   Herdr waits for the main process group after async completion")

    item = add(repo, "detached", "--provider", "codex", "--max-seconds", "60")
    token = admit((repo, item)).splitlines()[0]
    env["FACTORY_CLAIM"] = f"{item}:{token}"
    directory = Path(run(repo, "agent-state", "run", "do", "detached"))
    env.pop("FACTORY_CLAIM")
    orphan = directory / "orphan"
    run(repo, "python3", "-B", Path.cwd()/"bin/factory_budget.py", base/repo.name, directory,
        "--", "sh", "-c", 'sleep 30 </dev/null >/dev/null 2>&1 & echo $! > "$1"', "_", orphan)
    try:
        os.kill(int(orphan.read_text()), 0)
    except ProcessLookupError:
        pass
    else:
        raise AssertionError("a successful leader left its background child running")
    print("ok   normal command exit also stops background children")
    interrupted = directory / "interrupted"
    with subprocess.Popen(["python3", "-B", Path.cwd()/"bin/factory_budget.py", base/repo.name,
                           directory, "--task", "sh", "-c", 'echo $$ > "$1"; exec sleep 30', "_", interrupted],
                          cwd=repo, env=env) as supervisor:
        for _ in range(150):
            if interrupted.exists():
                break
            time.sleep(.02)
        supervisor.terminate()
        assert supervisor.wait(timeout=5) == 143
        try:
            os.kill(int(interrupted.read_text()), 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError("terminated supervisor left a live child")
    print("ok   supervisor termination stops the owned process group")
    pid = directory / "child"
    with subprocess.Popen(["python3", "-B", Path.cwd()/"bin/factory_budget.py", base/repo.name,
                           directory, "--helper", "sh", "-c", 'trap "" TERM; echo $$ > "$1"; exec sleep 30',
                           "_", pid], cwd=repo, env=env, start_new_session=True) as helper:
        for _ in range(150):
            if pid.exists():
                break
            time.sleep(.02)
        child = int(pid.read_text())
        run(repo, "agent-state", "set", directory, "status=done")
        run(repo, "python3", "-B", Path.cwd()/"bin/factory_queue.py", base/repo.name, "finish", item, token, "0")
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError("slot released before the detached task stopped")
        assert helper.wait(timeout=2) == 4
    print("ok   completed runs retain capacity until detached helpers stop")

    question = add(repo, "question", "--provider", "codex", "--max-seconds", "60")
    run(repo, "agent-queue", "run")
    with db(repo) as conn:
        conn.execute("UPDATE budgets SET deadline=1 WHERE dir=(SELECT run FROM jobs WHERE id=?)", (question,))
    run(repo, "agent-queue", "answer", question, "yes")
    run(repo, "agent-queue", "run")
    assert (home/"launches").read_text().count("question") == 1
    assert conn.execute("SELECT state,deadline FROM jobs JOIN budgets ON dir=run WHERE id=?", (question,)).fetchone() == ("blocked",1)
    print("ok   a delayed answer does not reset the execution deadline")

    running = base / "legacy/queue/running"
    running.mkdir(parents=True)
    for name in ("l1", "l2"):
        (running/name).write_text(f"{name}\nargs=\n")
    used = sum(db(r).execute("SELECT count(*) FROM leases").fetchone()[0] for r in repos)
    (base/"factory.json").write_text(json.dumps({"global":used+2}))
    assert "global" in admit((repo, add(repo, "extra", "--provider", "unknown")))
    assert not (base/"legacy/factory.sqlite3").exists()
    print("ok   unmigrated jobs count toward the cap without importing their repository")

    # Pause is per-repo and survives across processes; resume launches nothing.
    (base/"factory.json").write_text(json.dumps({"global": 1000, "per_repo": 1000}))
    fresh = home / "empty"
    fresh.mkdir()
    run(fresh, "git", "init", "-q", "-b", "main")
    run(fresh, "agent-queue", "pause")
    queues = json.loads(run(fresh, "factory-board"))["queues"]
    assert any(q["paused"] and q["dir"] == str(fresh) for q in queues)
    run(fresh, "agent-queue", "resume", fresh.name)
    repo_a, repo_b = repos[0], repos[1]
    run(repo_a, "agent-queue", "pause")
    paused = add(repo_a, "paused", "--provider", "unknown")
    assert admit((repo_a, paused)) == "DEFER queue paused"
    other = add(repo_b, "other", "--provider", "unknown")
    assert not admit((repo_b, other)).startswith("DEFER")
    run(repo_a, "agent-queue", "resume")
    assert not admit((repo_a, paused)).startswith("DEFER")
    print("ok   pause is per-repo, survives processes and resume launches nothing")

    # The board reports pause, wait reasons and remaining budgets without mutating state.
    repo = repos[0]
    running_item = add(repo, "board-run", "--provider", "unknown", "--max-seconds", "60", "--max-reviews", "2")
    token = admit((repo, running_item)).splitlines()[0]
    env["FACTORY_CLAIM"] = f"{running_item}:{token}"
    directory = Path(run(repo, "agent-state", "run", "do", "board-run"))
    env.pop("FACTORY_CLAIM")
    run(repo, "agent-queue", "pause")
    item = add(repo, "board-wait", "--provider", "unknown", "--max-seconds", "120")
    run(repo, "agent-state", "budget", directory, "review")
    out = json.loads(run(repo, "factory-board"))
    q = next(q for q in out["queues"] if q["repo"] == repo.name)
    assert q["paused"] is True
    wait = next(p for p in q["pending_items"] if p["id"] == item)
    assert wait["reason"] == "queue paused"
    assert wait["budget"] == {"seconds":120,"started":False}
    r = next(r for r in out["runs"] if r["dir"] == str(directory))
    assert r["budget"]["seconds"] == 60 and r["budget"]["started"] is False
    assert r["budget"]["reviews"] == 1
    assert not (base/"legacy/factory.sqlite3").exists()
    print("ok   board reports pause, wait reasons and remaining budgets read-only")

    url = "https://github.com/example/project/pull/8"
    run(repo, "agent-state", "set", directory, "pr=" + url, "worker_secs=19")
    (directory/"report.md").write_text("## Completed")
    (directory/"checks.txt").write_text("$ lint\nexit 1\n\n$ lint\nexit 0\n\n$ unfinished")
    (directory/"reviewer-out.md").write_text('Finding\n```json\n{"role":"reviewer","status":"ok","verdict":"BLOCK"}\n```\nBlocked: none')
    (directory/"reviewer-extra-out.md").symlink_to(directory/"state.md")
    linked = json.loads(run(repo, "factory-board", "--pr", url.lower()))["runs"]
    assert [r["dir"] for r in linked] == [str(directory)] and "detail" not in linked[0]
    assert not json.loads(run(repo, "factory-board", "--pr", url.replace("project", "other")))["runs"]
    assert not json.loads(run(repo, "factory-board", "--run", home))["runs"]
    detail = json.loads(run(repo, "factory-board", "--run", directory, "../state.md"))["runs"][0]["detail"]
    assert detail["report"] == "## Completed" and detail["timing"]["worker"] == 19
    assert [c["exit"] for c in detail["checks"]] == [1, 0]
    assert [r["body"] for r in detail["reviews"]] == ["Finding"]
    assert detail["reviews"][0]["verdict"] == "BLOCK"
    print("ok   run reports stay out of snapshots, linked history matches exact PRs and reads only run artifacts")

    # Direct (unclaimed) runs admit through the same limits and bind a budget before any work.
    # Isolate from the synthetic Claude quota created earlier and pick an explicit provider.
    env["AGENT_RUN_PROVIDER"] = "unknown"
    for quota in list((home / ".local/state/herdr-usage/quotas").glob("*.json")) + \
            list((home / ".claude/statusline").glob("*.json")):
        quota.unlink()
    direct_repo = home / "direct"
    direct_repo.mkdir()
    run(direct_repo, "git", "init", "-q", "-b", "main")
    (base/"factory.json").write_text(json.dumps({"global": 1000, "per_repo": 1}))

    def direct(task):
        return subprocess.run(["agent-state", "run", "implement", task], env=env, cwd=direct_repo,
                              capture_output=True, text=True, timeout=20)

    first = direct("first")
    assert first.returncode == 0, (first.stdout, first.stderr)
    first_dir = first.stdout.strip()
    assert Path(first_dir).is_dir()
    budget = db(direct_repo).execute(
        "SELECT max_seconds, started, deadline FROM budgets WHERE dir=?", (first_dir,)).fetchall()
    assert budget == [(None, None, None)], budget

    second = direct("second")
    assert second.returncode == 4 and "limit" in second.stderr.strip(), (second.returncode, second.stderr)
    assert not second.stdout
    assert db(direct_repo).execute("SELECT count(*) FROM runs").fetchone()[0] == 1
    assert db(direct_repo).execute("SELECT count(*) FROM budgets").fetchone()[0] == 1
    assert len(list((base/"direct"/"runs").iterdir())) == 1
    print("ok   direct admission is mandatory and denied work leaves no run, budget or directory")

    # A configured default budget binds and starts its deadline before the run returns.
    (base/"factory.json").write_text(json.dumps(
        {"global": 2000, "per_repo": 20, "default_budget": {"max_seconds": 5}}))
    third = direct("third")
    assert third.returncode == 0, third.stderr
    third_dir = third.stdout.strip()
    row = db(direct_repo).execute(
        "SELECT max_seconds, started IS NOT NULL, deadline IS NOT NULL FROM budgets WHERE dir=?",
        (third_dir,)).fetchone()
    assert row == (5, 1, 1), row
    print("ok   a direct run binds the configured budget and starts its deadline before work")

    # A direct declaration conflicts with a running queue job's overlapping path, both ways.
    conflict_repo = home / "conflict"
    conflict_repo.mkdir()
    run(conflict_repo, "git", "init", "-q", "-b", "main")
    (base/"factory.json").write_text(json.dumps({"global": 1000, "per_repo": 1000}))
    job = add(conflict_repo, "job", "--files", "src/view/a.js")
    assert not admit((conflict_repo, job)).startswith("DEFER")
    denied = subprocess.run(["agent-state", "run", "implement", "overlap", "--files", "src"],
                            env=env, cwd=conflict_repo, capture_output=True, text=True, timeout=20)
    assert denied.returncode == 4 and "conflict" in denied.stderr, (denied.returncode, denied.stderr)
    assert not denied.stdout
    print("ok   a direct declaration conflicts with a running queue job's ancestor path")

    # A stale direct run cannot reclaim capacity without a fresh admission (fresh base, global 1).
    base2 = home / "state2"; base2.mkdir()
    env2 = dict(env, AGENT_STATE_DIR=str(base2))
    (base2/"factory.json").write_text(json.dumps({"global": 1, "per_repo": 1}))
    stale_a = home / "stale-a"; stale_a.mkdir()
    stale_b = home / "stale-b"; stale_b.mkdir()
    for repo in (stale_a, stale_b):
        subprocess.run(["git", "init", "-q", "-b", "main"], env=env2, cwd=repo, check=True)
    first = subprocess.run(["agent-state", "run", "implement", "old"], env=env2, cwd=stale_a,
                           capture_output=True, text=True, timeout=20)
    assert first.returncode == 0, first.stderr
    stale_dir = first.stdout.strip()
    with sqlite3.connect(base2/"stale-a"/"factory.sqlite3") as conn:
        conn.execute("UPDATE runs SET updated=? WHERE dir=?", (time.time()-30*3600, stale_dir))
    board = json.loads(subprocess.check_output(["factory-board", "48"], env=env2, cwd=stale_a))
    assert board["runs"][0]["status"] == "stale" and not board["queues"]
    second = subprocess.run(["agent-state", "run", "implement", "new"], env=env2, cwd=stale_b,
                            capture_output=True, text=True, timeout=20)
    assert second.returncode == 0, second.stderr
    refresh = subprocess.run(["agent-state", "set", stale_dir, "step=2"], env=env2, cwd=stale_a,
                             capture_output=True, text=True, timeout=20)
    assert refresh.returncode == 4 and "limit" in refresh.stderr, (refresh.returncode, refresh.stderr)
    print("ok   a stale direct run needs admission before its timestamp is refreshed")

    # File-only (legacy) stale state is imported before the refresh is judged, so it is denied too.
    legacy_repo = home / "stale-legacy"; legacy_repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], env=env2, cwd=legacy_repo, check=True)
    legacy_run = base2 / "stale-legacy" / "runs" / "implement-old-20200101000000"
    legacy_run.mkdir(parents=True)
    (legacy_run / "state.md").write_text(
        "workflow: implement\ntask: old\nstatus: running\nstep: 0\nrepo: stale-legacy\n")
    os.utime(str(legacy_run / "state.md"), (1, 1))
    refresh2 = subprocess.run(["agent-state", "set", str(legacy_run), "step=2"], env=env2, cwd=legacy_repo,
                              capture_output=True, text=True, timeout=20)
    assert refresh2.returncode == 4 and "limit" in refresh2.stderr, (refresh2.returncode, refresh2.stderr)
    print("ok   a stale file-only run needs admission before its timestamp is refreshed")

    def state(repo, *args, rc=0):
        result = subprocess.run(["agent-state", *args], env=env2, cwd=repo,
                                capture_output=True, text=True, timeout=20)
        assert result.returncode == rc, (args, result.stdout, result.stderr)
        return result.stdout.strip()

    state(stale_b, "set", second.stdout.strip(), "status=done")
    state(stale_a, "budget", stale_dir, "worker", rc=4)
    (base2/"factory.json").write_text('{"global":1,"default_budget":{"max_seconds":300}}')
    state(stale_b, "set", legacy_run, "status=running", rc=2)
    state(legacy_repo, "set", legacy_run, "status=running")
    state(stale_a, "run", "implement", "no room", rc=4)
    state(legacy_repo, "set", legacy_run, "paths=[]", rc=2)
    state(legacy_repo, "set", legacy_run, "status=blocked")
    with sqlite3.connect(legacy_run.parents[1]/"factory.sqlite3") as conn:
        assert conn.execute("SELECT deadline FROM budgets").fetchone()[0] > time.time()
        conn.execute("UPDATE budgets SET deadline=1")
    state(stale_a, "set", stale_dir, "status=running")
    state(legacy_repo, "set", legacy_run, "status=running", rc=4)
    assert state(legacy_repo, "get", legacy_run, "budget_block") == "duration limit reached"
    print("ok   legacy readmission holds capacity and persists expiry even while full")
    with sqlite3.connect(base2/"stale-a"/"factory.sqlite3") as conn:
        conn.execute("UPDATE budgets SET deadline=1 WHERE dir=?", (stale_dir,))
    state(stale_a, "set", stale_dir, "status=done", rc=4)
    assert state(stale_a, "get", stale_dir, "status") == "blocked"
    answered = state(stale_b, "run", "implement", "released after expiry")
    state(stale_b, "set", answered, "status=blocked")
    with sqlite3.connect(base2/"stale-b"/"factory.sqlite3") as conn:
        conn.execute("UPDATE budgets SET deadline=1 WHERE dir=?", (answered,))
    state(stale_b, "set", answered, "status=done", rc=4)
    assert state(stale_b, "get", answered, "budget_block") == "duration limit reached"
    print("ok   expired interactive completion persists a block and releases its slot")
PY
