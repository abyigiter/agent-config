"""Real queue and dispatcher in an isolated checkout, fake Codex and Herdr."""
import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import tempfile
import time

BIN = Path(__file__).resolve().parents[1] / "bin"


def eventually(check):
    end = time.monotonic() + 25
    while not check():
        if time.monotonic() >= end:
            raise AssertionError((check, list(db.execute("SELECT task,state FROM jobs")), log.read_text()))
        time.sleep(.1)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    repo = home / "repo with spaces"
    other = home / "unrelated" / repo.name
    base = home / "state"
    root = base / "repo_with_spaces"
    log = root / "queue/dispatch.log"
    env = dict(HOME=str(home), TMPDIR=tmp, PATH=f"{home}:{BIN}:{os.environ['PATH']}", AGENT_STATE_DIR=str(base),
               CODEX_THREAD_ID="caller")
    for checkout in (repo, other):
        checkout.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=checkout, env=env, check=True)

    def queue(*args, ok=True, error="", cwd=repo, **extra):
        r = subprocess.run(["agent-queue", *args], cwd=cwd, env={**env, **extra}, text=True,
                           capture_output=True, timeout=15)
        assert (r.returncode == 0) == ok, (args, r.stdout, r.stderr)
        assert error in r.stderr, r.stderr
        return r.stdout.strip()

    def fake(name, script):
        (home / name).write_text("#!/bin/sh\nset -eu\n" + script)
        (home / name).chmod(0o755)

    fake("herdr-app", 'echo "{}"')
    fake("claude", 'touch "$HOME/wrong"; exit 1')
    fake("pi", 'touch "$HOME/wrong"; exit 1')
    for name in ("zsh", "python3"):
        fake(name, 'echo "$*" >> "$HOME/argv"\nexec ' + shlex.quote(shutil.which(name)) + ' "$@"')
    fake("codex", """
test "$#" = 3 && test "$1" = exec && test "$2" = -- || exit 9
test -z "${FACTORY_HANDOFF_FILE:-}${FACTORY_HANDOFF_TOKEN:-}" || exit 9
echo "$3" >> "$HOME/started"
if [ "${HC_TERMINAL_ID:-}" = t99 ]; then
    echo "${PI_HERDR_ACCOUNT-unset}|${PI_CODING_AGENT_DIR-unset}" > "$HOME/settings"
fi
echo "real worker progress" >&2
case "$3" in
    *broken*) exit 9 ;;
    *question*) if [ -f "$AGENT_STATE_RUN/answer.md" ]; then
                    agent-state set "$AGENT_STATE_RUN" status=done
                else
                    agent-state set "$AGENT_STATE_RUN" status=blocked
                fi ;;
    *snapshot*) agent-queue add next --provider codex > "$HOME/next"
                agent-state set "$AGENT_STATE_RUN" status=done ;;
    *hold-once*) touch "$HOME/holding"
                 while [ ! -f "$HOME/release-once" ]; do sleep .1; done
                 agent-state set "$AGENT_STATE_RUN" status=done ;;
    *hold*) agent-state set "$AGENT_STATE_RUN" status=done
            while [ ! -f "$HOME/release" ]; do sleep .1; done ;;
    *) agent-state set "$AGENT_STATE_RUN" status=done ;;
esac
""")
    fake("hc", """
case "$1" in
    run)
        echo "$*" >> "$HOME/argv"
        python3 -c 'from pathlib import Path
files = list(Path.home().glob("state/*/runs/*/.handoff-*"))
assert len(files) == 1 and files[0].stat().st_mode & 0o777 == 0o600'
        [ -z "${FAIL_HC:-}" ] || { echo "$*" >&2; exit 42; }
        while [ "$1" != -- ]; do
            if [ "$1" = --parent ]; then echo "$2" > "$HOME/parent"; fi
            shift
        done
        shift
        (for i in 1 2 3 4 5; do [ ! -f "$HOME/missed" ] || break; sleep .1; done
         sleep .2
         HC_TERMINAL_ID=t99 PI_HERDR_ACCOUNT=exhausted PI_CODING_AGENT_DIR=/wrong "$@" || true
         touch "$HOME/exited") </dev/null >"$HOME/stream" 2>&1 &
        echo '{"address":"t99"}' ;;
    get) case "$2" in
             t1|t2) echo '{"state":"live"}'; exit 0 ;;
             t99) ;;
             *) exit 1 ;;
         esac
         if [ ! -f "$HOME/missed" ]; then touch "$HOME/missed"; exit 1; fi
         [ ! -f "$HOME/exited" ] && echo '{"state":"live"}' ;;
    *) exit 2 ;;
esac
""")
    invalid = home / "invalid" / root.name
    invalid.mkdir(parents=True)
    (invalid / "factory.sqlite3").write_text("invalid database" * 32)
    for mode in ("start", "drain"):
        assert not queue("dispatch", mode, ok=False, error="not a database", AGENT_STATE_DIR=str(invalid.parent))
    print("ok   detached initialization failures reach the caller")

    (root / "queue").mkdir(parents=True)
    (root / "queue/repo").write_text(str(repo))
    queue("recover", cwd=other, ok=False, error="different repository")
    queue("pause")
    db = sqlite3.connect(root / "factory.sqlite3", isolation_level=None)
    db.executescript("""CREATE TABLE captured(token TEXT);
        CREATE TRIGGER capture AFTER INSERT ON leases BEGIN INSERT INTO captured VALUES(new.token); END;""")

    def state(item):
        return db.execute("SELECT state FROM jobs WHERE id=?", (item,)).fetchone()[0]

    def provider(item):
        return db.execute("SELECT provider FROM job_meta WHERE item=?", (item,)).fetchone()[0]

    old = queue("add", "default from Codex")
    explicit = queue("add", "override", "--provider", "pi")
    assert provider(old) == "claude" and provider(explicit) == "pi"
    queue("drop", old)
    queue("drop", explicit)
    task = 'literal $(touch "$HOME/injected") ; echo *'
    first = queue("add", task, "noship", "--provider", "codex")
    assert provider(first) == "codex"
    queue("dispatch", "once")
    assert state(first) == "pending"
    queue("dispatch", "drain", "--repo", "other", ok=False)
    assert queue("dispatch", "status") == "stopped"
    cache = home / ".local/state/herdr-usage/quotas"
    cache.mkdir(parents=True)
    now = int(time.time() * 1000)
    quota = cache / "fake.json"
    quota.write_text(json.dumps(dict(v=1, provider="codex", at=now, week=dict(pct=100, resets=now+120000))))
    try:
        queue("dispatch", "start", "-j", "1")
        assert queue("dispatch", "status") == "running"
        queue("dispatch", "start", ok=False)
        queue("add", "wrong repo", cwd=other, ok=False, error="different repository")
        queue("run", cwd=other, ok=False, error="different repository")
        result = subprocess.run(["python3", "-B", BIN / "factory_queue.py", root, "admit", first],
                                cwd=other, env=env, capture_output=True, text=True, timeout=10)
        assert result.returncode and "different repository" in result.stderr
        assert db.execute("SELECT path FROM checkout").fetchone()[0] == str(repo)
        assert not db.execute("SELECT 1 FROM jobs WHERE task='wrong repo'").fetchone()
        print("ok   same-name checkout cannot enqueue, take over or admit work")
        assert state(first) == "pending"
        queue("resume")
        eventually(lambda: "quota" in log.read_text())
        assert state(first) == "pending"
        quota.write_text("{}")
        eventually(lambda: state(first) == "done")
        later = queue("add", "later", "--provider", "codex", CODEX_THREAD_ID="")
        eventually(lambda: state(later) == "done")
        assert (home / "started").read_text().splitlines() == [f"$do {task} noship", "$do later"]
        assert not (home / "injected").exists()
        question = queue("add", "question", "--provider", "codex")
        eventually(lambda: state(question) == "blocked")
        queue("answer", question, "yes")
        assert queue("dispatch", "drain", "--repo", root.name) == "running"
        eventually(lambda: state(question) == "done")
        assert (home / "started").read_text().splitlines()[-1] == "$do question resume"
    finally:
        queue("dispatch", "stop")
        eventually(lambda: queue("dispatch", "status") == "stopped")
    print("ok   singleton, pause, quota retry, literal prompt, later arrival and stop")

    snapshot = queue("add", "snapshot", "--provider", "codex")
    queue("dispatch", "once")
    following = (home / "next").read_text().strip()
    assert state(snapshot) == "done" and state(following) == "pending"
    queue("drop", following)
    print("ok   one polling cycle leaves new arrivals for the next cycle")

    answered = queue("add", "another question", "--provider", "codex")
    queue("dispatch", "once")
    assert state(answered) == "blocked"
    held_once = queue("add", "hold-once", "--provider", "codex")
    once = subprocess.Popen(["agent-queue", "dispatch", "once"], cwd=repo, env=env, stdout=subprocess.DEVNULL)
    try:
        eventually((home / "holding").exists)
        queue("answer", answered, "yes")
        queue("dispatch", "drain", ok=False, error="retry agent-queue dispatch drain")
    finally:
        (home / "release-once").touch()
        assert once.wait(timeout=15) == 0
    assert state(held_once) == "done" and state(answered) == "pending"
    queue("dispatch", "drain")
    eventually(lambda: queue("dispatch", "status") == "stopped")
    assert state(answered) == "done"
    print("ok   answering during once reports a retryable wake-up failure and drain resumes it")

    broken = queue("add", "broken", "--provider", "codex")
    queue("dispatch", "once")
    assert state(broken) == "failed"
    unknown = queue("add", "unsupported", "--provider", "unknown")
    claims = db.execute("SELECT count(*) FROM captured").fetchone()
    queue("dispatch", "once", error="unsupported provider", HC_TERMINAL_ID="t1")
    assert state(unknown) == "pending" and not (home / "parent").exists()
    assert db.execute("SELECT count(*) FROM captured").fetchone() == claims
    queue("drop", unknown)
    missing = queue("add", "bad launch", "--provider", "codex")
    queue("dispatch", "once", HC_AGENT_MAIN="closed", HC_TERMINAL_ID="t1", error="parent closed unavailable")
    assert state(missing) == "pending" and db.execute("SELECT count(*) FROM captured").fetchone() == claims
    queue("dispatch", "drain", HC_TERMINAL_ID="t1", FAIL_HC="1")
    eventually(lambda: queue("dispatch", "status") == "stopped")
    assert state(missing) == "failed"
    assert not (home / "wrong").exists()
    print("ok   failed provider and failed helper release the lease without fallback")

    held = queue("add", "hold", "--provider", "codex")
    for flags, error in [
        (["--after"], "needs a value"),
        (["--after", "../outside"], "invalid dependency"),
        (["--after=typo"], "use --after"),
        (["--after", held, "--after", "missing"], "unknown dependency"),
        (["--after", held, "--after", held], "duplicate dependency"),
    ]:
        queue("add", "invalid", *flags, ok=False, error=error)
    assert not db.execute("SELECT 1 FROM jobs WHERE task='invalid'").fetchone()
    assert db.execute("PRAGMA user_version").fetchone()[0] == 2

    def reason(item):
        board = json.loads(subprocess.check_output(["factory-board"], cwd=repo, env=env, text=True))
        wait = next(j["reason"] for j in board["queues"][0]["pending_items"] if j["id"] == item)
        assert wait and wait in queue("list")
        return wait

    try:
        queue("dispatch", "start", "-j", "1", HC_AGENT_MAIN="t2", HC_TERMINAL_ID="t1",
              PI_HERDR_ACCOUNT="available", PI_CODING_AGENT_DIR=str(home / "agent dir"), PI_API_KEY="fake-key")
        def fields():
            row = db.execute("SELECT fields FROM runs JOIN jobs ON dir=run WHERE id=?", (held,)).fetchone()
            return json.loads(row[0]) if row else {}
        eventually(lambda: fields().get("status") == "done" and fields().get("terminal") == "t99")
        assert fields()["provider"] == "codex" and (home / "parent").read_text().strip() == "t2"
        assert (home / "settings").read_text().strip() == f"available|{home / 'agent dir'}"
        assert "fake-key" not in (home / "argv").read_text()
        assert (home / "missed").exists() and not list(root.glob("runs/*/.handoff-*"))
        assert "real worker progress" in (home / "stream").read_text()
        more = queue("add", "after stop", "--provider", "codex", "--after", held)
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        assert f"{held} (running)" in reason(more)
        # Simulate a pre-upgrade connection using the old claim SQL.
        try:
            db.execute("UPDATE jobs SET state='running' WHERE id=?", (more,))
        except sqlite3.IntegrityError as err:
            assert "unfinished dependency" in str(err)
        else:
            raise AssertionError("old runner bypassed dependency")
        queue("run", error=f"{held} (running)")
        assert state(more) == "pending"
        assert queue("dispatch", "stop") == "stopping"
        assert state(held) == "running"
    finally:
        (home / "release").touch()
        queue("dispatch", "stop")
        eventually(lambda: queue("dispatch", "status") == "stopped")
    assert state(held) == "done" and state(more) == "pending"
    print("ok   worker terminal, live output, parent ownership and graceful shutdown")

    (home / "exited").unlink()
    queue("dispatch", "once", HC_TERMINAL_ID="t1", PI_HERDR_ACCOUNT="")
    assert state(more) == "done" and (home / "settings").read_text().strip() == "unset|unset"
    print("ok   helper receives only selected provider settings and clears inherited defaults")

    argv = (home / "argv").read_text()
    assert "agent-state handoff " in argv and "run --json" in argv and "FACTORY_HANDOFF_TOKEN=" not in argv
    assert "bad launch" in log.read_text() and "launch failed" in log.read_text()
    output = argv + (home / "stream").read_text() + "".join(p.read_text() for p in root.rglob("*.log"))
    tokens = db.execute("SELECT token FROM captured").fetchall()
    assert tokens and all(token not in output for token, in tokens)
    print("ok   lease tokens absent from helper, launcher and state argv and failure logs")

    more = queue("add", "recover", "--provider", "codex")
    with db:
        db.execute("UPDATE jobs SET state='running' WHERE id=?", (more,))
        db.execute("INSERT INTO leases VALUES(?, 'expired', 0, 'claimed', '')", (more,))
    queue("dispatch", "drain", "--repo", root.name)
    eventually(lambda: queue("dispatch", "status") == "stopped")
    assert state(more) == "done" and not db.execute("SELECT * FROM leases").fetchall()
    print("ok   on-demand drain recovers a prelaunch crash and exits")

    parent = queue("add", "question again", "--provider", "codex")
    child = queue("add", "middle", "--provider", "codex", "--after", parent)
    peer = queue("add", "independent", "--provider", "codex")
    last = queue("add", "last", "--after", child, "--provider", "codex", "--after", peer,
                 "--", "--after", "literal")
    wait = reason(last)
    assert f"{child} (pending)" in wait and f"{peer} (pending)" in wait
    queue("run", "-j", "2")
    assert state(peer) == "done" and state(parent) == "blocked"
    assert f"{parent} (blocked)" in reason(child)
    assert db.execute("SELECT count(*) FROM jobs WHERE id IN (?,?) AND state='pending' AND run=''",
                      (child, last)).fetchone()[0] == 2
    queue("answer", parent, "yes")
    assert f"{parent} (pending)" in reason(child)
    queue("dispatch", "drain", "-j", "2")
    eventually(lambda: queue("dispatch", "status") == "stopped")
    assert all(state(j) == "done" for j in (parent, child, last))
    assert (home / "started").read_text().splitlines()[-3:] == [
        "$do question again resume", "$do middle", "$do last --after literal"]
    print("ok   chain and fan-in wait across block, answer and drain while independent work runs")

    doomed = queue("add", "broken parent", "--provider", "codex")
    stuck = queue("add", "dependent", "--after", doomed, "--provider", "codex")
    queue("dispatch", "once", "-j", "1")
    assert state(doomed) == "failed" and f"{doomed} (failed)" in reason(stuck)
    queue("drop", doomed)
    assert f"{doomed} (dropped)" in reason(stuck)
    queue("run", error=f"{doomed} (dropped)")
    assert state(stuck) == "pending"
    # Reusing a dropped ID could close a cycle or silently satisfy a stale edge.
    result = subprocess.run(["python3", "-B", BIN / "factory_queue.py", root, "add", doomed, "reuse",
                             "", repo, "--after", stuck], cwd=repo, env=env, capture_output=True, text=True)
    assert result.returncode and "cannot reuse" in result.stderr
    downstream = queue("add", "downstream", "--after", stuck, "--provider", "codex")
    assert f"{doomed} (dropped)" in reason(downstream)
    # A damaged graph must fail closed without stopping unrelated admissions.
    indirect = queue("add", "indirect", "--after", downstream, "--provider", "codex")
    db.execute("INSERT INTO job_dependencies VALUES(?,?)", (stuck, downstream))
    assert "cyclic dependency" in reason(stuck)
    assert reason(indirect) == f"blocked by upstream cycle via {downstream}"
    queue("add", "cycle", "--after", stuck, ok=False, error="cyclic dependency")
    free = queue("add", "free", "--provider", "codex", "--after", last)
    queue("run", "-j", "1", error="cyclic dependency")
    assert state(free) == "done" and state(stuck) == state(downstream) == "pending"
    print("ok   failed, dropped and cyclic prerequisites keep only the affected jobs pending")
