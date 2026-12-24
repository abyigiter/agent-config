"""Read-only GitHub snapshots and the last PR check before steward writes."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time


class Superseded(ValueError):
    pass


IDENTITY = "state,url,number,headRefName,headRefOid"
FIELDS = IDENTITY + ",statusCheckRollup,reviewDecision,mergeable,mergeStateStatus,isDraft"
FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}
PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([0-9]+)")
THREADS = """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){
  headRefOid reviewThreads(first:100){pageInfo{hasNextPage} nodes{
  id isResolved isOutdated comments(last:20){nodes{databaseId author{login} body path line url}}}}}}}"""


def gh(*args):
    return json.loads(subprocess.check_output(["gh", *args], timeout=20))


def view(pr, fields):
    if not (PR_URL.fullmatch(pr) or pr.isdecimal()):
        raise ValueError("Invalid PR reference")
    p = gh("pr", "view", pr, "--json", fields)
    match = PR_URL.fullmatch(p["url"])
    if (not match or match[3] != str(p["number"])
            or pr.lower() not in (p["url"].lower(), match[3])):
        raise ValueError("GitHub returned a different PR")
    return p


def head(p):
    return f'{p["url"]} {p["headRefName"]} {p["headRefOid"]}'


def require_head(pr, expected, *, previous=None, run_id=None, push=False):
    # Resolve by number in the shipping checkout, even when tracking a URL.
    url, branch, sha = expected.split()
    match = PR_URL.fullmatch(url)
    if not match or pr.lower() not in (url.lower(), match[3]):
        raise ValueError("Wrong PR for this round")
    fields = IDENTITY
    if push:
        fields += ",isCrossRepository"
    if run_id:
        fields += ",statusCheckRollup"
    for attempt in range(3):
        p = view(match[3], fields)
        if p["state"] != "OPEN":
            raise Superseded("PR closed")
        if head(p) == expected:
            break
        if head(p) != previous:
            raise Superseded("PR head changed")
        # The steward's own push may not be visible to the PR API yet.
        if attempt == 2:
            raise ValueError("GitHub has not confirmed the pushed head")
        time.sleep(1)
    if push and p.get("isCrossRepository") is not False:
        raise ValueError("steward pushes require a same-repository PR")
    if run_id:
        # A sibling workflow may already be pending from this same rerun batch.
        bad, _, _ = checks(p["statusCheckRollup"])
        run = url.rsplit("/pull/", 1)[0] + "/actions/runs/" + run_id
        if not any(re.match(re.escape(run) + r"(?:[/?#]|$)", c["url"]) for c in bad):
            raise Superseded("Workflow is no longer an actionable failing check")
    return url, branch, sha


def checks(rollup):
    bad, pending, unknown = [], 0, not rollup
    for c in rollup or []:
        if c.get("__typename") == "StatusContext":
            state = c.get("state")
            if state in ("PENDING", "EXPECTED"):
                pending += 1
            elif state in ("FAILURE", "ERROR"):
                bad.append({"name": c["context"], "url": c.get("targetUrl") or ""})
            elif state != "SUCCESS":
                unknown = True
        elif c.get("status") in ("IN_PROGRESS", "QUEUED", "PENDING", "REQUESTED", "WAITING"):
            pending += 1
        elif c.get("status") != "COMPLETED":
            unknown = True
        elif c.get("conclusion") in FAILED:
            bad.append({"name": c["name"], "url": c.get("detailsUrl") or ""})
        elif c.get("conclusion") not in ("SUCCESS", "NEUTRAL", "SKIPPED"):
            unknown = True
    return bad, pending, unknown


def readiness(p, ci, unresolved):
    if p.get("mergeable") == "CONFLICTING" or p.get("mergeStateStatus") == "DIRTY":
        return "conflicts"
    if p.get("reviewDecision") == "CHANGES_REQUESTED":
        return "changes_requested"
    if ci in ("failing", "pending"):
        return "checks_" + ci
    if p.get("isDraft"):
        return "draft"
    if unresolved:
        return "unresolved_threads"
    if p.get("reviewDecision") == "REVIEW_REQUIRED":
        return "review_required"
    if p.get("mergeStateStatus") in ("BLOCKED", "BEHIND"):
        return p["mergeStateStatus"].lower()
    if (ci == "passing" and unresolved == 0 and p.get("reviewDecision") == "APPROVED"
            and p.get("mergeable") == "MERGEABLE" and p.get("mergeStateStatus") == "CLEAN"
            and p.get("isDraft") is False):
        return "ready"
    return "unknown"


def snapshot(pr, me="", seen_path=None):
    p = view(pr, FIELDS)
    summary = {"head": p.get("headRefOid"), "state": p["state"].lower()}
    if p["state"] in ("MERGED", "CLOSED"):
        return {"summary": summary}
    if p["state"] != "OPEN":
        raise ValueError("Unknown PR state")
    if not p.get("headRefName") or not re.fullmatch("[0-9a-f]{40}", p.get("headRefOid") or ""):
        raise ValueError("PR is still open but its head is unavailable")
    owner, repo, number = PR_URL.fullmatch(p["url"]).groups()
    data = gh("api", "graphql", "-f", "query=" + THREADS, "-f", "o=" + owner,
              "-f", "r=" + repo, "-F", "n=" + number)
    pull = data["data"]["repository"]["pullRequest"]
    if data.get("errors") or pull.get("headRefOid") != p["headRefOid"]:
        raise ValueError("Could not confirm review threads for this head")
    connection = pull["reviewThreads"]
    unresolved = [t for t in connection["nodes"] if not t["isResolved"]]
    count = len(unresolved) if connection.get("pageInfo", {}).get("hasNextPage") is False else None
    seen = set(Path(seen_path).read_text().splitlines()) if seen_path else set()
    threads = []
    for t in unresolved:
        cs = t["comments"]["nodes"]
        if t.get("isOutdated") or not cs or (cs[-1]["author"] or {}).get("login") == me:
            continue
        key = f'{t["id"]}:{cs[-1]["databaseId"]}'
        if key not in seen:
            threads.append({"key": key, "thread": t["id"], "comments": cs})
    bad, pending, unknown = checks(p.get("statusCheckRollup"))
    ci = "failing" if bad else "pending" if pending else "unknown" if unknown else "passing"
    summary.update(state=readiness(p, ci, count), checks=ci, failed=len(bad), pending=pending,
                   review=p.get("reviewDecision") or "UNKNOWN", unresolved=count)
    return {"summary": summary, "head": head(p), "branch": p["headRefName"], "repo": owner + "/" + repo,
            "number": number, "bad": [] if pending or unknown else bad, "threads": threads}


if __name__ == "__main__":
    try:
        if sys.argv[1] == "guard":
            require_head(*sys.argv[2:])
        else:
            print(json.dumps(snapshot(*sys.argv[2:])))
    except Superseded as err:
        print(err, file=sys.stderr)
        sys.exit(5)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as err:
        sys.exit(f"GitHub check failed: {err}")
