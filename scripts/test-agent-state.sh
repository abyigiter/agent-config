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

d2="$(as run implement "concurrent setters")"
pids=()
for i in {1..24}; do
  ( as set "$d2" "key$i=value$i" >/dev/null 2>"$T/err.$i" ) &
  pids+=("$!")
done
rc=0
for p in "${pids[@]}"; do wait "$p" || rc=1; done
check "24 concurrent setters all succeed" '[[ $rc == 0 ]]'
missing=0
for i in {1..24}; do
  [[ "$(as get "$d2" "key$i")" == "value$i" ]] || missing=1
done
check "every concurrent setter's key survives" '[[ $missing == 0 ]]'

d3="$(as run implement "atomic pair")"
as set "$d3" a=0 b=0 >/dev/null
( for i in {1..20}; do as set "$d3" "a=$i" "b=$i" >/dev/null; done ) &
writer=$!
mixed=0
for i in {1..60}; do
  read -r a b <<<"$(awk '$1=="a:"{a=$2} $1=="b:"{b=$2} END{print a" "b}' "$d3/state.md")"
  [[ "$a" == "$b" ]] || { mixed=1; break; }
done
wait "$writer"
check "paired update is atomic: a single read never sees a mix" '[[ $mixed == 0 ]]'

d4="$(as run implement "invalid arg")"
as set "$d4" step=5 >/dev/null
rc=0; as set "$d4" step=6 BADKEY=1 >/dev/null 2>&1 || rc=$?
check "invalid second argument: exit 2, state unchanged" '[[ $rc == 2 && "$(as get "$d4" step)" == 5 ]]'

# Race for an existing checkout, where git worktree add provides no exclusion.
wt="$(as worktree "$d2" fix/shared)"
check "same run resumes its worktree" '[[ "$(as worktree "$d2" fix/shared)" == "$wt" ]]'
as set "$d2" status=done
as worktree "$d3" fix/shared >"$T/first" 2>"$T/first.err" & first=$!
as worktree "$d4" fix/shared >"$T/second" 2>"$T/second.err" & second=$!
a=0; b=0
wait "$first" || a=$?
wait "$second" || b=$?
check "released worktree has exactly one new owner" '[[ ( $a == 0 && $b == 2 ) || ( $a == 2 && $b == 0 ) ]] && [[ "$(cat "$T/first" "$T/second")" == "$wt" ]]'
rc=0; as worktree "$d3" "$(git -C "$REPO" branch --show-current)" >/dev/null 2>&1 || rc=$?
check "cannot claim the main checkout" '[[ $rc == 2 ]]'

mkrepo "$T/inrepo"
rc=0; (cd "$REPO" && AGENT_STATE_DIR="$T/inrepo/state" "$AS" root >/dev/null 2>&1) || rc=$?
check "refuses to keep state inside a git work tree" '[[ $rc == 2 && ! -e "$T/inrepo/state" ]]'

exit "$fails"
