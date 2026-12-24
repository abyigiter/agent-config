#!/usr/bin/env bash
# Tests for bin/agent-state. Needs zsh and git.
# shellcheck disable=SC2034,SC2294  # variables are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
AS="$here/bin/agent-state"
export AGENT_STATE_DIR="$T/state" HOME="$T"
unset AGENT_STATE_RUN AGENT_RUN_PROVIDER FACTORY_CLAIM CODEX_THREAD_ID PI_CODING_AGENT
# This fixture retains many simultaneous runs on purpose; raise the shared limits so admission
# never refuses a direct run. The real 4/2 defaults are tested in test-factory-scheduler.sh.
mkdir -p "$AGENT_STATE_DIR"
printf '{"global": 64, "per_repo": 64}\n' > "$AGENT_STATE_DIR/factory.json"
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
r="$(as root)"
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
python3 - "$r/factory.sqlite3" "$d" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("UPDATE runs SET updated=946684800 WHERE dir=?", (sys.argv[2],))
PY
check "find ignores a run older than 7 days" '[[ -z "$(as find implement "Add input validation!")" ]]'
as set "$d" status=done >/dev/null
check "find ignores a finished run" '[[ -z "$(as find implement "Add input validation!")" ]]'

rc=0; as set "$d" status=running >/dev/null 2>&1 || rc=$?
check "done cannot return to running" '[[ $rc == 2 ]]'
as events "$d" | python3 -c '
import json, sys
events = [json.loads(line) for line in sys.stdin]
assert [e["kind"] for e in events] == ["run.created", "budget.bound", "run.updated", "run.updated"]
assert all(e["run"] == sys.argv[1] for e in events)
assert [e["id"] for e in events] == sorted({e["id"] for e in events})
assert events[-1]["data"]["changes"]["status"] == "done"
' "$d"
echo "ok   event history contains only committed transitions in order"

interactive="$(as run debug "answer in tab")"
as set "$interactive" status=blocked
as set "$interactive" status=done
check "interactive answer can complete a blocked run" '[[ "$(as get "$interactive" status)" == "done" ]]'

rc=0; as check "$d" -- sh -c 'echo boom; exit 3' >/dev/null 2>&1 || rc=$?
check "check keeps the command's exit code and logs command, output and exit to checks.txt" '[[ $rc == 3 ]] && grep -q "^exit 3$" "$d/checks.txt" && grep -q boom "$d/checks.txt"'
rc=0; as set "$T" step=1 >/dev/null 2>&1 || rc=$?
check "set refuses a dir that is not a run dir" '[[ $rc == 2 ]]'
active="$(as run implement "reentry target")"
check "run reuses an active AGENT_STATE_RUN instead of creating a dir" '[[ "$(AGENT_STATE_RUN="$active" as run implement other)" == "$active" ]]'
rc=0; AGENT_STATE_RUN="$d" as run implement other >/dev/null 2>&1 || rc=$?
check "reentry of a finished run is refused" '[[ $rc == 2 ]]'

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

# Legacy runs written before SQLite are read without a database and imported on the first mutation.
mkrepo "$T/p/legacy"
LEGREPO="$T/p/legacy"
legacy_root="$T/state/legacy"
legacy_d="$legacy_root/runs/implement-add-input-validation-20250101000000"
mkdir -p "$legacy_d"
printf 'workflow: implement\ntask: Add input validation!\nstatus: running\nstep: 0\nrepo: legacy\n' > "$legacy_d/state.md"
: > "$legacy_d/start-status.txt"
check "get reads a legacy run without creating the database" \
  '[[ "$(cd "$LEGREPO" && "$AS" get "$legacy_d" status)" == running && ! -e "$legacy_root/factory.sqlite3" ]]'
(cd "$LEGREPO" && "$AS" set "$legacy_d" step=1) >/dev/null
legacy_rows="$(as events "$legacy_d" | grep -c 'run.imported')"
check "legacy run import keeps the run row and its artifacts" \
  '[[ "$legacy_rows" == 1 && -f "$legacy_d/state.md" && -f "$legacy_d/start-status.txt" ]] && grep -q "^task: Add input validation!$" "$legacy_d/state.md" && grep -q "^step: 1$" "$legacy_d/state.md"'

# Recovery repairs a missing state.md projection from the committed run.
d5="$(as run implement "repair projection")"
as set "$d5" step=7 >/dev/null
mv "$d5/state.md" "$T/original"
echo 'step: stale' > "$legacy_d/state.md"
(cd "$LEGREPO" && "$here/bin/agent-queue" recover)
check "recover restores stale fields" 'grep -qx "step: 1" "$legacy_d/state.md"'
(cd "$REPO" && "$here/bin/agent-queue" recover) >/dev/null 2>&1
check "recover repairs a missing state.md projection" \
  '[[ -f "$d5/state.md" ]] && grep -q "^step: 7$" "$d5/state.md"'

d6="$(as run implement "corrupt projection")"
as set "$d6" step=3 >/dev/null
python3 -c 'import sys; open(sys.argv[1], "wb").write(b"\xff\xfe\x00")' "$d6/state.md"
rc=0; (cd "$REPO" && "$here/bin/agent-queue" recover) >/dev/null 2>&1 || rc=$?
check "recover repairs an invalid UTF-8 projection" \
  '[[ $rc == 0 ]] && grep -qx "step: 3" "$d6/state.md"'

# A database copied to another AGENT_STATE_DIR still stores the original absolute run paths;
# recovery must not project back into the original repository.
mkdir -p "$T/state-copy/owner-repo"
python3 - "$r/factory.sqlite3" "$T/state-copy/owner-repo/factory.sqlite3" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as src, sqlite3.connect(sys.argv[2]) as dst:
    src.backup(dst)
PY
printf 'step: sentinel\n' > "$d6/state.md"
rc=0; (cd "$REPO" && AGENT_STATE_DIR="$T/state-copy" "$here/bin/agent-queue" recover) 2>"$T/copy-error" || rc=$?
check "recover refuses a copied database without writing the original" \
  '[[ $rc != 0 && "$(<"$d6/state.md")" == "step: sentinel" ]] && grep -q "different state root" "$T/copy-error"'

mkrepo "$T/inrepo"
mkdir -p "$T/state/inrepo/runs" "$r/runs/unknown"
ln -s "$d6" "$T/state/inrepo/runs/escape"
rc=0; (cd "$T/inrepo" && "$here/bin/agent-queue" recover) 2>"$T/link-error" || rc=$?
check "legacy symlinks cannot project outside their own repo" \
  '[[ $rc != 0 && "$(<"$d6/state.md")" == "step: sentinel" ]] && grep -q "outside repository" "$T/link-error"'
rc=0; as worktree "$r/runs/unknown" fix/nonexistent > /dev/null 2>&1 || rc=$?
check "unknown run refused before creating a branch" \
  '[[ $rc == 2 ]] && ! git -C "$REPO" show-ref --verify --quiet refs/heads/fix/nonexistent'
check "stats skip a broken repo and keep the healthy repo" \
  '"$here/bin/agent-stats" 2>/dev/null | grep "^implement " >/dev/null'
rc=0; (cd "$REPO" && AGENT_STATE_DIR="$T/inrepo/state" "$AS" root >/dev/null 2>&1) || rc=$?
check "refuses to keep state inside a git work tree" '[[ $rc == 2 && ! -e "$T/inrepo/state" ]]'
rm -rf "$T/state/inrepo"  # a broken symlink repo would abort later sibling admission

# Reentry must stay within the repository that owns the run.
rc=0; (cd "$LEGREPO" && AGENT_STATE_RUN="$d2" "$AS" run implement other >/dev/null 2>&1) || rc=$?
check "cannot reenter another repository's active run" '[[ $rc == 2 ]]'

# Expired interactive reentry is blocked and persists the duration block.
exp="$(as run implement "expired reentry")"
python3 - "$r/factory.sqlite3" "$exp" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as conn:
    conn.execute("UPDATE budgets SET deadline=1 WHERE dir=?", (sys.argv[2],))
PY
rc=0; AGENT_STATE_RUN="$exp" as run implement other >/dev/null 2>&1 || rc=$?
check "expired interactive reentry is blocked and persisted" '[[ $rc == 4 ]] && grep -qx "budget_block: duration limit reached" "$exp/state.md"'

# Active v1 reentry must not query the v2-only budgets table.
v1run="$(as run implement "v1 reentry")"
python3 - "$r/factory.sqlite3" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as conn:
    conn.executescript("DROP TABLE job_meta; DROP TABLE budgets; DROP TABLE actions; PRAGMA user_version=1;")
PY
check "active v1 reentry works without the budgets table" '[[ "$(AGENT_STATE_RUN="$v1run" as run implement other)" == "$v1run" ]]'

exit "$fails"
