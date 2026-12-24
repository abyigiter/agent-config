"""Route Factory assignments from one Herdr chat into repository-local queues."""
import argparse
import os
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import sys

import factory_dispatch
import factory_feature
import factory_queue as queue
from factory_state import board_snapshot, connect, live

HERE = Path(__file__).resolve().parent
BASE = Path(os.getenv("AGENT_STATE_DIR") or Path.home() / ".agents/repos").resolve()


def run(checkout, *argv):
    result = subprocess.run(argv, cwd=checkout, capture_output=True, text=True)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or "command failed").strip())
    return result.stdout.strip()


def checkouts(snap):
    if snap["repo"]:
        return [Path(snap["repo"])]
    # Interactive runs may predate the first queue job. Their managed trees live
    # under <main checkout>/.worktree/<branch>, even after the branch is removed.
    paths = set()
    for fields, _ in snap["runs"].values():
        path = Path(fields.get("worktree") or "")
        if path.is_absolute():
            paths.add(path.parent.parent if path.parent.name == ".worktree" else path)
    return sorted(paths)


def inventory(*, strict=False):
    if BASE.is_dir():
        for root in sorted(BASE.iterdir()):
            if not root.is_dir():
                continue
            try:
                snap = board_snapshot(root)
            except (ValueError, sqlite3.Error, OSError) as err:
                if strict:
                    raise ValueError(f"cannot read {root.name}. Give the checkout path") from err
                print(f"{root.name}: {err}", file=sys.stderr)
                continue
            yield root, snap, checkouts(snap)


def validate(path, expected=None):
    if not path.is_absolute() or not (path / ".git").exists():
        raise ValueError(f"not a git checkout: {path}")
    top = Path(run(path, "git", "rev-parse", "--show-toplevel")).resolve()
    if top != path.resolve():
        raise ValueError(f"checkout mismatch: {path}")
    root = BASE / run(top, HERE / "agent-state", "key")
    if expected and root != expected:
        raise ValueError(f"checkout {path} belongs to {root.name}, not {expected.name}")
    db = connect(root, readonly=True)
    unclaimed = True
    if db is not None:
        try:
            unclaimed = queue.check_checkout(db, top) is not None
        finally:
            db.close()
    if unclaimed and root.is_dir():
        # A direct workflow can establish the checkout before the first queue write.
        previous = checkouts(board_snapshot(root))
        if previous and not any((p / ".git").exists() and queue.common_dir(p) == queue.common_dir(top)
                                for p in previous):
            raise ValueError(f"{root.name} already has history in a different repository")
    return top, root


def resolve(repo):
    if "/" in repo or repo.startswith((".", "~")):
        return validate(Path(repo).expanduser().resolve())
    candidates = []
    for root, _, paths in inventory(strict=True):
        candidates.extend((root, p) for p in paths if root.name == repo or p.name == repo)
    if not candidates:
        raise ValueError(f"unknown repository or checkout: {repo}. Give the checkout path")
    if len(candidates) != 1:
        raise ValueError(f"ambiguous checkout {repo!r}. Give the checkout path")
    root, path = candidates[0]
    return validate(path, root)


def overview():
    for root, snap, paths in inventory():
        if not paths and not snap["jobs"]:
            continue
        paused = " [paused]" if snap["paused"] else ""
        print(f"{root.name}\t{', '.join(map(str, paths)) or '(no checkout)'}{paused}")
        for feature in snap.get("features", []):
            print(f"  feature {feature['name']}  {len(feature['inbox'])} pending  {', '.join(feature['refs'])}")
        for item, job in sorted(snap["jobs"].items(), reverse=True):
            detail = job.get("dependency_reason") or ""
            print(f"  {item}  {job['state']}  {job['task'][:80]}  {detail}".rstrip())


def main():
    parser = argparse.ArgumentParser(prog="agent-queue manager")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list").add_argument("repo", nargs="?")
    feature = sub.add_parser("feature")
    feature.add_argument("repo")
    feature.add_argument("args", nargs=argparse.REMAINDER)
    assign = sub.add_parser("assign")
    assign.add_argument("repo")
    assign.add_argument("task")
    assign.add_argument("flow", nargs=argparse.REMAINDER)
    for cmd in ("start", "answer"):
        action = sub.add_parser(cmd)
        action.add_argument("repo")
        action.add_argument("job")
        if cmd == "answer":
            action.add_argument("answer")
    args = parser.parse_args()
    # Never resolve a destination against a Git hook's inherited checkout.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "SRC"):
        os.environ.pop(key, None)
    os.environ["AGENT_STATE_DIR"] = str(BASE)
    if args.command == "list" and args.repo is None:
        return overview()
    checkout, root = resolve(args.repo)
    if args.command == "feature":
        os.chdir(checkout)
        return factory_feature.main(root, args.args, manager=True)
    if args.command == "list":
        if root.is_dir():
            queue.main(root, "list")
        return

    if any(os.getenv(k) for k in ("AGENT_STATE_RUN", "FACTORY_CLAIM", "FACTORY_HANDOFF_FILE", "HC_AGENT_ROLE")):
        raise ValueError("manager must run from the main chat, not a worker")
    parent = os.getenv("HC_AGENT_MAIN") or os.getenv("HC_TERMINAL_ID")
    if not live("terminal", parent, None):
        raise ValueError("manager launches need a live Herdr parent")

    if args.command == "assign":
        task = args.task
    else:
        jobs = board_snapshot(root)["jobs"] if root.is_dir() else {}
        if args.job not in jobs:
            raise ValueError(f"no such job {args.job} in {root.name}")
        task = jobs[args.job]["task"]
        if args.command == "start" and jobs[args.job]["state"] != "pending":
            raise ValueError(f"job {args.job} is {jobs[args.job]['state']}, not pending")
    if re.match(r"^[/\$](cr|code-review|review|council-review)(?:\s|$)", task.lstrip(), re.I):
        raise ValueError("run review commands directly in the target repository")

    if args.command == "assign":
        routed = factory_feature.route(root, checkout, task, args.flow)
        if routed:
            print(f"{root.name} feature {routed['feature']} inbox #{routed['id']} queued")
            return

    item = None

    def submit():
        nonlocal item
        cli = HERE / "agent-queue"
        if args.command == "answer":
            run(checkout, cli, "answer", args.job, args.answer)
        item = run(checkout, cli, "add", task, *args.flow) if args.command == "assign" else args.job
        print(f"{item} {root.name}", end=" ", flush=True)
        return item

    os.chdir(checkout)
    if Path(run(checkout, HERE / "agent-state", "root")) != root:
        raise ValueError("repository changed during assignment")
    try:
        factory_dispatch.main(root, "drain", submit=submit)
    except (ValueError, OSError) as err:
        if not item:
            raise
        print(f"deferred ({err}). Retry: agent-queue manager start {shlex.quote(str(checkout))} {shlex.quote(item)}")
        return
    snap = board_snapshot(root)
    job = snap["jobs"].get(item)
    if not job:
        print("removed")
    elif job["state"] == "pending":
        why = job.get("dependency_reason") or ("queue paused" if snap["paused"] else "dispatch requested")
        print(f"pending ({why})")
    else:
        print(job["state"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as err:
        sys.exit(f"agent-queue: {err}")
