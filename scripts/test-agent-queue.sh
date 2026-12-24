#!/usr/bin/env bash
# Exercise startup recovery with a disposable queue and no external agents.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export AGENT_STATE_DIR="$T/state" HOME="$T"
mkdir -p "$AGENT_STATE_DIR"
# This fixture retains two running jobs on purpose; raise the shared limits so recovery still launches
# the pending work. The actual 4/2 defaults are tested in scripts/test-factory-scheduler.sh.
printf '{"global": 64, "per_repo": 64}\n' > "$AGENT_STATE_DIR/factory.json"
unset HC_TERMINAL_ID HC_AGENT_MAIN AGENT_STATE_RUN CODEX_THREAD_ID FACTORY_CLAIM
git init -q "$T/repo"
cd "$T/repo"
q="$("$here/bin/agent-state" root)/queue"
export PATH="$T:$here/bin:$PATH"
mkdir -p "$q/leases" "$q/running"
pwd > "$q/repo"
printf '\xff' > "$q/running/.DS_Store"
printf '#!/bin/sh\necho "{}"\n' > "$T/herdr-app"
chmod +x "$T/herdr-app"
cat >"$T/claude" <<'EOF'
#!/usr/bin/env bash
set -eu
echo "$AGENT_STATE_RUN $*" >>"$AGENT_STATE_DIR/launches"
agent-state events "$AGENT_STATE_RUN" | grep -q queue.launching
agent-state set "$AGENT_STATE_RUN" status=done
EOF
chmod +x "$T/claude"

for task in live fresh unknown complete before; do
  id="$task"
  f="$q/running/$id"
  printf '%s\nargs=\n' "$task" >"$f"
  lease="$q/leases/$id.info"
  case "$task" in
    live) echo "pid $$" >"$lease" ;;
    fresh) echo "launching" >"$lease"; continue ;;
    unknown)
      orphan="${q%/*}/runs/orphan"
      mkdir -p "$orphan"
      printf 'workflow: do\ntask: unknown\nstatus: running\n' >"$orphan/state.md"
      echo "run=$orphan" >>"$f"
      echo "launching" >"$lease" ;;
    complete)
      d="${q%/*}/runs/legacy"
      mkdir -p "$d"
      printf 'workflow: do\ntask: complete\nstatus: blocked\n' >"$d/state.md"
      echo "Proceed?" > "$d/report.md"
      echo "run=$d" >>"$f"
      echo "launching" >"$lease" ;;
    before)
      mkdir -p "${q%/*}/runs/unbound"
      printf 'workflow: do\ntask: before\nstatus: running\n' >"${q%/*}/runs/unbound/state.md"
      echo "claimed" >"$lease" ;;
  esac
  touch -t 200001010000 "$lease"
done
board() {
  factory-board | python3 -c 'import json,sys
b=json.load(sys.stdin)
r=next(r for r in b["runs"] if r["task"]=="complete")
assert r["queue"]["id"]=="complete" and r["question"]=="Proceed?"
assert b["queues"][0]["running"]==int(sys.argv[1])' "$1"
}
board 6
db="${q%/*}/factory.sqlite3"
[[ ! -e "$db" ]]
mkdir "$q/pending"
cp "$q/running/before" "$q/pending/before"
if agent-queue recover 2>"$T/error"; then exit 1; fi
grep -q 'duplicate legacy queue item' "$T/error"
mv "$q/pending/before" "$T/duplicate"
mv "$q/running/before" "$q/pending/before"
python3 - "$q/leases/before.lock" <<'PY'
import fcntl, subprocess, sys
with open(sys.argv[1], "a") as lock:
    fcntl.lockf(lock, fcntl.LOCK_EX)
    result = subprocess.run(["agent-queue", "recover"], capture_output=True, text=True)
    assert result.returncode and "legacy supervisor" in result.stderr, result
PY
mv "$q/pending/before" "$q/running/before"
board 6
echo "ok   conflicting legacy claims abort migration without hiding the original queue"
python3 -B - "$here/bin" "${q%/*}" <<'PY'
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import factory_state

root = Path(sys.argv[2])
pending = root / "queue/pending/moving"
pending.write_text("moving\nargs=\n")
original = Path.glob
def race(directory, pattern):
    yield from original(directory, pattern)
    if directory.name == "running" and pending.exists():
        pending.rename(root / "queue/running/moving")

with patch.object(Path, "glob", race):
    try:
        factory_state.connect(root)
    except ValueError as err:
        assert "during" in str(err), err
    else:
        raise AssertionError("migration accepted an inconsistent queue snapshot")
PY
mv "$q/running/moving" "$T/moving"
echo "ok   migration detects an item moving during discovery"
mkdir -p "$q/blocked" "$T/other/runs/private"
echo "foreign report" >"$T/other/runs/private/report.md"
printf 'foreign\nargs=\nrun=%s\n' "$T/other/runs/private" >"$q/blocked/foreign"
printf '\r\342\200\250\357\277\275ordinary\nargs=noship\n' >"$q/pending/unicode"
printf 'invalid\377\nargs=\n' >"$q/pending/invalid"
printf 'before\nargs=noship\n' >"$q/pending/requeued"
echo claimed >"$q/leases/requeued.info"
: >"$q/pending/truncated"
printf 'deploy\nargs=no' >"$q/pending/partial"
printf 'no flags\n' >"$q/pending/missing"
agent-queue list >"$T/legacy-list"
if grep -q 'foreign report' "$T/legacy-list"; then exit 1; fi
grep -q '^unicode  pending ' "$T/legacy-list"
agent-queue recover
agent-queue recover
board 3
[[ "$(agent-state get "$orphan" status)" == failed ]]
grep -qx 'status: failed' "$orphan/state.md"
[[ "$(agent-state get "${q%/*}/runs/unbound" status)" == running ]]
agent-queue run & first=$!
agent-queue run & second=$!
wait "$first"
wait "$second"
agent-queue list >"$T/list"
grep -q '^live  running ' "$T/list"
grep -q '^fresh  running ' "$T/list"
grep -q '^unknown  failed ' "$T/list"
grep -q '^complete  blocked ' "$T/list"
grep -q '^before  failed ' "$T/list"
grep -q '^requeued  failed ' "$T/list"
grep -q '^truncated  failed ' "$T/list"
grep -q '^partial  failed ' "$T/list"
grep -q '^missing  failed ' "$T/list"
grep -q '^foreign  failed ' "$T/list"
grep -q '^unicode  done ' "$T/list"
grep -q '^invalid  failed ' "$T/list"
[[ "$(agent-state get "${q%/*}/runs/unbound" status)" == running ]]
if grep -q 'foreign report' "$T/list"; then exit 1; fi
grep -q 'ordinary' "$AGENT_STATE_DIR/launches"
[[ "$(wc -l <"$AGENT_STATE_DIR/launches")" -eq 1 ]]
echo "ok   recovery quarantines ambiguous claims and launches unrelated work once"

agent-queue answer complete yes
python3 - "$db" "$d" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("UPDATE runs SET updated=1 WHERE dir=? OR dir LIKE '%/runs/unbound'", (sys.argv[2],))
PY
agent-state run debug "trigger cleanup after a delayed answer" >/dev/null
[[ "$(agent-state get "${q%/*}/runs/unbound" status)" == abandoned ]]
AGENT_STATE_DIR="$AGENT_STATE_DIR/" agent-queue run
grep -F "$d -p /do complete resume " "$AGENT_STATE_DIR/launches"
[[ "$(<"$d/answer.md")" == yes && "$(agent-state get "$d" status)" == "done" ]]
agent-queue drop unknown
agent-queue recover
[[ -f "$q/running/unknown" && "$(agent-queue list)" != *unknown* ]]
echo "ok   answer resumes the same run and removed items stay removed after recovery"

id="$(agent-queue add "stale claim")"
queue() { python3 -B "$here/bin/factory_queue.py" "${q%/*}" "$@"; }
claim="$(queue claim "$id")"
bound="$(FACTORY_CLAIM="$id:${claim%%$'\n'*}" agent-state run "do" "stale claim")"
python3 - "$db" "$id" <<'PY'
import sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("UPDATE leases SET heartbeat=0 WHERE item=?", (sys.argv[2],))
PY
agent-queue recover
next="$(queue claim "$id")"
[[ "${next##*$'\n'}" == "$bound" ]]
echo "ok   recovery reuses the run created before an interrupted launch"
if queue finish "$id" "${claim%%$'\n'*}" 0 2>"$T/error"; then exit 1; fi
grep -q "lost lease" "$T/error"
echo "ok   a stale token cannot finalize a new claim"
queue finish "$id" "${next%%$'\n'*}" 1
[[ "$(agent-state get "$bound" status)" == failed ]]
grep -qx 'status: failed' "$bound/state.md"
echo "ok   worker failure closes the bound run even without a final report"

# Pause defers new claims in this repo; resume clears it without launching anything.
agent-queue pause
paused="$(agent-queue add "paused work")"
[[ "$(queue admit "$paused")" == "DEFER queue paused" ]]
agent-queue resume
[[ "$(queue admit "$paused")" != DEFER* ]]
echo "ok   pause defers claims and resume clears it without launching"

# drop-pending takes the board's revision; stale repo, task, revision and claimed items fail safely.
pending_job_revision() { factory-board | python3 -c 'import json,sys
b=json.load(sys.stdin)
print(next(p["revision"] for q in b["queues"] for p in q.get("pending_items",[]) if p["id"]==sys.argv[1]))' "$1"; }

dp="$(agent-queue add "drop me")"
if agent-queue drop-pending "$dp" "wrong" "drop me" "$(pending_job_revision "$dp")" 2>"$T/error"; then exit 1; fi
grep -q "expected repository" "$T/error"
if agent-queue drop-pending "$dp" "repo" "stale task" "$(pending_job_revision "$dp")" 2>"$T/error"; then exit 1; fi
grep -q "changed" "$T/error"
if agent-queue drop-pending "$dp" "repo" "drop me" "stale" 2>"$T/error"; then exit 1; fi
grep -q "changed" "$T/error"
agent-queue drop-pending "$dp" "repo" "drop me" "$(pending_job_revision "$dp")"
[[ "$(agent-queue list)" != *"drop me"* ]]
rp="$(agent-queue add "running keep")"
queue claim "$rp" >/dev/null
if agent-queue drop-pending "$rp" "repo" "running keep" "0" 2>"$T/error"; then exit 1; fi
grep -q "is running, not pending" "$T/error"
echo "ok   drop-pending refuses stale repo, task, revision and claimed items"

# Dropping an answered pending job retires its bound run; revision changes across claim and answer.
aj="$(agent-queue add "answered drop")"
stale="$(pending_job_revision "$aj")"
claim="$(queue claim "$aj")"
bound="$(FACTORY_CLAIM="$aj:${claim%%$'\n'*}" agent-state run "do" "answered drop")"
queue finish "$aj" "${claim%%$'\n'*}" 4
agent-queue answer "$aj" "yes"
[[ "$(pending_job_revision "$aj")" != "$stale" ]]
if agent-queue drop-pending "$aj" "repo" "answered drop" "$stale" 2>"$T/error"; then exit 1; fi
grep -q "changed" "$T/error"
agent-queue drop-pending "$aj" "repo" "answered drop" "$(pending_job_revision "$aj")"
[[ "$(agent-queue list)" != *"answered drop"* ]]
[[ "$(agent-state get "$bound" status)" == abandoned ]]
grep -qx 'status: abandoned' "$bound/state.md"
echo "ok   drop-pending retires the answered run and refuses a stale revision after claim"

# Ordinary drop also retires an answered job's run; it is never interactively discoverable.
dj="$(agent-queue add "answered drop ordinary")"
dc="$(queue claim "$dj")"
dbound="$(FACTORY_CLAIM="$dj:${dc%%$'\n'*}" agent-state run "do" "answered drop ordinary")"
queue finish "$dj" "${dc%%$'\n'*}" 4
agent-queue answer "$dj" "yes"
[[ -z "$(agent-state find "do" "answered drop ordinary")" ]]
agent-queue drop "$dj"
[[ "$(agent-state get "$dbound" status)" == abandoned ]]
grep -qx 'status: abandoned' "$dbound/state.md"
echo "ok   ordinary drop retires an answered run and it is not interactively discoverable"

# A stale claim token binds nothing and leaves no orphan directory behind.
root="$(agent-state root)"
before="$(find "$root/runs" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')"
oj="$(agent-queue add "orphan token")"
oc="$(queue claim "$oj")"
tok="${oc%%$'\n'*}"
python3 - "$db" "$oj" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as conn:
    conn.execute("DELETE FROM leases WHERE item=?", (sys.argv[2],))
PY
if FACTORY_CLAIM="$oj:$tok" agent-state run "do" "orphan token" >/dev/null 2>"$T/orphan.err"; then exit 1; fi
grep -q "lost claim" "$T/orphan.err"
after="$(find "$root/runs" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')"
[[ "$before" == "$after" ]]
echo "ok   a stale claim token leaves no orphan directory"

exp="$(agent-queue add "expire before resume" --files src)"
lease="$(queue claim "$exp")"
expired="$(FACTORY_CLAIM="$exp:${lease%%$'\n'*}" agent-state run "do" "expire before resume")"
python3 - "$db" "$expired" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as conn:
    conn.execute("UPDATE budgets SET deadline=1 WHERE dir=?", (sys.argv[2],))
PY
rc=0
agent-state set "$expired" status=running 2>/dev/null || rc=$?
[[ "$rc" == 4 && "$(agent-state get "$expired" budget_block)" == "duration limit reached" ]]
queue finish "$exp" "${lease%%$'\n'*}" 4
agent-queue drop "$exp"
[[ "$(agent-state get "$expired" status)" == abandoned ]]
if agent-state set "$expired" status=running 2>/dev/null; then exit 1; fi
echo "ok   queue resume enforces deadlines and drop retires blocked runs"

# Literal --files workflow arguments survive the headless handoff unchanged.
agent-queue add "literal files" -- --files literal >/dev/null
agent-queue run -j 1
grep -F -- "-p /do literal files --files literal --permission-mode auto" "$AGENT_STATE_DIR/launches"
echo "ok   literal --files survives the headless handoff"
