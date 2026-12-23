#!/usr/bin/env bash
# Exercise real subprocesses, per-action locks and a disposable local remote.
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

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp).resolve()
    repo = base / "work"
    repo.mkdir()
    env = dict(os.environ, HOME=tmp, AGENT_STATE_DIR=str(base/"state"), GIT_CONFIG_GLOBAL=os.devnull,
               PATH=f"{tmp}:{Path.cwd()}/bin:{os.environ['PATH']}")
    env.pop("AGENT_STATE_RUN", None)
    gh = base / "gh"
    gh.write_text(r'''#!/usr/bin/env python3
import json, sys, time
from pathlib import Path

args = sys.argv[1:]
calls = Path.home() / "calls"
def mutate(name):
    with calls.open("a") as f:
        print(name, file=f)
    time.sleep(.05)

if args[:2] == ["pr","list"]:
    print(Path("pr.json").read_text() if Path("pr.json").exists() else "[]")
elif args[:2] == ["pr","view"]:
    print('{"comments":[]}')
elif args[:2] == ["pr","create"]:
    mutate("pr")
    print("https://github.com/o/r/pull/1")
elif args[:2] == ["run","view"]:
    if Path("switch-pr").exists():
        import subprocess
        subprocess.run(["agent-state","set",Path("switch-pr").read_text(),"pr=2"], check=True)
    print(json.dumps(dict(attempt=int(Path("attempt").read_text()), headSha="abc")))
elif args[:2] == ["run","rerun"]:
    mutate("rerun")
    sys.exit(1)  # the response never arrived
elif args[:2] == ["api","graphql"]:
    query = args[args.index("-f")+1]
    assert query.count("{") == query.count("}")
    if "unresolveReviewThread" in query:
        mutate("reopen")
        print('{"data":{"unresolveReviewThread":{"thread":{"id":"thread"}}}}')
    elif "resolveReviewThread" in query:
        mutate("resolve")
        if Path("reopened").exists():
            print('{"data":{"resolveReviewThread":{"thread":{"id":"thread","comments":{"nodes":[{"databaseId":15}]}}}}}')
        else:
            print('{"errors":[{"message":"lost reply"}]}')
    else:
        comments = [dict(databaseId=11,body="fix",viewerDidAuthor=False)]
        if Path("intervening").exists():
            comments.append(dict(databaseId=99,body="another request",viewerDidAuthor=False))
        if Path("posted").exists():
            comments.append(dict(databaseId=12,body=Path("posted").read_text(),viewerDidAuthor=True))
        if Path("reopened").exists():
            comments.append(dict(databaseId=13,body="new request",viewerDidAuthor=False))
        if Path("second").exists():
            comments.append(dict(databaseId=14,body=Path("second").read_text(),viewerDidAuthor=True))
        print(json.dumps(dict(data=dict(node=dict(isResolved=Path("resolved").exists(),root=dict(nodes=comments[:1]),
                                                  comments=dict(nodes=comments))))))
elif args[:3] == ["api","-X","POST"] and "issues/" in args[3]:
    mutate("comment")
    print('{"id":23}')
elif args[:3] == ["api","-X","POST"]:
    assert args[3] == "repos/o/r/pulls/1/comments/11/replies"
    mutate("reply")
    if Path("reopened").exists():
        Path("second").write_text(args[-1])
        print('{"id":14}')
        sys.exit(0)
    Path("posted").write_text(args[-1])
    sys.exit(1)
else:
    sys.exit(f"unexpected gh {args}")
''')
    gh.chmod(0o755)

    def run(*args, code=0):
        r = subprocess.run(args, cwd=repo, env=env, capture_output=True, text=True, timeout=15)
        assert r.returncode == code, (args, r.returncode, r.stdout, r.stderr)
        return r.stdout.strip()

    run("git","init","-q","-b","trunk")
    run("git","init","-q","--bare",str(base/"remote.git"))
    run("git","remote","add","origin",str(base/"remote.git"))
    directory = Path(run("agent-state","run","implement","ship"))
    run("git","symbolic-ref","refs/remotes/origin/HEAD","refs/remotes/origin/trunk")
    run("git","-c","user.name=test","-c","user.email=test@example.org","-c","commit.gpgsign=false",
        "commit","--allow-empty","-qm","fixture")
    sha = run("git","rev-parse","HEAD")
    root = directory.parent.parent
    body = base / "body"
    body.write_text("First draft")

    def ship(*args, code=0):
        return run("agent-state","ship",directory,*args,code=code)

    ship("push","trunk",sha,code=4)
    run("git","switch","-qc","feat/test")
    ship("push","feat/test",sha)
    assert run("agent-state","get",directory,"branch") == "feat/test"
    run("git","switch","-qc","feat/wrong")
    ship("push","feat/wrong",sha,code=4)
    run("git","switch","-q","feat/test")
    assert run("git","ls-remote","origin","refs/heads/feat/test").split()[0] == sha
    pr = ("pr","feat/test","main","Title",body)
    ship(*pr[:-1],base/"missing",code=4)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: ship(*pr),range(4)))
    assert len(set(results)) == 1
    assert json.loads(results[0])["url"] == run("agent-state","get",directory,"pr")
    assert "pr: https://github.com/o/r/pull/1" in (directory/"state.md").read_text()
    print("ok   concurrent PR creation has one receipt and updates the run")

    # Simulate losing the local confirmation transaction after GitHub accepted the PR.
    with sqlite3.connect(root/"factory.sqlite3") as db:
        db.execute("UPDATE actions SET state='reserved',result=NULL,pr=NULL WHERE op='pr'")
        db.execute("UPDATE runs SET fields=json_remove(fields, '$.pr') WHERE dir=?", (str(directory),))
    original = directory
    directory = Path(run("agent-state","run","implement","second attempt"))
    ship(*pr,code=4)
    url = json.loads(results[0])["url"]
    (repo/"pr.json").write_text(json.dumps([dict(url=url,headRefName="feat/test",baseRefName="main",
                                                headRefOid=sha,isCrossRepository=False,state="MERGED")]))
    ship(*pr)
    assert run("agent-state","get",directory,"pr") == url
    directory = original
    ship(*pr)
    assert run("agent-state","get",original,"pr") == url
    print("ok   an uncertain PR blocks until the merged PR confirms the original request")

    reply = ("reply","o/r","1","thread","11",body)
    body.write_text("   ")
    ship(*reply,code=4)
    body.write_bytes(b"invalid\0reply")
    ship(*reply,code=4)
    body.write_text("First reply")
    ship(*reply,code=4)
    body.write_text("Rewritten reply")
    assert json.loads(ship(*reply))["id"] == 12
    resolution = ("resolve","thread","11","12")
    (repo/"intervening").touch()
    ship(*resolution,code=4)
    assert "resolve" not in (base/"calls").read_text()
    (repo/"intervening").rename(repo/"archived")
    ship(*resolution,code=4)
    (repo/"resolved").touch()
    ship(*reply)
    ship(*resolution)
    (repo/"resolved").rename(repo/"reopened")
    ship(*resolution,code=4)
    assert json.loads(ship("reply","o/r","1","thread","13",body))["id"] == 14
    ship("resolve","thread","13","14",code=4)
    assert (base/"calls").read_text().splitlines()[-2:] == ["resolve","reopen"]
    print("ok   a reviewer comment racing resolution reopens the thread")
    ship("comment","o/r","1","B,A",body)
    ship("comment","o/r","1","A,B",body)
    ship("comment","o/r","1","B,C",body,code=4)
    ship("comment","o/r","1","A",body,code=4)
    print("ok   resuming with a partially overlapping reply batch cannot repost answers")
    print("ok   lost reply and resolve acknowledgements reconcile separately")

    (repo/"attempt").write_text("1")
    rerun = ("rerun","42","abc")
    ship(*rerun,code=4)
    ship(*rerun,code=4)
    (repo/"attempt").write_text("2")
    ship(*rerun)
    assert (base/"calls").read_text().splitlines() == ["pr","reply","resolve","reply","resolve","reopen","comment","rerun"]
    with sqlite3.connect(root/"factory.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM actions WHERE state='done'").fetchone()[0] == 7
        actions = db.execute("SELECT count(*) FROM actions").fetchone()[0]
    print("ok   missing proof blocks replay, a newer workflow attempt confirms it")

    run("agent-state","set",directory,"pr=1")
    revision = run("agent-state","get",directory,"steward_rev")
    ship("--expected-pr","9",revision,"push","feat/test",sha,code=4)
    (repo/"switch-pr").write_text(str(directory))
    calls = (base/"calls").read_text()
    ship("--expected-pr","1",revision,"rerun","123","abc",code=4)
    assert run("agent-state","get",directory,"pr") == "2"
    run("agent-state","set",directory,"pr=1")
    with sqlite3.connect(root/"factory.sqlite3") as db:
        db.execute("INSERT INTO budgets(dir,deadline) VALUES(?,1)", (str(directory),))
    ship("--expected-pr","1",revision,"push","feat/test",sha,code=4)
    assert run("agent-state","get",directory,"status") == "running"
    assert not run("agent-state","get",directory,"budget_block")
    assert (base/"calls").read_text() == calls
    with sqlite3.connect(root/"factory.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM actions").fetchone()[0] == actions
    print("ok   reassignment before or during a probe prevents stale shipping and reservations")
PY
