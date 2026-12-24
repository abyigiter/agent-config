"""Exercise routing with fake CLIs, an isolated home and no network."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

agent = Path(__file__).resolve().parents[1] / "bin/role-agent"
fake = r"""#!/bin/sh
b=${0##*/}
echo "$b $*" >> "$HOME/calls"
case "$b" in
  agy) if [ "$1" = usage ]; then printf 'Gemini\t%s%%\tleft\n' "${USAGE:-80}"; exit; fi ;;
  cursor-agent) if [ "$1" = -p ]; then echo "${PROBE:-OK}"; exit; fi ;;
  codex)
    if [ -n "$AGY_QUOTA" ]; then echo "$AGY_QUOTA" > "$HOME/.local/state/herdr-usage/quotas/agy.json"; fi
    while [ "$1" != -o ]; do shift; done; dest=$2 ;;
  git) exit "${GIT_EXIT:-0}" ;;
  agent-trust) exit "${TRUST_EXIT:-0}" ;;
  hc) exit 0 ;;
esac
case " $FAIL " in
  *" $b "*) echo "${ERROR:-429 Too Many Requests}" >&2; exit "${FAIL_EXIT:-4}" ;;
esac
if [ "$b" = "$WARN" ]; then echo '429 Too Many Requests' >&2; fi
if [ "$b" = "$DENIED" ]; then echo 'jetski: no output produced'; exit; fi
if [ "$b" = codex ]; then echo codex > "$dest"; else echo "$b"; fi
"""


def run(*args, code=0, **settings):
    calls.write_text("")
    p = subprocess.run([shutil.which("zsh"), "-f", agent, *args], env={**env, **settings},
                       cwd=home, text=True, capture_output=True, timeout=10)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    return p.stdout.strip()


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    cli = home / "cli"
    cli.mkdir()
    (cli / "python3").symlink_to(sys.executable)
    calls = home / "calls"
    state = home / "state"
    history = state / ".role-agent"
    env = dict(HOME=str(home), PATH=f"{cli}:/usr/bin:/bin", AGENT_STATE_DIR=str(state), TMPDIR=str(home))
    roles = home / ".claude/agents"
    roles.mkdir(parents=True)
    for role in ("planner", "reviewer", "worker"):
        (roles / f"{role}.md").write_text("---\nrole: fake\n---\nprivate instructions\n")
    for name in ("codex", "agy", "cursor-agent", "pi", "git", "agent-trust", "hc"):
        (cli / name).write_text(fake)
        (cli / name).chmod(0o755)

    preview = ("planner", "--explain", "-p")
    planner = ("planner", "-p", "private task")
    assert "select codex" in run(*preview)
    assert "skip codex" in run("planner", "--explain")
    assert not state.exists() and not calls.read_text()
    assert run("reviewer", "--", "task", GIT_EXIT="128") == "agy"
    assert " -i " in calls.read_text() and not state.exists()
    assert run("reviewer", "--", "task", TRUST_EXIT="1") == "agy"
    assert "agent-trust" in calls.read_text() and " -i " in calls.read_text()
    assert run(*planner) == "codex" and "agy usage" not in calls.read_text()
    assert run(*planner, FAIL="codex") == "agy"
    assert "select codex" in run(*preview)
    assert run(*planner, FAIL="codex", ERROR="503 service unavailable") == "agy"
    before = history.read_bytes()
    info = run(*preview)
    assert "select agy" in info and "fallback codex" in info and "cooldown" in info, info
    assert not calls.read_text() and before == history.read_bytes() and b"private" not in before
    assert "select codex: custom" in run(*preview, ROLE_AGENT_CODEX_MODEL="custom")
    assert run(*planner, USAGE="0") == "cursor-agent" and "codex" not in calls.read_text()
    assert run(*planner, USAGE="0", PROBE="NO", FAIL="pi") == "codex"
    assert "select codex" in run(*preview)  # successful last resort clears cooldown
    report = home / "report"
    interactive = dict(HC_AGENT_OUT=str(report), HC_TERMINAL_ID="fake")
    run("planner", "--", "task", **interactive)
    assert report.read_text() == "codex\n" and "planner-done" in calls.read_text()
    assert run("planner", "--", "task", FAIL="codex", **interactive) == "agy"

    reviewer = ("reviewer", "--level", "medium", "-p", "task")
    for _ in range(2):
        assert run(*reviewer, FAIL="agy") == "cursor-agent"
    assert run(*reviewer) == "cursor-agent" and "agy usage" not in calls.read_text()
    assert "gemini-4-neon-medium" in calls.read_text()
    assert run("worker", "-p", "task") == "agy" and "--dangerously-skip-permissions" in calls.read_text()
    for error in ("HTTP 429", "request timeout"):
        assert run("worker", "-p", "task", FAIL="agy", ERROR=error) == "cursor-agent"
    assert "last unavailable" in run("worker", "--explain")
    assert run(*reviewer, ROLE_AGENT_BACKEND="agy", USAGE="0", TRUST_EXIT="1") == "agy"
    assert "agent-trust" in calls.read_text() and "agy usage" not in calls.read_text()
    assert run(*reviewer, ROLE_AGENT_BACKEND="agy pi", FAIL="agy", ROLE_AGENT_OR_MODEL="custom") == "pi"
    log = calls.read_text()
    assert log.index("agy --model") < log.index("pi --provider") and "--model custom" in log and "cursor-agent" not in log
    run(*reviewer, ROLE_AGENT_BACKEND="agy cursor", USAGE="0", PROBE="NO", code=1)
    assert "pi --" not in calls.read_text()
    history.write_text("\n".join(f"{int(time.time()) - 301} reviewer agy capacity" for _ in range(2)) + "\n")
    assert "select agy" in run("reviewer", "--explain")
    for error in ("bad task", "invalid option --timeout", "invalid option --rate-limit",
                  "parser.py:429: syntax error", "parser.py:503: syntax error"):
        for _ in range(2):
            assert run(*reviewer, FAIL="agy", ERROR=error) == "cursor-agent"
        assert "select agy" in run("reviewer", "--explain"), error
    assert run(*reviewer, DENIED="agy") == "cursor-agent"
    (home / "repo/.git").mkdir(parents=True)
    assert run(*reviewer, AGENT_STATE_DIR=str(home / "repo/private")) == "agy"
    assert not (home / "repo/private").exists()
    assert run(*reviewer, WARN="agy") == "agy"
    assert history.read_text().splitlines()[-1].endswith("reviewer agy ok")
    for _ in range(2):
        assert run(*reviewer, FAIL="agy", FAIL_EXIT="0", ERROR="rate-limit exceeded") == "cursor-agent"
    info = run("reviewer", "--explain")
    assert "select cursor" in info and "fallback agy" in info and "last capacity" in info, info
    history.write_text("malformed\n" + f"{int(time.time())} planner codex ok\n" * 64)
    assert run(*reviewer) == "agy"
    assert len(history.read_text().splitlines()) == 64 and "malformed" not in history.read_text()

    quotas = home / ".local/state/herdr-usage/quotas"
    quotas.mkdir(parents=True)
    now = int(time.time() * 1000)

    def quota(provider, pct):
        return json.dumps(dict(v=1, provider=provider, at=now, week=dict(pct=pct, resets=now + 60000)))

    assert run(*planner, FAIL="codex", AGY_QUOTA=quota("agy", 100)) == "cursor-agent"
    assert "agy usage" not in calls.read_text()
    assert run(*planner, ROLE_AGENT_BACKEND="codex agy", FAIL="codex", AGY_QUOTA=quota("agy", 0)) == "agy"
    assert "agy usage" in calls.read_text()

    for provider in ("codex", "agy", "cursor", "openrouter"):
        (quotas / f"{provider}.json").write_text(quota(provider, 100))
    before = history.read_bytes()
    assert run(*preview, code=1).count("quota exhausted") == 4
    assert "select codex" in run(*preview, ROLE_AGENT_BACKEND="codex")
    assert not calls.read_text()
    run(*planner, code=1)
    assert not calls.read_text() and before == history.read_bytes()
    assert run(*planner, ROLE_AGENT_BACKEND="codex") == "codex"

print("role-agent routing passed")
