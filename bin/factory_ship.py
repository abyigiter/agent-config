"""Record shipping intent before dispatch. A missing acknowledgement is never permission to replay."""
from contextlib import ExitStack
import fcntl
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

from factory_pr import FAILED, Superseded, require_head
from factory_state import (Blocked, budget_main, check_directory, check_pr, connect, event,
                           pr_lock, project, read_run, update_run)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def graphql(query, thread):
    response = json.loads(output("gh", "api", "graphql", "-f", "query=" + query, "-f", "t=" + thread))
    if response.get("errors"):
        raise ValueError("GitHub could not confirm the thread operation")
    return response["data"]


def prepare(op, args):
    if op == "push":
        branch, sha = args
        target = [branch, sha]
    elif op == "pr":
        branch, base, title, body_file = args
        target = [branch, base, output("git", "rev-parse", "HEAD")]
    elif op == "reply":
        repo, number, thread, comment, body_file = args
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not number.isdecimal() or not comment.isdecimal():
            raise ValueError("invalid reply target")
        return [repo.lower(), number, thread, comment]
    elif op == "comment":
        repo, number, ids, _ = args
        sources = sorted({value.strip() for value in ids.split(",")})
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not number.isdecimal() or not sources[0]:
            raise ValueError("invalid comment target")
        return [repo.lower(), str(int(number)), sources]
    elif op == "resolve":
        thread, comment, expected = args
        if not comment.isdecimal() or not expected.isdecimal():
            raise ValueError("missing triggering comment")
        return [thread, comment, expected]
    elif op == "rerun":
        run_id, sha = args
        if not run_id.isdecimal():
            raise ValueError("invalid workflow run ID")
        return [run_id, sha]
    else:
        raise ValueError(f"unknown ship operation {op}")
    if not branch or output("git", "branch", "--show-current") != branch:
        raise ValueError("shipping requires the checked-out feature branch")
    return target


def default_branches():
    branches = {"main", "master"}
    ref = subprocess.run(["git", "symbolic-ref", "-q", "refs/remotes/origin/HEAD"],
                         capture_output=True, text=True, check=False)
    if ref.returncode == 0:
        branches.add(ref.stdout.strip().removeprefix("refs/remotes/origin/"))
    for line in output("git", "ls-remote", "--symref", "origin", "HEAD").splitlines():
        if line.startswith("ref: refs/heads/"):
            branches.add(line.split()[1].removeprefix("refs/heads/"))
    return branches


def probe(op, args, key, request, steward=False):
    """Return a verified receipt or None. Failed lookups must abort before any mutation."""
    if op == "push":
        branch, sha = args
        ref = "refs/heads/" + branch
        if output("git", "ls-remote", "--heads", "origin", ref) == f"{sha}\t{ref}":
            return {"branch": branch, "sha": sha}
        if output("git", "rev-parse", "HEAD") != sha:
            raise ValueError("push SHA differs from HEAD")
    elif op == "pr":
        head, base, _, _ = args
        sha = request["sha"]
        prs = json.loads(output("gh", "pr", "list", "--state", "all", "--head", head, "--base", base,
                                "--json", "url,headRefName,baseRefName,headRefOid,isCrossRepository,state"))
        matches = [p for p in prs if p["headRefName"] == head and p["baseRefName"] == base
                   and not p["isCrossRepository"] and (p["state"] == "OPEN" or p["headRefOid"] == sha)]
        if matches:
            pr, = matches
            if pr["headRefOid"] != sha:
                raise ValueError("PR head differs from the intended commit")
            return {"url": pr["url"]}
        ref = "refs/heads/" + head
        if output("git", "ls-remote", "--heads", "origin", ref) != f"{sha}\t{ref}":
            raise ValueError("push the intended commit before opening a PR")
    elif op == "comment":
        repo, number, _, _ = args
        marker = request["marker"] = f"<!-- agent-ship:{key} -->"
        comments = json.loads(output("gh", "pr", "view", number, "--repo", repo, "--json", "comments"))
        if any(c["viewerDidAuthor"] and marker in c["body"] for c in comments["comments"]):
            return {"marker": marker}
    elif op == "rerun":
        run_id, sha = args
        fields = "attempt,headSha,status,conclusion" if steward else "attempt,headSha"
        run = json.loads(output("gh", "run", "view", run_id, "--json", fields))
        if run["headSha"] != sha or type(run["attempt"]) is not int or run["attempt"] < 1:
            raise ValueError("workflow head or attempt mismatch")
        if run["attempt"] > request.setdefault("attempt", run["attempt"]):
            return {"attempt": run["attempt"]}
        if steward and (run["status"] != "completed" or str(run["conclusion"]).upper() not in FAILED):
            raise Superseded("Workflow is no longer failing")
    else:
        thread = args[0] if op == "resolve" else args[2]
        node = graphql("query($t:ID!){node(id:$t){... on PullRequestReviewThread{isResolved "
                       "root:comments(first:1){nodes{databaseId}} "
                       "comments(last:100){nodes{databaseId body viewerDidAuthor}}}}}", thread)["node"]
        comment = args[1] if op == "resolve" else args[3]
        marker = request["marker"] = f"<!-- agent-ship:{thread}:{comment} -->"
        comments = node["comments"]["nodes"]
        latest = comments[-1]
        if op == "reply":
            for c in comments:
                if c["viewerDidAuthor"] and marker in c["body"]:
                    return {"id": c["databaseId"]}
            if node["isResolved"] or str(latest["databaseId"]) != comment:
                raise ValueError("review thread has changed")
            # The REST endpoint accepts only the top-level ID, even for follow-ups.
            request["root"] = int(node["root"]["nodes"][0]["databaseId"])
        else:
            if str(latest["databaseId"]) != args[2] or not latest["viewerDidAuthor"]:
                raise ValueError("review thread has changed since the reply")
            if comment != args[2] and (marker not in latest["body"] or len(comments) < 2
                                      or str(comments[-2]["databaseId"]) != comment):
                raise ValueError("reply no longer follows the reviewed comment")
            if node["isResolved"]:
                return {"thread": thread}


def guard_steward(op, args, expected, head, fields):
    if not head:
        raise ValueError("missing steward head")
    if op == "push":
        repo = head.split()[0].split("/pull/")[0].removeprefix("https://github.com/").lower()
        remote = output("git", "remote", "get-url", "--push", "--all", "origin").lower().removesuffix(".git")
        if remote not in ("git@github.com:" + repo, "https://github.com/" + repo, "ssh://git@github.com/" + repo):
            raise ValueError("origin push destination differs from the PR repository")
    previous = None
    if op in ("reply", "resolve") and fields.get("steward_post_head") == head:
        previous = fields.get("steward_post_base")
    url, branch, sha = require_head(expected, head, previous=previous, push=op == "push",
                                    run_id=args[0] if op == "rerun" else None)
    if ((op == "push" and args[0] != branch) or (op == "rerun" and args[1] != sha)
            or (op == "reply" and url != f"https://github.com/{args[0]}/pull/{args[1]}")):
        raise ValueError("shipping target differs from the PR")


def dispatch(op, args, request, body):
    if op == "push":
        branch, sha = args
        output("git", "push", "origin", f"{sha}:refs/heads/{branch}")
        output("git", "branch", "--set-upstream-to=origin/" + branch, branch)
        return {"branch": branch, "sha": sha}
    if op == "pr":
        head, base, title, _ = args
        url = subprocess.check_output(["gh", "pr", "create", "--head", head, "--base", base, "--title",
                                       title, "--body-file", "-"], input=body, text=True).strip()
        if not re.fullmatch(r"https://[^/\s]+/[^/\s]+/[^/\s]+/pull/\d+", url):
            raise ValueError("PR creation returned no valid URL")
        return {"url": url}
    if op in ("reply", "comment"):
        repo, number = args[:2]
        body = body + "\n\n" + request["marker"]
        path = f"pulls/{number}/comments/{request['root']}/replies" if op == "reply" else f"issues/{number}/comments"
        posted = output("gh", "api", "-X", "POST", f"repos/{repo}/{path}", "-f", "body=" + body)
        return {"id": json.loads(posted)["id"]}
    if op == "resolve":
        data = graphql("mutation($t:ID!){resolveReviewThread(input:{threadId:$t})"
                       "{thread{id comments(last:1){nodes{databaseId}}}}}", args[0])
        thread = data["resolveReviewThread"]["thread"]
        if thread["id"] != args[0]:
            raise ValueError("unexpected resolved thread")
        # GitHub has no conditional resolve. Reopen if a comment raced the mutation.
        if str(thread["comments"]["nodes"][-1]["databaseId"]) != args[2]:
            graphql("mutation($t:ID!){unresolveReviewThread(input:{threadId:$t}){thread{id}}}", args[0])
            raise ValueError("new comment during resolution, inspect the reopened thread")
        return {"thread": args[0]}
    output("gh", "run", "rerun", args[0], "--failed")
    return {"attempt": request["attempt"] + 1}


def ship(root, directory, op, *args):
    check_directory(root, directory)
    expected = revision = head = None
    if op == "--expected-pr":
        expected, revision, op, *args = args
        if op == "--expected-head":
            head, op, *args = args
        if not expected:
            raise ValueError("missing expected PR")
    if Path(output(str(Path(__file__).with_name("agent-state")), "root")).resolve() != root.resolve():
        raise ValueError("checkout does not match the shipping run")
    budget_main(root, directory, "check", expected, revision)
    db = connect(root)
    fields, _ = read_run(db, directory)
    check_pr(fields, expected, revision)
    identity = prepare(op, args)
    if op in ("pr", "push"):
        protected = default_branches()
        if args[0] in protected:
            raise ValueError("cannot ship from the default branch")
    if op in ("pr", "push") and fields.get("branch") != args[0]:
        with db:
            db.execute("BEGIN IMMEDIATE")
            fields, _ = read_run(db, directory)
            check_pr(fields, expected, revision)
            current = fields.get("branch")
            if current not in (None, "", args[0]) and current not in protected:
                raise ValueError("branch does not match the shipping run")
            update_run(db, directory, {"branch": args[0]})
        project(db, root, directory)
    target = json.dumps(identity)
    key = hashlib.sha256(f"{root.name}:{op}:{target}".encode()).hexdigest()
    locks = root / ".ship"
    locks.mkdir(exist_ok=True)
    with (locks / key).open("a") as lock, ExitStack() as guards:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        prior = db.execute("SELECT * FROM actions WHERE key=?", (key,)).fetchone()
        if prior and prior["state"] == "done" and op != "resolve":
            if op == "pr":
                with pr_lock(directory), db:
                    db.execute("BEGIN IMMEDIATE")
                    check_pr(read_run(db, directory)[0], expected, revision)
                    update_run(db, directory, {"pr": prior["pr"]})
                project(db, root, directory)
            elif expected is not None:
                check_pr(read_run(db, directory)[0], expected, revision)
            return json.loads(prior["result"])
        request = json.loads(prior["request"]) if prior else {"dir": directory, "args": args}
        if op == "pr":
            request["sha"] = identity[2]
        result = probe(op, args, key, request, steward=head is not None)
        if prior and result is None:
            raise ValueError(f"cannot confirm earlier {op}, inspect before retrying")
        body = None
        if result is None and op in ("pr", "reply", "comment"):
            body = Path(args[-1]).read_text().strip()
            if not body or "\0" in body:
                raise ValueError("empty or invalid body file")
        if expected is not None or op == "pr":
            guards.enter_context(pr_lock(directory))
            fields, _ = read_run(db, directory)
            check_pr(fields, expected, revision)
        # Probe first. A workflow's own headSha stays unchanged across PR pushes.
        # Reject stale work before reserving an action that was never dispatched.
        if expected is not None and result is None:
            guard_steward(op, args, expected, head, fields)
        if not prior:
            with db:
                db.execute("BEGIN IMMEDIATE")
                if op == "comment":
                    # Different batches have different locks. Claim their source IDs atomically.
                    for saved, in db.execute("SELECT target FROM actions WHERE op='comment'"):
                        batch = json.loads(saved)
                        if batch[:2] == identity[:2] and not set(batch[2]).isdisjoint(identity[2]):
                            raise ValueError("overlapping reply batch, include only unanswered sources")
                db.execute("INSERT INTO actions VALUES(?,?,?,?,?,'reserved',NULL,NULL,?)",
                           (key, root.name, op, target, json.dumps(request), time.time()))
                event(db, "ship.reserved", directory, op=op, key=key)
        if result is None:
            # SQLite may have waited on another writer. Never hold it during a GitHub lookup.
            if expected is not None:
                try:
                    guard_steward(op, args, expected, head, fields)
                except BaseException:
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        db.execute("DELETE FROM actions WHERE key=? AND state='reserved'", (key,))
                        event(db, "ship.released", directory, op=op, key=key)
                    raise
            result = dispatch(op, args, request, body)
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE actions SET state='done', result=?, pr=?, updated=? WHERE key=?",
                       (json.dumps(result), result.get("url"), time.time(), key))
            if op == "pr":
                update_run(db, directory, {"pr": result["url"]})
            event(db, "ship.confirmed", directory, op=op, key=key)
        if op == "pr":
            project(db, root, directory)
        return result


if __name__ == "__main__":
    try:
        print(json.dumps(ship(Path(sys.argv[1]), *sys.argv[2:])))
    except Superseded as err:
        print(f"agent-ship: {err}", file=sys.stderr)
        sys.exit(5)
    except (Blocked, OSError, ValueError, KeyError, IndexError, TypeError, sqlite3.Error, subprocess.SubprocessError) as err:
        reason = f"{err.cmd[0]} exited {err.returncode}" if isinstance(err, subprocess.CalledProcessError) else err
        print(f"agent-ship: blocked: {reason}", file=sys.stderr)
        sys.exit(4)
