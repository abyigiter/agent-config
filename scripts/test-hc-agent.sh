#!/usr/bin/env bash
# Tests for bin/hc-agent with a fake hc and herdr-app on PATH. Needs zsh and python3.
# shellcheck disable=SC2034  # rc and start are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
F="$(mktemp -d)"; trap 'rm -rf "$F"' EXIT
mkdir "$F/bin"

# Fake terminals live in $F/t/<id>/{state,status,labels,parent}; every call that changes something is logged to $F/log.
cat >"$F/bin/hc" <<'EOF'
#!/usr/bin/env bash
cmd="$1"; shift; d="$FAKE/t/${1:-}"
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
       n=$(( $(ls "$FAKE/t" | wc -l) + 1 )); id="t$n"
       mode="$FAKE_MODE"; [[ -f "$FAKE/mode.$role" ]] && mode="$(<"$FAKE/mode.$role")"
       mkdir "$FAKE/t/$id"; echo live >"$FAKE/t/$id/state"; echo working >"$FAKE/t/$id/status"; echo "\"hc-agent.role\":\"$role\"" >"$FAKE/t/$id/labels"; echo "$3" >"$FAKE/t/$id/parent"
       ( sleep 0.5
         case "$mode" in
           report) printf 'report text %s\nBlocked: none\n' "$role" >"$out"; echo done >"$FAKE/t/$id/status" ;;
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
check "invalid correction fails after one retry" '[[ $rc == 1 && $(count "^send") == 1 && $(count "^kill") == 1 && $orphans == 0 ]] && grep -q "still invalid" "$F/stderr"'
reset; echo "fenced json block" >"$F/prompt.md"
printf '%s\n' '```json' '{"role":"scout","status":"ok"}' '```' >"$F/correction"
run report scout
check "valid correction is returned" '[[ $rc == 0 && $(count "^send") == 1 ]] && grep -q "status" "$F/stdout"'
rm -f "$F/correction"

reset; run block worker
check "blocked during wait: exit 4 with the screen" '[[ $rc == 4 ]] && grep -q "FAKE SCREEN t2" "$F/stderr"'
check "blocked role is neither sent anything nor closed" '[[ $(count "^send") == 0 && $(count "^kill") == 0 ]]'
check "no hc events process left after exit 4" '[[ -s "$F/events.pid" && $orphans == 0 ]]'

reset; mkdir "$F/t/t2"; echo live >"$F/t/t2/state"; echo blocked >"$F/t/t2/status"; echo t1 >"$F/t/t2/parent"; echo '"hc-agent.role":"worker"' >"$F/t/t2/labels"
run report worker
check "reuse of a blocked role: exit 4, not 9, nothing sent" '[[ $rc == 4 && $(count "^send") == 0 ]]'

for role in scout planner planner-opus; do
  reset; run report "$role"
  check "$role: ended after its report" '[[ $rc == 0 && $(count "^kill t2") == 1 ]] && grep -q "report text" "$F/stdout"'
done
check "no hc events process left after a report" '[[ -s "$F/events.pid" && $orphans == 0 ]]'
for role in worker worker-glm reviewer; do
  reset; run report "$role"
  check "$role: kept running after its report" '[[ $rc == 0 && $(count "^kill") == 0 ]] && grep -q "report text" "$F/stdout"'
done
reset; start=$SECONDS; run report worker
check "a status event wakes it, not the 30s tick" '[[ $rc == 0 ]] && (( SECONDS - start < 10 ))'
reset; start=$SECONDS; FAKE_EVENTS=none POLL=0.3 run report worker
check "report written with no events: the fallback check finds it" '[[ $rc == 0 ]] && (( SECONDS - start < 10 )) && grep -q "report text" "$F/stdout" && [[ $orphans == 0 ]]'
reset; run die worker
check "terminal dying mid-stream: exit 1 with its screen, no stream left" '[[ $rc == 1 && $orphans == 0 ]] && grep -q "exited before writing" "$F/stderr"'

reset; HC_AGENT_CLOSE_DONE=reviewer run report reviewer
check "HC_AGENT_CLOSE_DONE overrides the list" '[[ $rc == 0 && $(count "^kill t2") == 1 ]]'

reset; start=$SECONDS
hca --no-wait scout-a prompt.md a.md -- true; h1="$(<"$F/stdout")"
hca --no-wait scout-b prompt.md b.md -- true; h2="$(<"$F/stdout")"
check "--no-wait returns a handle at once" '[[ -f "$h1/pid" && -f "$h2/pid" ]] && (( SECONDS - start < 3 ))'
hca wait "$h1" "$h2"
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

reset; run report worker; run report worker
check "second call reuses the same helper" '[[ $rc == 0 && $(count "^run ") == 1 && $(count "^send t2") == 1 ]]'
reset; echo t9 >"$F/t/t1/parent"; mkdir "$F/t/t2"; echo live >"$F/t/t2/state"; echo idle >"$F/t/t2/status"; echo t9 >"$F/t/t2/parent"; echo '"hc-agent.role":"worker"' >"$F/t/t2/labels"
run report worker
check "another terminal's helper with the same role is not reused" '[[ $rc == 0 && $(count "^run ") == 1 && $(count "^send t2") == 0 ]]'
reset; run report worker; (cd "$F" && PATH="$F/bin:$PATH" FAKE="$F" FAKE_MODE=report FAKE_EVENTS='' TMPDIR="$F" HC_TERMINAL_ID=t1 HC_AGENT_POLL=30 \
  zsh "$here/bin/hc-agent" --fresh worker prompt.md out.md -- true) >"$F/stdout" 2>"$F/stderr" || true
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

exit "$fails"
