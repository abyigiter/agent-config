"""Feature ownership and recovery with real Git and SQLite, isolated Herdr identities."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time


BIN = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN))
from factory_feature import route

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    repo = home / "ledger"
    state = home / "state"
    root = state / "a-b-ledger"
    repo.mkdir()
    env = dict(HOME=str(home), PATH=f"{home}:{BIN}:{os.environ['PATH']}", AGENT_STATE_DIR=str(state),
               HC_TERMINAL_ID="t1", CODEX_THREAD_ID="test")
    hc = home / "hc"
    hc.write_text("""#!/usr/bin/env python3
import os,sys,json
from pathlib import Path
data=json.loads((Path.home()/'sessions').read_text())
if sys.argv[1]=='ls':
    print(json.dumps({'terminals':list(data.values())}))
elif sys.argv[1]=='get' and sys.argv[2] in data:
    print(json.dumps(data[sys.argv[2]]))
else:
    sys.exit(1)
""")
    hc.chmod(0o755)
    app = home / "herdr-app"
    app.write_text('#!/bin/sh\necho "{}"\n')
    app.chmod(0o755)

    def sessions(**changes):
        data = {}
        for i in range(1, 4):
            addr = f"t{i}"
            data[addr] = dict(address=addr, state="live", parent=None, created_ms=i,
                              status={"state": "working", "app": "codex"},
                              foreground={"pid": os.getpid(), "cwd": str(repo)})
        for addr, change in changes.items():
            data[addr].update(change)
        (home / "sessions").write_text(json.dumps(data))

    def run(*args, cwd=repo, error=None, **extra):
        result = subprocess.run(args, cwd=cwd, env={**env, **extra}, text=True, capture_output=True, timeout=12)
        if error:
            assert result.returncode and error in result.stderr, (args, result)
        else:
            assert result.returncode == 0, (args, result)
        return result.stdout.strip()

    def feature(*args, **opts):
        output = run("agent-queue", "feature", *args, **opts)
        return json.loads(output) if output else None

    def manager(*args, **opts):
        return run("agent-queue", "manager", *args, **opts, cwd=home, HC_TERMINAL_ID="t3")

    run("git", "init", "-q", "-b", "main")
    run("git", "remote", "add", "origin", "git@github.com:a-b/ledger.git")
    sessions()
    old = run("agent-state", "run", "implement", "history")
    run("agent-state", "set", old, "status=done", "branch=feat/fees", "pr=https://github.com/a-b/ledger/pull/14")
    assert feature("list") == []
    feature("bind", "payments", "--epic", "#100", HC_AGENT_ROLE="worker", error="main chat")
    sessions(t1={"parent": "t2"})
    feature("bind", "payments", error="main Herdr")
    sessions(t1={"status": {"app": "pi"}, "foreground": {"pid": 1, "cwd": str(repo)}})
    feature("bind", "payments", error="main Herdr")
    sessions()
    first = feature("bind", "payments", "--epic", "#100")
    assert first["terminal"] == "t1" and first["owner"] == "live"
    assert feature("show", "payments", CODEX_THREAD_ID="other-chat")["owner"] == "offline"
    assert feature("show", "payments", HC_TERMINAL_ID="t3")["owner"] == "unknown"
    feature("bind", "duplicate", error="already owns")
    feature("release", "payments", CODEX_THREAD_ID="other-chat", error="verified feature owner")
    feature("link", "payments", "issue", "101")
    feature("link", "payments", "run", old)
    feature("link", "payments", "run", "/tmp/foreign", error="unknown run")
    assert feature("resolve", "branch", "feat/fees")["name"] == "payments"
    feature("bind", "taxes", "--epic", "200", HC_TERMINAL_ID="t2")
    feature("link", "taxes", "branch", "release", HC_TERMINAL_ID="t2")
    feature("link", "payments", "branch", "release+v2")
    feature("link", "taxes", "pr", "42", HC_TERMINAL_ID="t2")
    feature("link", "taxes", "pr", "https://github.com/a-b/ledger/pull/43", HC_TERMINAL_ID="t2")
    assert set(feature("show", "taxes")["prs"]) == {f"https://github.com/a-b/ledger/pull/{n}" for n in (42, 43)}
    feature("link", "taxes", "branch", "feat/fix-#101", HC_TERMINAL_ID="t2")
    assert "taxes inbox" in manager("assign", "ledger", "Fix branch feat/fix-#101")
    conflict = run("agent-state", "run", "implement", "conflict", HC_TERMINAL_ID="t3")
    run("agent-state", "set", conflict, "status=done", "branch=release")
    feature("link", "payments", "run", conflict, error="already belongs")
    run("agent-state", "set", conflict, "branch=main", "pr=https://github.com/a-b/ledger/pull/42?test=1#discussion_r123")
    feature("link", "payments", "run", conflict, error="already belongs")
    run("agent-state", "set", conflict, "pr=https://github.com/a/b-ledger/pull/18")
    feature("link", "payments", "run", conflict, error="different repository")
    run("git", "symbolic-ref", "HEAD", "refs/heads/release")
    run("agent-state", "run", "implement", "conflict", error="already belongs")
    run("git", "symbolic-ref", "HEAD", "refs/heads/main")
    feature("link", "taxes", "issue", "101", HC_TERMINAL_ID="t2", error="already belongs")
    feature("link", "taxes", "run", old, HC_TERMINAL_ID="t2", error="already belongs")
    print("ok   verified ownership, exclusive references and historical links")

    current = run("agent-state", "run", "implement", "followup")
    run("agent-state", "set", current, "pr=42", error="already belongs")
    run("agent-state", "set", current, "branch=feat/followup", "pr=6212", "status=blocked")
    (Path(current) / "decisions.md").write_text("Use cents")
    (Path(current) / "report.md").write_text("Confirm rounding" * 180)
    for extra in (dict(HC_AGENT_ROLE="worker"), dict(AGENT_RUN="1"), dict(AGENT_RUN_PROVIDER="codex")):
        d = run("agent-state", "run", "implement", "unrelated", **extra)
        run("agent-state", "set", d, "status=done")
    assert set(feature("show", "payments")["runs"]) == {current, old}
    assert feature("resolve", "pr", "#6212")["name"] == "payments"
    manager("assign", "ledger", "Both #101 and #200", error="ambiguous feature")
    manager("assign", "ledger", "Fix #101 on Branch release", error="ambiguous feature")
    assert route(root, repo, "Coordinate with https://github.com/a/b-ledger/pull/101", []) is None
    manager("assign", "ledger", "Fix #101", "--provider", "codex", error="without queue flags")
    assert "inbox" in manager("assign", "ledger", "Fix PR #6212")
    assert "inbox" in manager("assign", "ledger", "Check feat/followup on branch release+v2")
    queued = json.loads(manager("feature", "ledger", "send", "payments", "Last"))
    assert not run("agent-queue", "list")
    manager("feature", "ledger", "pull", "payments", error="feature chat")
    feature("pull", "payments", HC_TERMINAL_ID="t2", error="verified feature owner")
    received = feature("pull")
    assert received["task"] == "Fix PR #6212" and received["pending"] == 3
    assert received == feature("pull", "payments")
    feature("ack", "payments", str(queued["id"]), error="oldest")
    feature("ack", "payments", str(received["id"]), HC_TERMINAL_ID="t2", error="verified feature owner")
    feature("ack", "payments", str(received["id"]))
    assert feature("show", "payments")["completed"][0]["id"] == received["id"]
    second = feature("pull")
    assert second["task"] == "Check feat/followup on branch release+v2"
    print("ok   only direct runs attach, exact manager routing and durable ordered delivery")

    with sqlite3.connect(root / "factory.sqlite3") as db:
        db.execute("UPDATE runs SET updated=? WHERE dir=?", (time.time()-864000, old))
    board = json.loads(run("factory-board"))
    card = next(g for g in board["features"] if g["name"] == "payments")
    assert card["pending"] == 2 and card["terminal"] == "t1"
    assert set(card["prs"]) == {f"https://github.com/a-b/ledger/pull/{n}" for n in (14, 6212)}
    run("agent-state", "set", current, "pr=6213")
    run("agent-state", "set", current, "pr=6214")
    assert feature("resolve", "pr", "6212")["name"] == "payments"
    assert feature("resolve", "pr", "6213")["name"] == "payments"
    assert "pr #6213" in feature("recover", "payments")["refs"]
    assert {r["dir"] for r in board["runs"] if r["feature"] == card["id"]} == {current, old}
    feature("rebind", "payments", "1", HC_TERMINAL_ID="t3", error="not confirmed offline")
    sessions(t1={"foreground": {}})
    assert feature("show", "payments")["owner"] == "unknown"
    feature("rebind", "payments", "1", HC_TERMINAL_ID="t3", error="not confirmed offline")
    sessions(t1={"foreground": {"pid": os.getpid(), "cwd": str(repo),
                                "argv": ["codex", "resume", "11111111-1111-1111-1111-111111111111"]}})
    assert feature("show", "payments")["owner"] == "offline"
    assert feature("pull") is None
    sessions(t1={"created_ms": 12345})
    assert feature("pull") is None
    packet = feature("recover", "payments")
    assert packet["history"][0]["more"] == [str(Path(current) / "report.md")]
    assert "terminal" not in packet and packet["owner"] == "offline"
    assert packet["history"][0]["decisions"] == "Use cents" and packet["history"][0]["status"] == "blocked"
    feature("send", "payments", "After restart")
    rebound = feature("rebind", "payments", "1", HC_TERMINAL_ID="t3")
    assert rebound["pending"] == 3 and rebound["terminal"] == "t3"
    feature("rebind", "payments", "1", error="stale generation")
    feature("ack", "payments", str(second["id"]), HC_TERMINAL_ID="t3", error="pull the oldest")
    assert feature("pull", HC_TERMINAL_ID="t3")["id"] == second["id"]
    assert feature("release", "payments", HC_TERMINAL_ID="t3")["owner"] == "offline"
    print("ok   grouped history, lost-session recovery, generation fencing and redelivery")
