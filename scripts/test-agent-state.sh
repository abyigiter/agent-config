#!/usr/bin/env bash
# Tests for bin/agent-state. Needs zsh and git.
# shellcheck disable=SC2034,SC2294  # variables are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
AS="$here/bin/agent-state"
export AGENT_STATE_DIR="$T/state"
fails=0
check() { local name="$1"; shift; if eval "$@"; then echo "ok   $name"; else echo "FAIL $name"; fails=1; fi; }
g() { git -c user.email=t@t -c user.name=t "$@"; }
mkrepo() { mkdir -p "$1" && (cd "$1" && git init -q && g commit -q --allow-empty -m init); }
key() { (cd "$1" && "$AS" key); }
as() { (cd "$REPO" && "$AS" "$@"); }

mkrepo "$T/p/my-app"
check "no origin: key is the directory name" '[[ "$(key "$T/p/my-app")" == my-app ]]'
(cd "$T/p/my-app" && g worktree add -q ../wt -b feat)
check "worktree without origin maps to the main worktree's key" '[[ "$(key "$T/p/wt")" == my-app ]]'
(cd "$T/p/my-app" && git remote add origin https://github.com/Owner/Repo.git)
check "https origin: owner-repo, lowercased, .git stripped" '[[ "$(key "$T/p/my-app")" == owner-repo ]]'
check "worktree with origin shares the key" '[[ "$(key "$T/p/wt")" == owner-repo ]]'
(cd "$T/p/my-app" && git remote set-url origin git@github.com:owner/repo.git)
check "scp-style origin gives the same key" '[[ "$(key "$T/p/my-app")" == owner-repo ]]'
(cd "$T/p/my-app" && git remote set-url origin ssh://git@host.example/owner/repo)
check "ssh:// origin gives the same key" '[[ "$(key "$T/p/my-app")" == owner-repo ]]'
mkdir "$T/p/plain"
check "not a git repo: key is the directory name" '[[ "$(key "$T/p/plain")" == plain ]]'

REPO="$T/p/my-app"
mem="$(as memory)"
check "memory.md is created under the state dir" '[[ "$mem" == "$T/state/owner-repo/memory.md" && -f "$mem" ]]'
as learn "run make -C apps/api test" >/dev/null
as learn "Run  make -C apps/api   TEST" >/dev/null
check "learn appends one dated line and skips a duplicate" '[[ "$(grep -c "^- [0-9-]*: run make" "$mem")" == 1 ]]'
rc=0; as learn "$(printf 'x%.0s' $(seq 241))" >/dev/null 2>&1 || rc=$?
check "learn rejects a line over 240 chars" '[[ $rc == 2 ]]'

d="$(as run implement "Add input validation!")"
check "run creates state.md and start-status.txt" '[[ -f "$d/state.md" && -f "$d/start-status.txt" && "$(as get "$d" status)" == running ]]'
as set "$d" step=3 plan="/x y/plan.md" >/dev/null
check "set updates and adds keys, get reads them" '[[ "$(as get "$d" step)" == 3 && "$(as get "$d" plan)" == "/x y/plan.md" ]]'
check "find returns the unfinished run of the same task" '[[ "$(as find implement "Add input validation!")" == "$d" ]]'
check "find ignores another task and another workflow" '[[ -z "$(as find implement "something else")" && -z "$(as find debug "Add input validation!")" ]]'
touch -t 200001010000 "$d/state.md"
check "find ignores a run older than 7 days" '[[ -z "$(as find implement "Add input validation!")" ]]'
touch "$d/state.md"
as set "$d" status=done >/dev/null
check "find ignores a finished run" '[[ -z "$(as find implement "Add input validation!")" ]]'

rc=0; as check "$d" -- sh -c 'echo boom; exit 3' >/dev/null 2>&1 || rc=$?
check "check keeps the command's exit code and logs command, output and exit to checks.txt" '[[ $rc == 3 ]] && grep -q "^exit 3$" "$d/checks.txt" && grep -q boom "$d/checks.txt"'
rc=0; as set "$T" step=1 >/dev/null 2>&1 || rc=$?
check "set refuses a dir that is not a run dir" '[[ $rc == 2 ]]'
check "run reuses AGENT_STATE_RUN instead of creating a dir" '[[ "$(AGENT_STATE_RUN="$d" as run implement other)" == "$d" ]]'

mkrepo "$T/inrepo"
rc=0; (cd "$REPO" && AGENT_STATE_DIR="$T/inrepo/state" "$AS" root >/dev/null 2>&1) || rc=$?
check "refuses to keep state inside a git work tree" '[[ $rc == 2 && ! -e "$T/inrepo/state" ]]'

exit "$fails"
