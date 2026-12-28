"""Feature ownership and recovery with real Git and SQLite, isolated Herdr identities."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid


BIN = Path(__file__).resolve().parents[1] / "bin"
sys.path.insert(0, str(BIN))
from factory_feature import route, task_refs

assert task_refs("Create a branch for #123", "") == ["issue #123"]
assert task_refs("Fix branch protection for #101", "") == ["issue #101"]
assert task_refs("Fix branch `release`", "") == ["branch release"]
assert task_refs("Use branch feat/stack-2", "") == ["branch feat/stack-2"]
assert task_refs("456 nopush", "", "fix-pr-reviews") == ["pr #456"]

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
            assert result.returncode, (args, result)
            for message in error if isinstance(error, (tuple, list)) else (error,):
                if isinstance(message, str):
                    assert message in result.stderr, (args, result)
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
    old = run("agent-state", "run", "implement", "history", FACTORY_AUTO_BIND="0")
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
    conflict = run("agent-state", "run", "implement", "conflict", HC_TERMINAL_ID="t3", FACTORY_AUTO_BIND="0")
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
                                "argv": ["codex", "resume", str(uuid.uuid4())]}})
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

    def fresh(name):
        path = home / name
        path.mkdir()
        run("git", "init", "-q", "-b", "main", cwd=path)
        run("git", "remote", "add", "origin", f"git@github.com:a-b/{name}.git", cwd=path)
        run("git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init", cwd=path)
        return path

    def at(**paths):
        sessions(**{addr: {"foreground": {"pid": os.getpid(), "cwd": str(path)}} for addr, path in paths.items()})

    (state / "factory.json").write_text('{"global": 64, "per_repo": 64}\n')
    auto = fresh("auto")
    at(t1=auto)
    d1 = run("agent-state", "run", "implement", "Implement #123", cwd=auto)
    first = feature("list", cwd=auto)
    assert len(first) == 1 and first[0]["runs"] == [d1]
    assert "issue #123" in first[0]["refs"] and first[0]["owner"] == "live" and first[0]["terminal"] == "t1"
    auto_id, auto_name = first[0]["id"], first[0]["name"]
    stack = home / "auto-stack"
    run("git", "worktree", "add", "-q", "-b", "feat/stack", str(stack), cwd=auto)
    at(t1=stack, t2=auto)
    d2 = run("agent-state", "run", "implement", "Continue stacked work", cwd=stack)
    reused = feature("list", cwd=auto)
    assert len(reused) == 1 and reused[0]["id"] == auto_id and set(reused[0]["runs"]) == {d1, d2}
    run("agent-state", "run", "implement", "Implement #123", cwd=auto, HC_TERMINAL_ID="t2",
        error=("already belongs", "recover"))
    assert len(feature("list", cwd=auto)) == 1
    at(t1=auto, t2=auto, t3=auto)
    unlinked = run("agent-state", "run", "implement", "Implement #123", cwd=auto,
                   HC_TERMINAL_ID="t3", FACTORY_AUTO_BIND="0")
    shown = feature("show", auto_name, cwd=auto)
    assert unlinked in shown["suggested_runs"] and unlinked not in shown["runs"]
    feature("link", auto_name, "run", unlinked, cwd=auto, HC_TERMINAL_ID="t1")
    feature("unlink", auto_name, "run", unlinked, cwd=auto, HC_TERMINAL_ID="t2", error="owner")
    feature("unlink", auto_name, "run", unlinked, cwd=auto, HC_TERMINAL_ID="t1")
    after = feature("show", auto_name, cwd=auto)
    assert unlinked not in after["runs"] and set(after["runs"]) == {d1, d2}
    assert unlinked in after["suggested_runs"]
    feature("rename", auto_name, "auto-feature", cwd=auto, HC_TERMINAL_ID="t2", error="owner")
    feature("rename", auto_name, "auto-feature", cwd=auto, HC_TERMINAL_ID="t1")
    assert feature("show", "auto-feature", cwd=auto)["name"] == "auto-feature"
    feature("rename", "auto-feature", "", cwd=auto, HC_TERMINAL_ID="t1", error=True)

    prs = fresh("prs")
    at(t1=prs, t2=prs)
    p1 = run("agent-state", "run", "cr", "#456", cwd=prs)
    p2 = run("agent-state", "run", "implement", "Follow up PR #789", cwd=prs, HC_TERMINAL_ID="t2")
    groups = feature("list", cwd=prs)
    assert len(groups) == 2
    by_run = {g["runs"][0]: g for g in groups}
    assert "pr #456" in by_run[p1]["refs"] and "pr #789" in by_run[p2]["refs"]
    run("agent-state", "run", "implement", "Fix #456 and #789", cwd=prs, error="ambiguous feature")
    run("agent-state", "run", "cr", "high 456", cwd=prs, HC_TERMINAL_ID="t2", error="already belongs")
    run("agent-state", "run", "implement", "Check " + "x" * 210 + " PR #789", cwd=prs, error="already belongs")
    feature("release", by_run[p2]["name"], cwd=prs, HC_TERMINAL_ID="t2")
    run("agent-state", "run", "implement", "Fix #789", cwd=prs, error="recover")
    feature("rename", by_run[p1]["name"], by_run[p2]["name"], cwd=prs, error="new feature name")

    epic = fresh("epic")
    at(t1=epic)
    e = run("agent-state", "run", "implement", "Ship epic #321", cwd=epic)
    epic_groups = feature("list", cwd=epic)
    assert len(epic_groups) == 1 and epic_groups[0]["runs"] == [e]
    assert "epic #321" in epic_groups[0]["refs"]

    desc = fresh("desc")
    at(t1=desc)
    c = run("agent-state", "run", "implement", "Add pagination to ledger exports", cwd=desc)
    desc_groups = feature("list", cwd=desc)
    assert len(desc_groups) == 1 and desc_groups[0]["runs"] == [c] and desc_groups[0]["owner"] == "live"

    vague = fresh("vague")
    at(t1=vague)
    run("agent-state", "run", "implement", "continue", cwd=vague)
    run("agent-state", "run", "implement", "Keep going.", cwd=vague)
    run("agent-state", "run", "implement", "Continue from last time", cwd=vague)
    run("agent-state", "run", "implement", "Continue where we left off", cwd=vague)
    run("agent-state", "run", "implement", "Pick up where we stopped", cwd=vague)
    run("agent-state", "run", "implement", "Fix issue #999", cwd=vague, FACTORY_AUTO_BIND="0")
    run("agent-state", "run", "implement", "Fix issue #999", cwd=vague, HC_AGENT_ROLE="worker")
    run("agent-state", "run", "implement", "Fix issue #999", cwd=vague, AGENT_RUN="1")
    run("agent-state", "run", "implement", "Fix issue #999", cwd=vague, HC_TERMINAL_ID="t2")
    assert feature("list", cwd=vague) == []

    race = fresh("race")
    at(t1=race, t2=race)
    procs = [subprocess.Popen(("agent-state", "run", "implement", "Implement #555"), cwd=race,
                              env={**env, "HC_TERMINAL_ID": addr}, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for addr in ("t1", "t2")]
    results = [(p.communicate(timeout=12), p.returncode) for p in procs]
    winners = [out.strip() for (out, err), rc in results if rc == 0]
    losers = [err for (out, err), rc in results if rc != 0]
    assert len(winners) == 1 and len(losers) == 1
    assert "already belongs" in losers[0] and "recover" in losers[0]
    raced = feature("list", cwd=race)
    assert len(raced) == 1 and raced[0]["runs"] == winners and "issue #555" in raced[0]["refs"]
    assert len(list((state / "a-b-race" / "runs").iterdir())) == 1
    print("ok   automatic first binding, worktree reuse, conflict recovery, suggestions and owner corrections")

    branch = fresh("branch")
    at(t1=branch, t2=branch)
    b1 = run("agent-state", "run", "implement", "Fix branch release+v2", cwd=branch)
    branch_groups = feature("list", cwd=branch)
    assert len(branch_groups) == 1 and branch_groups[0]["runs"] == [b1]
    assert "branch release+v2" in branch_groups[0]["refs"]
    run("agent-state", "run", "implement", "Change branch release+v2", cwd=branch, HC_TERMINAL_ID="t2",
        error=("already belongs", "recover"))
    branch_groups = feature("list", cwd=branch)
    assert len(branch_groups) == 1 and branch_groups[0]["runs"] == [b1]

    protection = fresh("protection")
    at(t1=protection, t2=protection)
    run("agent-state", "run", "implement", "Fix branch protection for #101", cwd=protection)
    run("agent-state", "run", "implement", "Update branch protection for #202", cwd=protection, HC_TERMINAL_ID="t2")
    assert {tuple(g["refs"]) for g in feature("list", cwd=protection)} == {("issue #101",), ("issue #202",)}

    transfer = fresh("transfer")
    at(t1=transfer, t2=transfer)
    t = run("agent-state", "run", "implement", "Implement #111", cwd=transfer)
    original = feature("list", cwd=transfer)[0]
    feature("link", original["name"], "issue", "45", cwd=transfer, HC_TERMINAL_ID="t1")
    run("agent-state", "set", t, "pr=42")
    run("agent-state", "set", t, "pr=43")
    run("agent-state", "set", t, "pr=44")
    moved = feature("show", original["name"], cwd=transfer)
    pr_refs = {f"pr #{n}" for n in (42, 43, 44)}
    pr_urls = {f"https://github.com/a-b/transfer/pull/{n}" for n in (42, 43, 44)}
    assert pr_refs <= set(moved["refs"]) and pr_urls <= set(moved["prs"])
    feature("bind", "other", cwd=transfer, HC_TERMINAL_ID="t2")
    feature("unlink", original["name"], "run", t, cwd=transfer, HC_TERMINAL_ID="t1")
    after_unlink = feature("show", original["name"], cwd=transfer)
    assert "issue #45" in after_unlink["refs"]
    assert pr_refs.isdisjoint(after_unlink["refs"]) and pr_urls.isdisjoint(after_unlink["prs"])
    feature("link", "other", "run", t, cwd=transfer, HC_TERMINAL_ID="t2")
    reassigned = feature("show", "other", cwd=transfer)
    assert t in reassigned["runs"]
    assert pr_refs <= set(reassigned["refs"]) and pr_urls <= set(reassigned["prs"])
    print("ok   branch conflict, vague continuation phrases and run PR history transfer")

    review = fresh("review")
    run("git", "checkout", "-q", "-b", "chore/unrelated", cwd=review)
    at(t1=review, t2=review, t3=review)
    url = "https://github.com/a-b/review/pull/41"
    first = run("agent-state", "run", "cr", "high " + url, cwd=review)
    run("agent-state", "set", first, "pr=" + url, "status=done")
    feature("release", "high " + url, cwd=review)
    second = run("agent-state", "run", "cr", "42", cwd=review, HC_TERMINAL_ID="t2")
    run("agent-state", "run", "cr", "41", cwd=review, HC_TERMINAL_ID="t2", error="already belongs")
    impl = run("agent-state", "run", "implement", "Implement checkout work", cwd=review, HC_TERMINAL_ID="t3")
    council = run("agent-state", "run", "council-review", "43", cwd=review)
    by_run = {g["runs"][0]: g for g in feature("list", cwd=review)}
    assert by_run[first]["owner"] == "offline" and by_run[first]["refs"] == ["pr #41"]
    assert by_run[second]["refs"] == ["pr #42"] and by_run[council]["refs"] == ["pr #43"]
    assert run("agent-state", "get", first, "branch") == "chore/unrelated"
    assert "branch chore/unrelated" in by_run[impl]["refs"]
    run("agent-state", "run", "cr", "review current diff", cwd=review, HC_TERMINAL_ID="t2", error="already belongs")
    run("agent-state", "run", "cr", "PR #44 branch chore/unrelated", cwd=review, HC_TERMINAL_ID="t2",
        error="already belongs")
    print("ok   PR reviews share a checkout without claiming its branch")
