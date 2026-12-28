"""A feature inbox belongs to one verified interactive Herdr session, never a queue runner."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import uuid


def exists(db):
    return db is not None and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='features'").fetchone()


def initialize(db):
    db.execute("""CREATE TABLE features(
        id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, checkout TEXT NOT NULL,
        owner TEXT UNIQUE, generation INTEGER NOT NULL, refs TEXT NOT NULL, prs TEXT NOT NULL, origin TEXT NOT NULL)""")
    db.execute("""CREATE TABLE feature_runs(
        dir TEXT PRIMARY KEY REFERENCES runs(dir), feature TEXT NOT NULL REFERENCES features(id))""")
    db.execute("""CREATE TABLE feature_inbox(
        id INTEGER PRIMARY KEY, feature TEXT NOT NULL REFERENCES features(id), task TEXT NOT NULL,
        received REAL NOT NULL, claimed INTEGER, completed REAL)""")


def hc(*args):
    out = subprocess.run(["hc", *args, "--json"], capture_output=True, text=True, timeout=2)
    if out.returncode:
        return None
    return json.loads(out.stdout)


def identity(info):
    pid = (info.get("foreground") or {}).get("pid")
    born = info.get("created_ms")
    if (info.get("state") == "live" and "parent" in info and not info["parent"]
            and info.get("address") and type(pid) is int and pid > 0 and type(born) is int and born > 0):
        return [info["address"], born, pid]


def resumed_thread(info):
    argv = (info.get("foreground") or {}).get("argv") or []
    if "resume" in argv:
        return next((a for a in argv if re.fullmatch(r"[\da-f-]{36}", a)), None)


def caller(info):
    app = (info.get("status") or {}).get("app")
    fg = info["foreground"]
    # Codex may launch commands via an app server outside the terminal's process tree.
    if app == "codex" and os.getenv("CODEX_THREAD_ID"):
        thread = os.environ["CODEX_THREAD_ID"]
        if resumed_thread(info) not in (None, thread):
            return None
        return thread
    if not app:
        return None
    pid = os.getppid()
    while pid > 1:
        if pid == fg["pid"]:
            return app
        pid = int(subprocess.check_output(["ps", "-p", str(pid), "-o", "ppid="], timeout=1))


def session(checkout, required=True):
    terminal = os.getenv("HC_TERMINAL_ID")
    if terminal and not any(os.getenv(k) for k in (
            "HC_AGENT_ROLE", "AGENT_RUN", "AGENT_RUN_PROVIDER", "FACTORY_CLAIM", "FACTORY_HANDOFF_FILE")):
        try:
            from factory_queue import common_dir
            info = hc("get", terminal) or {}
            owner = identity(info)
            cwd = (info.get("foreground") or {}).get("cwd") or info.get("cwd")
            if owner and owner[0] == terminal and cwd and common_dir(cwd) == checkout:
                token = caller(info)
                if token:
                    return json.dumps([*owner, token])
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    if required:
        raise ValueError("open a main Herdr chat in the feature checkout")


def owner_state(owner):
    if not owner:
        return "offline"
    addr, born, pid, token = json.loads(owner)
    try:
        info = hc("get", addr)
        if info is None:
            listing = hc("ls", "--all") or {}
            if isinstance(listing.get("terminals"), list) and not any(t["address"] == addr for t in listing["terminals"]):
                return "offline"
        elif info.get("address") == addr:
            created = info.get("created_ms")
            if info.get("state") == "finished" or (type(created) is int and created > 0 and created != born):
                return "offline"
            if identity(info) == [addr, born, pid]:
                if (info.get("status") or {}).get("app") == "codex":
                    thread = resumed_thread(info)
                    if not thread and os.getenv("HC_TERMINAL_ID") == addr:
                        thread = os.getenv("CODEX_THREAD_ID")
                    if not thread:
                        return "unknown"
                    if thread != token:
                        return "offline"
                return "live"
            if identity(info):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return "offline"
    except (KeyError, TypeError, AttributeError, ValueError, OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def origin_slug(checkout):
    result = subprocess.run(["git", "--git-dir", checkout, "remote", "get-url", "origin"],
                            capture_output=True, text=True)
    url = result.stdout.strip().rstrip("/").removesuffix(".git")
    match = re.fullmatch(r"(?:https://|ssh://git@|git@)([\w.-]+)[:/]([\w.-]+/[\w.-]+)", url, re.I)
    return f"{match[1]}/{match[2]}".lower() if match else ""


def reference(kind, value, origin):
    value = value.strip()
    if kind == "branch":
        if value in ("main", "master", "HEAD") or not value or re.search(r"\s", value):
            raise ValueError("expected a feature branch")
        return f"branch {value}"
    url = re.fullmatch(r"https://([\w.:-]+/[\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)/?(?:[?#]\S*)?", value)
    if url:
        if url[1].lower() != origin:
            raise ValueError("reference belongs to a different repository")
        value = url[2]
    if not re.fullmatch(r"#?[1-9][0-9]*", value):
        raise ValueError(f"invalid {kind} reference")
    return f"{kind} #{value.lstrip('#')}"


def run_prs(fields):
    return [pr for pr in (fields.get("pr"), fields.get("steward_first_pr"),
                          *json.loads(fields.get("feature_prs", "[]"))) if pr]


def run_refs(fields, repo):
    refs = json.loads(fields.get("feature_refs", "[]"))
    yield from refs
    branch = fields.get("branch")
    prs = run_prs(fields)
    # A targeted review can start on an unrelated checkout branch.
    pr_review = fields.get("workflow") in ("cr", "council-review") and (
        bool(prs) or any(ref.startswith("pr #") for ref in refs)
    )
    if not pr_review and branch and branch not in ("main", "master", "HEAD"):
        yield reference("branch", branch, repo)
    for pr in prs:
        yield reference("pr", pr, repo)


def pr_url(value):
    return re.split(r"[?#]", value.strip(), 1)[0].rstrip("/")


def pr_links(group):
    links = dict.fromkeys(group["prs"])
    missing = {ref.split("#")[1] for ref in group["refs"] if ref.startswith("pr #")}
    missing.difference_update(url.rsplit("/", 1)[1] for url in links)
    if group["origin"].startswith("github.com/"):
        for number in sorted(missing):
            links[f"https://{group['origin']}/pull/{number}"] = None
    return list(links)


def snapshot(db, runs):
    if not exists(db):
        return []
    groups = {row["id"]: dict(row, runs=[], inbox=[], refs=json.loads(row["refs"]), prs=json.loads(row["prs"]))
              for row in db.execute("SELECT * FROM features ORDER BY name")}
    for directory, fid in db.execute("SELECT dir,feature FROM feature_runs"):
        group = groups[fid]
        group["runs"].append(directory)
        for pr in run_prs(runs[directory][0]):
            if pr.startswith("https://"):
                group["prs"].append(pr_url(pr))
        for ref in run_refs(runs[directory][0], group["origin"]):
            if ref not in group["refs"]:
                group["refs"].append(ref)
    for row in db.execute("SELECT * FROM feature_inbox WHERE completed IS NULL ORDER BY id"):
        groups[row["feature"]]["inbox"].append(dict(row))
    for group in groups.values():
        group["runs"].sort(key=lambda d: runs[d][1], reverse=True)
    return list(groups.values())


def public(group, repo, board=False):
    state = owner_state(group["owner"])
    data = {k: group[k] for k in ("id", "name", "generation", "refs", "runs")}
    data["prs"] = pr_links(group)
    data.update(repo=repo, owner=state, pending=len(group["inbox"]),
                inbox=[i["task"][:160] for i in group["inbox"]] if board else group["inbox"])
    if state == "live":
        data["terminal"] = json.loads(group["owner"])[0]
    return data


def task_refs(task, origin, workflow=""):
    """Recognize local references without turning path fragments into issues."""
    refs = []
    for slug, path, number in re.findall(r"https://([\w.:-]+/[\w.-]+/[\w.-]+)/(pull|issues)/([1-9]\d*)\b", task):
        if slug.lower() == origin:
            refs.append(("pr" if path == "pull" else "issue") + " #" + number)
    for marker, word in re.findall(r"\bbranch([:=]?)\s+(\S+)", task, re.I):
        branch = word.strip("(),.;:`'\"")
        # An ordinary noun after “branch” is not a declaration (e.g. branch protection).
        if not marker and word[0] not in "`'\"" and not re.search(r"[/._+\d-]", branch):
            continue
        if branch not in ("main", "master", "HEAD") and re.fullmatch(r"[\w][\w.+/#-]*", branch):
            refs.append("branch " + branch)
    text = re.sub(r"\S*/\S+", " ", task)
    default = "pr" if workflow in ("cr", "council-review", "fix-pr-reviews", "fix-pr-comments") else "issue"
    for label, number, bare in re.findall(r"\b(pr|issue|epic)\s+#?([1-9]\d*)\b|(?<![^\s(,:`])#([1-9]\d*)\b", text, re.I):
        refs.append(f"{label.lower() or default} #{number or bare}")
    if default == "pr":
        target = re.fullmatch(r"(?:(?:low|medium|high|xhigh)\s+)?([1-9]\d*)(?:\s+(?:comment|nopush|resume))*",
                              task.strip(), re.I)
        if target:
            refs.append("pr #" + target[1])
    return list(dict.fromkeys(refs))


def branch_tokens(task):
    # Bare paths are evidence against known branches, never new branch declarations.
    tokens = [word for word in task.split() if "/" in word]
    tokens.extend(re.findall(r"\bbranch\s+(\w+)[.,;)]?\s*$", task, re.I))
    return {word.strip("(),.;:`'\"") for word in tokens}


def candidate(root, fields, task):
    """Probe Herdr before acquiring the cross-repository admission lock."""
    if os.getenv("FACTORY_AUTO_BIND") == "0":
        return
    from factory_queue import common_dir
    try:
        checkout = common_dir(".")
    except ValueError:
        return
    owner = session(checkout, required=False)
    if owner:
        from factory_manager import validate
        validate(Path(fields["worktree"]), root)
        origin = origin_slug(checkout)
        return checkout, owner, origin, task_refs(task, origin, fields["workflow"]), branch_tokens(task)


def validate_run(db, directory, fields):
    if not exists(db):
        return
    row = db.execute("SELECT feature FROM feature_runs WHERE dir=?", (directory,)).fetchone()
    if row:
        from factory_state import read_snapshot
        runs = read_snapshot(db)[0]
        groups = snapshot(db, runs)
        group = next(g for g in groups if g["id"] == row[0])
        check_refs(groups, row[0], fields, group["origin"])
        previous = runs[directory][0].get("pr")
        # Run history must follow a corrected link. Only explicit links belong to the feature.
        if previous and previous not in run_prs(fields):
            fields["feature_prs"] = json.dumps([*json.loads(fields.get("feature_prs", "[]")), previous])


def save_ref(db, fid, ref, value):
    refs, prs = map(json.loads, db.execute("SELECT refs,prs FROM features WHERE id=?", (fid,)).fetchone())
    if ref not in refs:
        refs.append(ref)
    if ref.startswith("pr #") and value.strip().startswith("https://"):
        url = pr_url(value)
        if url not in prs:
            prs.append(url)
    db.execute("UPDATE features SET refs=?,prs=? WHERE id=?", (json.dumps(refs), json.dumps(prs), fid))


def check_refs(groups, fid, fields, repo):
    refs = {r.split(" ", 1)[1] for r in run_refs(fields, repo)}
    other = matches([g for g in groups if g["id"] != fid], refs)
    if other:
        raise ValueError("run reference already belongs to " + other["name"])


def create_feature(db, name, checkout, owner, origin, refs):
    from factory_queue import bind_checkout
    bind_checkout(db)
    db.execute("UPDATE checkout SET path=? WHERE path=''", (str(Path(checkout).parent),))
    if not exists(db):
        initialize(db)
    fid = uuid.uuid4().hex
    db.execute("INSERT INTO features VALUES(?,?,?,?,1,?,'[]',?)",
               (fid, name, checkout, owner, json.dumps(refs), origin))
    return fid


def automatic(db, binding, fields):
    from factory_state import read_snapshot
    checkout, owner, origin, refs, branches = binding
    groups = snapshot(db, read_snapshot(db)[0])
    if any(g["checkout"] != checkout or g["origin"] != origin for g in groups):
        raise ValueError("feature checkout or origin has changed")
    current = next((g for g in groups if g["owner"] == owner), None)
    if refs:
        fields["feature_refs"] = json.dumps(refs)
    keys = {ref.split(" ", 1)[1] for ref in run_refs(fields, origin)}
    matched = matches(groups, keys | branches)
    if matched and matched is not current:
        raise ValueError(f"work already belongs to {matched['name']}. Use its chat or feature recover "
                         f"{matched['name']!r}. Set FACTORY_AUTO_BIND=0 for an independent run")
    if current:
        return current["id"]
    name = " ".join(fields["task"].split())[:80].strip()
    words = re.findall(r"\w+", name.lower())
    continuation = re.match(r"^(?:please )?(?:continue|resume|pick up|keep going|try again|do (?:it|that))\b",
                            " ".join(words))
    if not refs and (len(words) < 2 or continuation):
        return
    if not name or name.startswith("-"):
        return
    if any(g["name"] == name for g in groups):
        raise ValueError(f"feature {name!r} already exists. Use feature recover or choose a distinct task")
    return create_feature(db, name, checkout, owner, origin, [])


def matches(groups, refs):
    found = [g for g in groups if any(r.split(" ", 1)[1] in refs for r in g["refs"])]
    if len(found) > 1:
        names = ", ".join(g["name"] for g in found)
        raise ValueError(f"ambiguous feature references: {names}. Choose one feature chat or use feature recover")
    return found[0] if found else None


def enqueue(db, group, task):
    if not task.strip():
        raise ValueError("empty follow-up")
    item = db.execute("INSERT INTO feature_inbox(feature,task,received) VALUES(?,?,?)",
                      (group["id"], task, time.time())).lastrowid
    return dict(feature=group["name"], id=item, state="queued")


def route(root, checkout, task, flags):
    """A positive match goes to the inbox even if the owner's terminal has closed."""
    from factory_state import connect, read_snapshot
    from factory_queue import common_dir
    if not root.is_dir():
        return
    db = connect(root, readonly=True)
    if not exists(db):
        return
    db.close()
    db = connect(root)
    with db:
        db.execute("BEGIN IMMEDIATE")
        groups = snapshot(db, read_snapshot(db)[0])
        origin = origin_slug(common_dir(checkout))
        if any(g["origin"] != origin for g in groups):
            raise ValueError("feature checkout origin has changed")
        refs = {ref.split(" ", 1)[1] for ref in task_refs(task, origin)}
        group = matches(groups, refs | branch_tokens(task))
        if group:
            if group["checkout"] != common_dir(checkout):
                raise ValueError("feature belongs to a different checkout")
            if flags:
                raise ValueError("matched feature " + group["name"] + ". Send instructions to its inbox without queue flags")
            return enqueue(db, group, task)


def recovery(root, group, runs):
    from factory_state import check_directory
    history = []
    for directory in group["runs"]:
        fields = runs[directory][0]
        record = {k: fields[k] for k in ("task", "status", "step", "branch", "worktree", "pr", "pr_outcome",
                                          "budget_block", "steward", "steward_first_pr", "plan") if fields.get(k)}
        record["dir"] = directory
        if fields.get("feature_prs"):
            record["previous_prs"] = json.loads(fields["feature_prs"])
        check_directory(root, directory)
        if len(history) < 5:
            for name in ("decisions", "report"):
                path = Path(directory) / (name + ".md")
                if path.is_file() and not path.is_symlink():
                    with path.open(errors="replace") as stream:
                        value = stream.read(2401)
                        record[name] = value[:2400]
                        if len(value) > 2400:
                            record.setdefault("more", []).append(str(path))
        else:
            record["more"] = [str(Path(directory) / name) for name in ("decisions.md", "report.md")
                              if (Path(directory) / name).is_file()]
        history.append(record)
    return history


def suggested_runs(group, groups, runs):
    linked = {d for g in groups for d in g["runs"]}
    wanted = {ref.split(" ", 1)[1] for ref in group["refs"]}
    suggestions = []
    for directory, (fields, _) in runs.items():
        if directory in linked:
            continue
        try:
            refs = list(run_refs(fields, group["origin"]))
            refs.extend(task_refs(fields.get("task", ""), group["origin"], fields.get("workflow")))
        except ValueError:
            continue
        if wanted.intersection(ref.split(" ", 1)[1] for ref in refs):
            suggestions.append(directory)
    return sorted(suggestions, key=lambda d: runs[d][1], reverse=True)


def parse(argv):
    parser = argparse.ArgumentParser(prog="agent-queue feature")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for cmd in ("bind", "link", "unlink", "rename", "resolve", "send", "pull", "ack", "show", "recover", "rebind", "release"):
        p = sub.add_parser(cmd)
        if cmd == "pull":
            p.add_argument("name", nargs="?")
        elif cmd != "resolve":
            p.add_argument("name")
        if cmd == "bind":
            p.add_argument("--epic")
        if cmd == "rename":
            p.add_argument("new_name")
        if cmd in ("link", "unlink", "resolve"):
            p.add_argument("kind", choices=["run"] if cmd == "unlink" else ["epic", "issue", "pr", "branch", "run"])
            p.add_argument("value")
        if cmd == "send":
            p.add_argument("task")
        if cmd == "rebind":
            p.add_argument("generation", type=int)
        if cmd == "ack":
            p.add_argument("item", type=int)
    return parser.parse_args(argv)


def operation(db, root, checkout, a):
    from factory_state import read_snapshot
    runs = read_snapshot(db)[0]
    groups = snapshot(db, runs)
    groups = [g for g in groups if g["checkout"] == checkout]
    if a.cmd == "list":
        return [public(g, root.name) for g in groups]
    if a.cmd in ("link", "unlink", "resolve"):
        if a.kind == "run":
            directory = str(root / "runs" / a.value)
            if directory not in runs:
                raise ValueError("unknown run")
            from factory_state import check_directory
            check_directory(root, directory)
            other = next((g for g in groups if directory in g["runs"]), None)
        else:
            ref = reference(a.kind, a.value, origin_slug(checkout))
            other = matches(groups, {ref.split(" ", 1)[1]})
        if a.cmd == "resolve":
            if not other:
                raise ValueError("no linked feature")
            return public(other, root.name)

    group = next((g for g in groups if g["name"] == a.name), None)
    if a.cmd == "bind":
        if group or not a.name.strip():
            raise ValueError("choose a new feature name or recover the existing feature")
        origin = origin_slug(checkout)
        refs = [reference("epic", a.epic, origin)] if a.epic else []
        if refs and matches(groups, {refs[0].split()[1]}):
            raise ValueError("epic already linked")
        owner = session(checkout)
        if any(g["owner"] == owner for g in groups):
            raise ValueError("this session already owns a feature")
        create_feature(db, a.name, checkout, owner, origin, refs)
        group = next(g for g in snapshot(db, runs) if g["name"] == a.name)
        return public(group, root.name)

    if a.cmd == "pull" and not a.name:
        owner = session(checkout, required=False)
        group = next((g for g in groups if owner and g["owner"] == owner), None)
        if not group:
            return None
    if not group:
        raise ValueError("unknown feature in this checkout")
    fid = group["id"]
    if a.cmd == "send":
        return enqueue(db, group, a.task)
    if a.cmd == "rebind":
        if group["generation"] != a.generation or owner_state(group["owner"]) != "offline":
            raise ValueError("stale generation or previous owner not confirmed offline")
        owner = session(checkout)
        db.execute("UPDATE features SET owner=?,generation=generation+1 WHERE id=?", (owner, fid))
        group.update(owner=owner, generation=group["generation"] + 1)
    if a.cmd in ("show", "recover", "rebind"):
        data = public(group, root.name)
        data["suggested_runs"] = suggested_runs(group, groups, runs)
        data["completed"] = [dict(r) for r in db.execute(
            "SELECT id,completed FROM feature_inbox WHERE feature=? AND completed IS NOT NULL ORDER BY id DESC LIMIT 20",
            (fid,))]
        if a.cmd != "show":
            data["history"] = recovery(root, group, runs)
        return data

    if group["owner"] != session(checkout):
        raise ValueError("only the verified feature owner can do this")
    if a.cmd == "rename":
        name = a.new_name.strip()
        if not name or name.startswith("-") or any(g["name"] == name for g in groups):
            raise ValueError("choose a new feature name")
        db.execute("UPDATE features SET name=? WHERE id=?", (name, fid))
        return public(dict(group, name=name), root.name)
    if a.cmd == "unlink":
        if directory not in group["runs"]:
            raise ValueError("run does not belong to this feature")
        db.execute("DELETE FROM feature_runs WHERE dir=? AND feature=?", (directory, fid))
        return dict(feature=a.name, unlinked=directory)
    if a.cmd == "release":
        db.execute("UPDATE features SET owner=NULL,generation=generation+1 WHERE id=?", (fid,))
        return dict(feature=a.name, generation=group["generation"] + 1, owner="offline")
    if a.cmd == "link":
        if other and other["id"] != fid:
            raise ValueError("reference already belongs to " + other["name"])
        if a.kind == "run":
            if not other:
                check_refs(groups, fid, runs[directory][0], group["origin"])
                db.execute("INSERT INTO feature_runs VALUES(?,?)", (directory, fid))
        else:
            save_ref(db, fid, ref, a.value)
        return public(next(g for g in snapshot(db, runs) if g["id"] == fid), root.name)

    item = next(iter(group["inbox"]), None)
    if a.cmd == "pull":
        if item:
            db.execute("UPDATE feature_inbox SET claimed=? WHERE id=?", (group["generation"], item["id"]))
        return dict(feature=group["name"], pending=len(group["inbox"]), id=item and item["id"], task=item and item["task"])
    if not item or item["id"] != a.item or item["claimed"] != group["generation"]:
        raise ValueError("pull the oldest outstanding item in this session before acknowledging it")
    db.execute("UPDATE feature_inbox SET completed=? WHERE id=?", (time.time(), a.item))
    return dict(feature=a.name, completed=a.item, pending=len(group["inbox"]) - 1)


def main(root, argv, manager=False):
    from factory_state import connect
    from factory_queue import common_dir, check_checkout
    a = parse(argv)
    readonly = a.cmd in ("list", "resolve", "show", "recover")
    if manager and not readonly and a.cmd != "send":
        raise ValueError("use the feature chat for owner operations")
    if not readonly and (os.getenv("HC_AGENT_ROLE") or os.getenv("AGENT_RUN") or os.getenv("FACTORY_CLAIM")):
        raise ValueError("use a main chat, not a worker")
    db = connect(root, readonly=readonly or a.cmd != "bind")
    if not exists(db) and a.cmd != "bind":
        if a.cmd == "list":
            print("[]")
            return
        if a.cmd == "pull" and not a.name:
            return
        raise ValueError("no features in this checkout")
    if not readonly and a.cmd != "bind":
        db.close()
        db = connect(root)
    checkout = common_dir(".")
    if a.cmd == "bind":
        from factory_manager import validate
        validate(Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()), root)
    with db:
        db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
        check_checkout(db, ".")
        if not exists(db):
            initialize(db)
        result = operation(db, root, checkout, a)
    if result is not None:
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), sys.argv[2:])
    except (ValueError, OSError, sqlite3.Error) as err:
        sys.exit(f"agent-queue feature: {err}")
