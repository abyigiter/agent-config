"""Read-only attribution of CodeBurn session totals to unambiguous Factory helpers."""

from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import re
import subprocess

# This exact suffix is appended to each task by hc-agent, including on reuse.
REPORT = re.compile(r"(?m)^When you are done, write your complete final report to (.+?) \(overwrite it\)\.")
ROLE = re.compile(r"^(scout|planner|worker|reviewer|verifier|cr|steward)(?:[-\d_]|$)")


def assignment(path):
    """Reject a shared session rather than splitting its spend by elapsed time."""
    assignments = set()
    with path.open("rb") as stream:
        for line in stream:
            if b'"user"' not in line:
                continue
            row = json.loads(line)
            msg = row.get("message")
            if row.get("isMeta") or not isinstance(msg, dict) or msg.get("role") != "user":
                continue
            content = msg.get("content")
            if isinstance(content, list):
                content = "\n".join(c.get("text", "") for c in content if c.get("type") == "text")
            if not content or not content.strip():
                continue
            targets = REPORT.findall(content)
            if not targets:
                if content.startswith(("<system-reminder>", "<task-notification>")):
                    continue
                # Herdr wraps steering and correction messages in the helper's existing turn.
                if assignments and content.startswith(("<hc from=", "Your report ", "You stopped without writing your report.")):
                    continue
                return None
            for dest in targets:
                report = Path(dest)
                folder = report.parent
                if folder.parent.name == "steward" and folder.name.startswith("round-"):
                    assignments.add((str(folder.parent.parent), "steward"))
                else:
                    role = ROLE.match(report.name)
                    if not role or folder.parent.name != "runs":
                        return None
                    assignments.add((str(folder), role[1]))
    return next(iter(assignments)) if len(assignments) == 1 else None


def session_files(ids):
    pi = Path(os.environ.get("PI_CODING_AGENT_DIR", "~/.pi/agent")).expanduser()
    sources = {
        "pi": Path(os.environ.get("PI_CODING_AGENT_SESSION_DIR", pi / "sessions")).expanduser(),
        "claude": Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "projects",
    }
    files = defaultdict(list)
    for provider, folder in sources.items():
        for path in folder.rglob("*.jsonl"):
            key = (provider, path.stem[-36:])
            if key in ids and not path.is_symlink():
                files[key].append(path)
    return files


def spend(directories, start, end):
    try:
        output = subprocess.run(["codeburn", "sessions", "--from", start, "--to", end, "--format", "json"],
                                timeout=25, text=True, capture_output=True, check=True)
        rows = json.loads(output.stdout)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("invalid session list")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"error": "CodeBurn session data unavailable."}

    rows = [r for r in rows if r.get("provider") in ("pi", "claude") and isinstance(r.get("sessionId"), str)]
    keys = Counter((r["provider"], r["sessionId"]) for r in rows)
    files = session_files(keys)
    roles, models, workflows, merged, repos = (Counter() for _ in range(5))
    matched = set()
    sessions = 0
    for row in rows:
        key = row.get("provider"), row.get("sessionId")
        cost = row.get("cost")
        if keys[key] != 1 or len(files[key]) != 1 or type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
            continue
        try:
            link = assignment(files[key][0])
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if not link or link[0] not in directories:
            continue
        directory, role = link
        fields = directories[directory]
        names = row.get("models") or []
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            continue
        matched.add(directory)
        sessions += 1
        roles[role] += cost
        workflows[fields.get("workflow", "?")] += cost
        repos[Path(directory).parent.parent.name] += cost
        model = names[0] if len(names) == 1 else "Mixed models" if names else "Unknown"
        models[model] += cost
        if fields.get("pr_outcome") == "merged" and fields.get("pr"):
            merged[fields["pr"].lower().rstrip("/")] += cost

    return {"usd": sum(roles.values()) if sessions else None, "sessions": sessions, "matched": len(matched),
            "roles": dict(roles.most_common()), "models": dict(models.most_common()),
            "workflows": dict(workflows.most_common()), "repos": dict(repos.most_common()), "merged": len(merged),
            "per_merged": sum(merged.values()) / len(merged) if merged else None}
