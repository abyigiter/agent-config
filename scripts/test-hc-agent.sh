#!/usr/bin/env bash
# Tests for bin/hc-agent with a fake hc and herdr-app on PATH. Needs zsh and python3.
# shellcheck disable=SC2034  # rc and start are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
F="$(mktemp -d)"; trap 'rm -rf "$F"' EXIT
mkdir "$F/bin"
# Isolate inherited Herdr/run variables: this test owns its own terminals and run dirs.
unset HC_AGENT_ROLE HC_AGENT_MAIN HC_AGENT_OUT AGENT_STATE_RUN FACTORY_CLAIM

# Fake terminals live in $F/t/<id>/{state,status,labels,parent}; every call that changes something is logged to $F/log.
cat >"$F/bin/hc" <<'EOF'
#!/usr/bin/env bash
cmd="$1"; shift; d="$FAKE/t/${1:-}"
if [[ "$cmd" == "${SWITCH_AT:-}" ]]; then
  "$STATE_BIN" set "$STEWARD_RUN" pr=102
fi
case "$cmd" in
  get) st=null; [[ -f "$d/status" ]] && st="{\"state\":\"$(<"$d/status")\"}"
       par=null; [[ -f "$d/parent" ]] && par="\"$(<"$d/parent")\""
       printf '{"state":"%s","status":%s,"labels":{%s},"parent":%s,"created_ms":1}\n' "$(<"$d/state")" "$st" "$(paste -sd, "$d/labels")" "$par" ;;
  ls) ts=""; for t in "$FAKE"/t/*; do [[ "$(<"$t/state")" == live ]] && ts+="{\"address\":\"$(basename "$t")\"},"; done
      echo "{\"terminals\":[${ts%,}]}" ;;
  label) echo "\"${2%%=*}\":\"${2#*=}\"" >>"$d/labels" ;;
  kill) echo finished >"$d/state"; echo "kill $1" >>"$FAKE/log" ;;
  read) echo "FAKE SCREEN $1" ;;
  send) echo "send $1" >>"$FAKE/log"
        printf "report text reused\nBlocked: none\n" >"$FAKE/out.md"
        if [[ -f "$FAKE/correction" ]]; then
          cat "$FAKE/correction" >>"$FAKE/out.md"
        fi ;;
  run) # hc run --bg --parent P --no-notify --outlive-parent --label K=V -- zsh -c SCRIPT _ ROLE OUT ...: a helper with no pane
       echo "run $*" >>"$FAKE/log"
       argv=("$@"); for i in "${!argv[@]}"; do [[ "${argv[$i]}" == -- ]] && break; done
       role="${argv[$((i + 5))]}"; out="${argv[$((i + 6))]}"
       if [[ -n "${FAKE_RECORD:-}" ]]; then
         printf '%s\0' "${argv[@]:$((i + 1))}" > "$FAKE_RECORD.tmp"
         mv "$FAKE_RECORD.tmp" "$FAKE_RECORD"
       fi
       n=$(( $(ls "$FAKE/t" | wc -l) + 1 )); id="t$n"
       mode="$FAKE_MODE"; [[ -f "$FAKE/mode.$role" ]] && mode="$(<"$FAKE/mode.$role")"
       mkdir "$FAKE/t/$id"; echo live >"$FAKE/t/$id/state"; echo working >"$FAKE/t/$id/status"; echo "\"hc-agent.role\":\"$role\"" >"$FAKE/t/$id/labels"; echo "$3" >"$FAKE/t/$id/parent"
       ( sleep 0.5
         case "$mode" in
           report) printf 'report text %s\nBlocked: none\n' "$role" >"$out"; echo done >"$FAKE/t/$id/status" ;;
           limited) printf 'Blocked: missing input\n' >"$out"; echo done >"$FAKE/t/$id/status" ;;
           working) printf 'Blocked: none\n' >"$out" ;;
           block) echo blocked >"$FAKE/t/$id/status" ;;
           die) echo finished >"$FAKE/t/$id/state" ;;
         esac ) </dev/null >/dev/null 2>&1 &
       echo "{\"address\":\"$id\"}" ;;
  events) d="$FAKE/t/$2"; echo "$$" >>"$FAKE/events.pid"; echo '{"channel":null,"seq":1,"terminals":[]}'
          [[ "$FAKE_EVENTS" == none ]] && exec sleep 3600  # exec keeps the pid recorded above
          last=; while :; do  # one event per change of state or status, like the core
            cur="$(cat "$d/state" "$d/status" 2>/dev/null)"
            [[ "$cur" == "$last" ]] || { echo '{"jsonrpc":"2.0","method":"event","params":{"seq":2,"terminal":"t2","type":"status"}}'; last="$cur"; }
            sleep 0.1
          done ;;
esac
EOF
cat >"$F/bin/herdr-app" <<'EOF'
#!/usr/bin/env bash
case "$1" in
  ls) echo '{"spaces":[]}' ;;
  do) echo "app $*" >>"$FAKE/log" ;;
esac
EOF
chmod +x "$F"/bin/*

reset() {
  rm -rf "$F/t" "$F/out.md" "$F/events.pid" "$F"/mode.*; mkdir -p "$F/t/t1"; : >"$F/log"
  echo live >"$F/t/t1/state"; : >"$F/t/t1/labels"
  echo task >"$F/prompt.md"
}
# run <mode> <role>: fake agent behaviour (report|block|die), then hc-agent <role>; sets rc and orphans
# (hc events processes still alive). POLL is HC_AGENT_POLL (default: a long one, so only events wake it);
# FAKE_EVENTS=none makes the event stream silent.
run() {
  rc=0 orphans=0
  (cd "$F" && PATH="$F/bin:$PATH" FAKE="$F" FAKE_MODE="$1" FAKE_OUT="$F/out.md" FAKE_EVENTS="${FAKE_EVENTS:-}" TMPDIR="$F" HC_TERMINAL_ID=t1 HC_AGENT_POLL="${POLL:-30}" \
    zsh "$here/bin/hc-agent" "$2" prompt.md out.md -- true) >"$F/stdout" 2>"$F/stderr" || rc=$?
  sleep 0.2
  for p in $(cat "$F/events.pid" 2>/dev/null); do ! kill -0 "$p" 2>/dev/null || orphans=1; done
}
# hca <args...>: hc-agent with the fake env and any arguments (--no-wait, wait); sets rc, output in $F/stdout.
hca() {
  rc=0
  (cd "$F" && PATH="$F/bin:$PATH" FAKE="$F" FAKE_MODE=report FAKE_EVENTS='' TMPDIR="$F" HC_TERMINAL_ID=t1 HC_AGENT_POLL=30 \
    zsh "$here/bin/hc-agent" "$@") >"$F/stdout" 2>"$F/stderr" || rc=$?
}
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=1; fi; }
count() { grep -c "$1" "$F/log" || true; }

reset; echo "fenced json block" >"$F/prompt.md"
echo "invalid" >"$F/correction"
run report scout
check "invalid correction leaves the helper available" '[[ $rc == 1 && $(count "^send") == 1 && $(count "^kill") == 0 && $orphans == 0 ]] && grep -q "still invalid" "$F/stderr"'
reset; echo "fenced json block" >"$F/prompt.md"
printf '%s\n' '```json' '{"role":"scout","status":"ok"}' '```' >"$F/correction"
run report scout
check "valid correction is returned and closed" '[[ $rc == 0 && $(count "^send") == 1 && $(count "^kill") == 1 ]] && grep -q "status" "$F/stdout"'
reset; echo "fenced json block" >"$F/prompt.md"
printf '%s\n' '```json' '{"role":"worker","status":"blocked","blocker":"input"}' '```' >"$F/correction"
run report worker
check "blocked result overrides a clean footer" '[[ $rc == 0 && $(count "^kill") == 0 ]]'
rm -f "$F/correction"

reset; run block worker
check "blocked during wait: exit 4 with the screen" '[[ $rc == 4 ]] && grep -q "FAKE SCREEN t2" "$F/stderr"'
check "blocked role is neither sent anything nor closed" '[[ $(count "^send") == 0 && $(count "^kill") == 0 ]]'
check "no hc events process left after exit 4" '[[ -s "$F/events.pid" && $orphans == 0 ]]'

reset; mkdir "$F/t/t2"; echo live >"$F/t/t2/state"; echo blocked >"$F/t/t2/status"; echo t1 >"$F/t/t2/parent"; echo '"hc-agent.role":"worker"' >"$F/t/t2/labels"
run report worker
check "reuse of a blocked role: exit 4, not 9, nothing sent" '[[ $rc == 4 && $(count "^send") == 0 ]]'

for role in scout planner planner-opus worker worker-glm reviewer; do
  reset; run report "$role"
  check "$role: ended after its report" '[[ $rc == 0 && $(count "^kill t2") == 1 ]] && grep -q "report text" "$F/stdout"'
done
check "no hc events process left after a report" '[[ -s "$F/events.pid" && $orphans == 0 ]]'
for mode in limited working; do
  reset; POLL=0.3 run "$mode" worker
  check "$mode: kept running after writing a report" '[[ $rc == 0 && $(count "^kill") == 0 ]]'
done
reset; start=$SECONDS; run report worker
check "a status event wakes it, not the 30s tick" '[[ $rc == 0 ]] && (( SECONDS - start < 10 ))'
reset; start=$SECONDS; FAKE_EVENTS=none POLL=0.3 run report worker
check "report written with no events: the fallback check finds it" '[[ $rc == 0 ]] && (( SECONDS - start < 10 )) && grep -q "report text" "$F/stdout" && [[ $orphans == 0 ]]'
reset; run die worker
check "terminal dying mid-stream: exit 1 with its screen, no stream left" '[[ $rc == 1 && $orphans == 0 ]] && grep -q "exited before writing" "$F/stderr"'

reset; HC_AGENT_CLOSE_DONE=reviewer run report worker
check "HC_AGENT_CLOSE_DONE restricts auto-close" '[[ $rc == 0 && $(count "^kill") == 0 ]]'

reset; start=$SECONDS
hca --no-wait --keep scout-a prompt.md a.md -- true; h1="$(<"$F/stdout")"
hca --no-wait scout-b prompt.md b.md -- true; h2="$(<"$F/stdout")"
check "--no-wait returns a handle at once" '[[ -f "$h1/pid" && -f "$h2/pid" ]] && (( SECONDS - start < 3 ))'
hca wait "$h1" "$h2"
check "--keep applies only to its parallel role" '[[ $(count "^kill") == 1 ]]'
check "wait on two parallel roles: both reports, exit 0" '[[ $rc == 0 ]] && grep -q "report text scout-a" "$F/stdout" && grep -q "report text scout-b" "$F/stdout"'
reset; echo block >"$F/mode.scout-b"
hca --no-wait scout-a prompt.md a.md -- true; h1="$(<"$F/stdout")"
hca --no-wait scout-b prompt.md b.md -- true; h2="$(<"$F/stdout")"
hca wait "$h1" "$h2"
check "wait: exit 4 when one role is blocked, the other report still printed" '[[ $rc == 4 ]] && grep -q "report text scout-a" "$F/stdout" && grep -q "scout-b exit 4" "$F/stdout"'
rc=0; (cd "$F" && PATH="$F/bin:$PATH" env -u HC_TERMINAL_ID -u HC_AGENT_ROLE zsh "$here/bin/hc-agent" --no-wait worker prompt.md out.md -- true) >/dev/null 2>&1 || rc=$?
check "--no-wait outside Herdr exits 3 at once, no handle" '[[ $rc == 3 ]]'

reset; run report scout
check "role is a helper of the caller: --parent, --no-notify, --outlive-parent" '[[ $(count "^run .*--parent t1 --no-notify --outlive-parent --label hc-agent.role=scout --") == 1 ]]'
check "no pane, no window: no herdr-app command" '[[ $(count "^app") == 0 ]]'

reset; hca --keep worker prompt.md out.md -- true; run report worker
check "second call reuses then closes the kept helper" '[[ $rc == 0 && $(count "^run ") == 1 && $(count "^send t2") == 1 && $(count "^kill t2") == 1 ]]'
reset; echo t9 >"$F/t/t1/parent"; mkdir "$F/t/t2"; echo live >"$F/t/t2/state"; echo idle >"$F/t/t2/status"; echo t9 >"$F/t/t2/parent"; echo '"hc-agent.role":"worker"' >"$F/t/t2/labels"
run report worker
check "another terminal's helper with the same role is not reused" '[[ $rc == 0 && $(count "^run ") == 1 && $(count "^send t2") == 0 ]]'
reset; hca --keep worker prompt.md out.md -- true
hca --fresh --keep worker prompt.md out.md -- true
check "--fresh ends the old helper and starts a new one" '[[ $(count "^kill t2") == 1 && $(count "^run ") == 2 ]]'
hca close worker
check "close ends the role" '[[ $rc == 0 && $(count "^kill t3") == 1 ]]'

reset; hca term app-x -- sleep 1
check "term starts a named helper of the main session" '[[ $rc == 0 && $(<"$F/stdout") == app-x && $(count "^run --bg --parent t1 .*--name app-x .*-- sleep 1") == 1 ]]'
reset; rc=0
(cd "$F" && PATH="$F/bin:$PATH" FAKE="$F" FAKE_MODE=report TMPDIR="$F" HC_TERMINAL_ID=t5 HC_AGENT_ROLE=verifier HC_AGENT_MAIN=t1 \
  zsh "$here/bin/hc-agent" term app-x -- sleep 1) >"$F/stdout" 2>"$F/stderr" || rc=$?
check "term inside a role lands under the main session" '[[ $rc == 0 && $(count "^run --bg --parent t1 ") == 1 ]]'
reset; mkdir "$F/t/app-x"; echo live >"$F/t/app-x/state"; : >"$F/t/app-x/labels"; hca term app-x -- sleep 1
check "term reuses a live terminal with that name" '[[ $rc == 0 && $(<"$F/stdout") == app-x && $(count "^run ") == 0 ]]'

reset
unset AGENT_STATE_RUN
export AGENT_STATE_DIR="$F/state"
mkdir -p "$AGENT_STATE_DIR"
printf '{"global": 64, "per_repo": 64}\n' > "$AGENT_STATE_DIR/factory.json"
steward_run="$(cd "$F" && "$here/bin/agent-state" run implement steward)"
round="$steward_run/steward/round-1"
mkdir -p "$round"
echo 'Fix PR 101' >"$round/task.md"
"$here/bin/agent-state" set "$steward_run" pr=101 steward_rev=7
steward=(--expected-pr 101 7 steward "$round/task.md" "$F/out.md" -- true)
hca --keep "${steward[@]}"
check "the matching watcher can start a helper" '[[ $rc == 0 && $(count "^run ") == 1 ]]'
STATE_BIN="$here/bin/agent-state" STEWARD_RUN="$steward_run" SWITCH_AT=wait hca "${steward[@]}"
check "reassignment during helper wait prevents sending the stale prompt" '[[ $rc != 0 && $(count "^send ") == 0 ]] && grep -q "PR changed" "$F/stderr"'
reset
"$here/bin/agent-state" set "$steward_run" pr=101
steward[2]="$("$here/bin/agent-state" get "$steward_run" steward_rev)"
STATE_BIN="$here/bin/agent-state" STEWARD_RUN="$steward_run" SWITCH_AT=ls hca "${steward[@]}"
check "reassignment during discovery prevents a new helper" '[[ $rc != 0 && $(count "^run ") == 0 ]] && grep -q "PR changed" "$F/stderr"'

reset
review_dir="$(cd "$F" && "$here/bin/agent-state" run implement review)"
echo "fenced json block" >"$review_dir/prompt.md"
for passed in false true; do
  printf '%s\n' '```json' '{"role":"reviewer","status":"ok","verdict":"OK","ac":[{"id":"AC1","pass":'"$passed"'}]}' '```' >"$F/correction"
  hca reviewer "$review_dir/prompt.md" "$F/out.md" -- true
  [[ $rc == 0 ]]
done
printf '%s\n' '```json' '{"role":"reviewer","status":"blocked","blocker":"bug","verdict":"BLOCK"}' '```' >"$F/correction"
hca reviewer "$review_dir/prompt.md" "$F/out.md" -- true
[[ $rc == 0 ]]
"$here/bin/agent-stats" --run "$review_dir" --json | python3 -c '
import json, sys
data = json.load(sys.stdin)
assert data["run"]["reviews"] == ["AC_FAIL", "OK", "BLOCK"] and not data["summary"]["accepted"], data'
echo "ok   first review survives report overwrite and a failed criterion overrides OK"
reset
d="$(cd "$F" && "$here/bin/agent-state" run implement task)"
python3 - "$d" <<'PY'
from pathlib import Path
import sqlite3, sys
with sqlite3.connect(Path(sys.argv[1]).parent.parent / "factory.sqlite3") as db:
    db.execute("UPDATE budgets SET max_retries=0, max_reviews=1 WHERE dir=?", (sys.argv[1],))
PY
"$here/bin/agent-state" budget "$d" worker
"$here/bin/agent-state" set "$d" status=blocked
(cd "$F" && "$here/bin/agent-state" set "$d" status=running)
"$here/bin/agent-state" budget "$d" review
touch "$d/prompt.md"
hca reviewer2 "$d/prompt.md" "$d/out.md" -- true
check "second reviewer blocked before launch" '[[ $rc == 4 && $(count "^run ") == 0 ]]'
grep -q '^budget_block: review limit reached' "$d/state.md"
if "$here/bin/agent-state" set "$d" status=done 2>/dev/null; then exit 1; fi
if "$here/bin/agent-state" set "$d" budget_block= 2>/dev/null; then exit 1; fi
if (cd "$F" && "$here/bin/agent-state" set "$d" status=running 2>/dev/null); then exit 1; fi
hca worker-pro "$d/prompt.md" "$d/out.md" -- true
check "worker escalation cannot bypass an exhausted budget" '[[ $rc == 4 && $(count "^run ") == 0 ]]'

cr_dir="$(cd "$F" && "$here/bin/agent-state" run cr "limited" --max-reviews 0)"
touch "$cr_dir/prompt.md"
hca cr "$cr_dir/prompt.md" "$cr_dir/out.md" -- true
check "zero review budget prevents cr dispatch" '[[ $rc == 4 && $(count "^run ") == 0 ]] && grep -qx "budget_block: review limit reached" "$cr_dir/state.md"'

reset
d="$(cd "$F" && "$here/bin/agent-state" run implement timeout)"
PATH="$F/bin:$PATH" FAKE="$F" FAKE_MODE=report FAKE_EVENTS='' TMPDIR="$F" HC_TERMINAL_ID=t1 \
  python3 -B - "$d" "$here/bin/factory_budget.py" <<'PY'
import os, sqlite3, subprocess, sys, time
from pathlib import Path

directory = Path(sys.argv[1])
root = directory.parent.parent
with sqlite3.connect(root / "factory.sqlite3") as db:
    db.execute("UPDATE budgets SET max_seconds=3, max_retries=0 WHERE dir=?", (str(directory),))
cmd = [sys.executable, "-B", sys.argv[2], root, directory]
with subprocess.Popen([*cmd, "--", "sleep", "8"]) as main:
    for _ in range(100):
        if db.execute("SELECT deadline FROM budgets WHERE dir=?", (str(directory),)).fetchone()[0]:
            break
        time.sleep(.01)
    pid = directory/"child"
    prompt = directory/"prompt.md"
    prompt.write_text("worker")
    fake = Path(os.environ["FAKE"])
    launcher = [Path(sys.argv[2]).with_name("hc-agent"), "worker", prompt, directory/"out.md", "--",
                "sh", "-c", 'trap "" TERM; echo $$ > "$1"; exec sleep 8', "_", pid]
    with subprocess.Popen(launcher, cwd=fake, env=dict(os.environ, FAKE_RECORD=str(fake/"helper.argv"))) as client:
        for _ in range(100):
            if (fake/"helper.argv").exists():
                break
            time.sleep(.02)
        argv = (fake/"helper.argv").read_text().rstrip("\0").split("\0")
        assert "--helper" in argv
        helper = subprocess.Popen(argv, start_new_session=True)
        assert client.wait(timeout=6) == 0
        assert main.wait(timeout=7) == 4
        try:
            os.kill(int(pid.read_text()), 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError("detached helper outlived the task")
        assert helper.wait(timeout=2) == 4
PY
grep -q '^budget_block: duration limit reached' "$d/state.md"
echo "ok   timeout waits for the detached helper even when it ignores TERM"

exit "$fails"
