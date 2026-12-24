"""Exercise the scorecard with an isolated event history and synthetic CodeBurn sessions."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

bin_dir = Path(__file__).resolve().parent.parent / "bin"
sys.path.insert(0, str(bin_dir))
from factory_state import connect, event


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    base = home / "state"
    root = base / "project"
    folder = root / "runs/task"
    folder.mkdir(parents=True)
    env = dict(os.environ, HOME=str(home), AGENT_STATE_DIR=str(base), PATH=f"{home}:{os.environ['PATH']}",
               PI_CODING_AGENT_DIR=str(home / "pi"), PI_CODING_AGENT_SESSION_DIR=str(home / "pi/sessions"),
               CLAUDE_CONFIG_DIR=str(home / "claude"))

    def stats(*args):
        return json.loads(subprocess.check_output([bin_dir / "agent-stats", "--json", *args], env=env))

    now = dt.datetime.now().astimezone()
    fields = dict(workflow="implement", status="done", created=now.isoformat(),
                  pr="https://github.com/example/repo/pull/9", pr_outcome="merged")
    db = connect(root)
    db.execute("INSERT INTO runs VALUES(?,?,?)", (str(folder), json.dumps(fields), now.timestamp()))

    def add(seconds, kind, **changes):
        event(db, kind, str(folder), "item", changes=changes)
        db.execute("UPDATE events SET at=? WHERE id=last_insert_rowid()", (now.timestamp() - seconds,))

    add(990, "queue.added")
    add(900, "run.created", status="running")
    add(900, "queue.bound")
    add(880, "run.updated", review_result="BLOCK")
    add(870, "run.updated", status="blocked")
    add(690, "run.updated", status="running")
    add(620, "run.updated", review_result="OK")
    add(600, "run.updated", status="done")
    add(0, "run.updated", steward="done", pr_outcome="merged")
    db.close()
    legacy = base / "old/runs/imported"
    legacy.mkdir(parents=True)
    (legacy / "state.md").write_text(f"workflow: cr\nstatus: done\ncreated: {now.isoformat()}\n")
    data = stats()
    assert data["summary"]["timed"] == 1 and data["workflows"]["cr"]["active"] is None
    assert not (legacy.parent.parent / "factory.sqlite3").exists()
    assert data["summary"]["reviewed"] == 1 and not data["summary"]["accepted"]
    assert stats("--run", folder)["run"]["time"] == {"active": 120, "waiting": 180, "queue": 90}
    print("ok   queue time, blocked waits and post-ship monitoring stay separate, legacy time stays unknown")

    sessions = []

    def session(provider, *messages):
        sid = str(uuid.uuid4())
        path = home / ("pi/sessions" if provider == "pi" else "claude/projects") / (sid + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"message": {"role": "user", "content": text}}) + "\n" for text in messages))
        sessions.append(dict(provider=provider, sessionId=sid, cost=2.5, models=["test"]))

    def prompt(name):
        return f"When you are done, write your complete final report to {folder}/{name}-out.md (overwrite it)."

    session("pi", prompt("worker"), '<hc from="t1">Check once more</hc>', prompt("worker-r2"))
    session("claude", [{"type": "text", "text": prompt("reviewer")}])
    session("pi", prompt("worker"), prompt("planner"))
    session("pi", prompt("worker"), "An unrelated task")
    session("claude", prompt("scout"))
    sessions.append(sessions[-1])
    sessions.append(dict(provider="pi", sessionId=[], cost=1))
    cli = home / "codeburn"
    cli.write_text("#!/bin/sh\ncat \"$HOME/sessions.json\"\n")
    cli.chmod(0o755)
    (home / "sessions.json").write_text(json.dumps(sessions))
    spend = stats("--spend")["spend"]
    assert spend["usd"] == 5 and spend["sessions"] == 2 and spend["matched"] == 1
    assert spend["roles"] == {"worker": 2.5, "reviewer": 2.5} and spend["per_merged"] == 5
    assert stats("--repo", "old", "--spend")["spend"]["usd"] is None
    (home / "sessions.json").write_text("invalid")
    assert "error" in stats("--spend")["spend"]
    print("ok   match only unambiguous sessions once, never fill unobserved spend with zero")

    def outcome(name, *, repo="project", workflow="debug", age=0, status="done",
                reviews=(), retries=None, report=None, imported=False, **metrics):
        directory = base / repo / "runs" / name
        directory.mkdir(parents=True)
        created = now - dt.timedelta(days=age)
        record = dict(workflow=workflow, created=created.isoformat(), status=status, task="PRIVATE", **metrics)
        db = connect(directory.parent.parent)
        d = str(directory)
        db.execute("INSERT INTO runs VALUES(?,?,?)", (d, json.dumps(record), now.timestamp()))
        event(db, "run.imported" if imported else "run.created", d, changes={"status": "running"})
        for verdict in reviews:
            event(db, "run.updated", d, changes={"review_result": verdict})
        if retries is not None:
            db.execute("INSERT INTO budgets(dir,retries) VALUES(?,?)", (d, retries))
        db.close()
        if report:
            (directory / "worker-out.md").write_text(report)

    scope = ("--repo", "project", "--hints", "debug")
    assert stats("--repo", "missing", "--hints", "debug")["runs"] == 0
    assert not (base / "missing").exists()
    assert not stats("--repo", "old", "--hints", "cr")["hints"]
    assert not (legacy.parent.parent / "factory.sqlite3").exists()
    broken = base / "broken"
    broken.mkdir()
    (broken / "factory.sqlite3").write_bytes(b"unreadable synthetic history")
    unknown = stats("--repo", "broken", "--hints", "debug")
    assert unknown["runs"] is None and unknown["error"] and not unknown["hints"]
    bad = dict(reviews=("BLOCK", "AC_FAIL", "AC_FAIL", "OK"), retries=3, replan="1",
               worker_flash_secs="14", report="PRIVATE fleet_capacity_exhausted")
    outcome("one", **bad)
    outcome("other-repo", repo="other", **bad)
    outcome("other-workflow", workflow="implement", **bad)
    outcome("old", age=10, **bad)
    outcome("active", status="running", **bad)
    outcome("imported", imported=True, review_result="BLOCK", **bad)
    data = stats(*scope)
    assert data["runs"] == 1 and not data["hints"]
    assert data["evidence"]["AC_FAIL"] == {"hits": 1, "observed": 1}
    print("ok   isolated signals stay quiet across repositories, workflows, time windows and incomplete history")

    outcome("two", status="failed", reviews=bad["reviews"], retries=2, replan="1", worker_flash_secs="17")
    outcome("unknown", review_result="BLOCK")
    outcome("clean", reviews=("OK", "BLOCK"), retries=1, worker_secs="7", report="Implemented a rate limit for signups.")
    data = stats(*scope)
    assert data["runs"] == 4 and data["min_runs"] == 2 and data["min_fraction"] == 0.5
    assert data["evidence"]["replan"] == {"hits": 2, "observed": 4}
    for signal in ("first BLOCK", "AC_FAIL", "capacity", "2+ worker retries"):
        assert data["evidence"][signal] == {"hits": 2, "observed": 3}
    assert len(data["hints"]) == 3 and all(h["suggestion"] for h in data["hints"])
    text = subprocess.check_output([bin_dir / "agent-stats", *scope], env=env, text=True)
    assert "PRIVATE" not in text + json.dumps(data) and "2/3" in text and "Threshold" in text
    for i in range(2):
        outcome(f"pass-{i}", reviews=("OK",), retries=0, worker_secs="12", report="Handled 429 Too Many Requests.")
    assert not stats(*scope)["hints"]
    outcome("ambiguous", reviews=("AC_FAIL",))
    evidence = stats(*scope)["evidence"]
    assert evidence["first BLOCK"] == {"hits": 2, "observed": 5}
    assert evidence["capacity"] == {"hits": 2, "observed": 5}
    print("ok   advisory evidence counts distinct observed runs, caps hints and suppresses weak patterns")
