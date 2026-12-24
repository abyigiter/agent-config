"""Local, advisory backend health for role-agent. Never persist backend output."""
import fcntl
import os
from pathlib import Path
import re
import stat
import sys
import time

from factory_state import quota_exhausted

BACKENDS = ("codex", "agy", "cursor", "pi")
LIMIT = 64
COOLDOWN = 300
ROW = re.compile(r"([0-9]{1,12}) ([a-z][a-z0-9_-]{0,31}) (codex|agy|cursor|pi) (ok|other|capacity|unavailable)")
HTTP_STATUS = rb"\b(?:http(?:/\d(?:\.\d)?)?|status(?: code)?)[:= ]+"
CAPACITY = re.compile(HTTP_STATUS + rb"429\b|too many requests|capacity[_ ]exhausted|at capacity|(?<!-)rate[_ -]?limit|"
                      rb"quota (?:exceeded|exhausted)|usage limit|resource_exhausted|overloaded", re.I)
UNAVAILABLE = re.compile(HTTP_STATUS + rb"50[234]\b|bad gateway|(?:service|temporarily|provider|model)[_ ]unavailable|"
                         rb"\b(?:request|connection|connect|read|gateway|network|upstream) (?:timed out|timeout)\b|"
                         rb"connection (?:refused|reset)|ECONNREFUSED|ENOTFOUND", re.I)


def diagnostic():
    # Forward progress as it arrives. Only inspect the end of a failed CLI's diagnostics.
    tail = b""
    while chunk := sys.stdin.buffer.read1(8192):
        sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()
        tail = (tail + chunk)[-4096:]
    lines = b"\n".join(tail.splitlines()[-5:])
    if CAPACITY.search(lines):
        return 2
    if UNAVAILABLE.search(lines):
        return 3
    return 0


def custom_model(backend):
    return ((backend == "codex" and os.environ.get("ROLE_AGENT_CODEX_MODEL")) or
            (backend == "pi" and os.environ.get("ROLE_AGENT_OR_MODEL")))


def history(entry=None):
    base = Path(os.environ.get("AGENT_STATE_DIR") or Path.home() / ".agents/repos").resolve()
    if any((p / ".git").exists() or p.name == ".git" for p in (base, *base.parents)):
        return []
    path = base / ".role-agent"
    if entry:
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_RDWR | os.O_CREAT if entry else os.O_RDONLY
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+" if entry else "r", encoding="ascii", errors="replace") as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return []
        fcntl.flock(f, fcntl.LOCK_EX if entry else fcntl.LOCK_SH)
        now = int(time.time())
        rows = []
        for line in f.read(8192).splitlines():
            match = ROW.fullmatch(line)
            if match and 0 <= now - int(match[1]) < COOLDOWN * 2:
                rows.append(match.groups())
        if entry and (match := ROW.fullmatch(f"{now} {entry}")):
            rows.append(match.groups())
            f.seek(0)
            f.writelines(" ".join(row) + "\n" for row in rows[-LIMIT:])
            f.truncate()
        return rows[-LIMIT:]


def cooldowns(role):
    try:
        rows = history()
    except (OSError, RuntimeError):
        rows = []
    for backend in BACKENDS:
        if custom_model(backend):
            continue
        recent = [(int(t), reason) for t, r, b, reason in rows if (r, b) == (role, backend)]
        if len(recent) < 2 or any(reason in ("ok", "other") for _, reason in recent[-2:]):
            continue
        previous, (last, reason) = recent[-2:]
        remaining = last + COOLDOWN - int(time.time())
        if remaining > 0 and last - previous[0] < COOLDOWN:
            print(backend, reason, remaining)


if __name__ == "__main__":
    if sys.argv[1] == "diagnostic":
        sys.exit(diagnostic())
    if sys.argv[1] == "exhausted":
        backend = sys.argv[2]
        sys.exit(0 if quota_exhausted("openrouter" if backend == "pi" else backend) else 1)
    if sys.argv[1] == "record":
        try:
            if not custom_model(sys.argv[3]):
                history(" ".join(sys.argv[2:]))
        except (OSError, RuntimeError):
            pass
    elif sys.argv[1] == "cooldowns":
        cooldowns(sys.argv[2])
