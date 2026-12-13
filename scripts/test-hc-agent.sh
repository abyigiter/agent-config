#!/usr/bin/env bash
# Tests for bin/hc-agent with a fake hc, herdr-app and hc-grid on PATH. Needs zsh and python3.
# shellcheck disable=SC2034  # rc and start are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
F="$(mktemp -d)"; trap 'rm -rf "$F"' EXIT
mkdir "$F/bin"

# Fake terminals live in $F/t/<id>/{state,status,labels,pane}; every call that changes something is logged to $F/log.
cat >"$F/bin/hc" <<'EOF'
#!/usr/bin/env bash
cmd="$1"; shift; d="$FAKE/t/${1:-}"
case "$cmd" in
  get) st=null; [[ -f "$d/status" ]] && st="{\"state\":\"$(<"$d/status")\"}"
       printf '{"state":"%s","status":%s,"labels":{%s},"created_ms":1}\n' "$(<"$d/state")" "$st" "$(paste -sd, "$d/labels")" ;;
  label) echo "\"${2%%=*}\":\"${2#*=}\"" >>"$d/labels" ;;
  kill) echo finished >"$d/state"; echo "kill $1" >>"$FAKE/log" ;;
  read) echo "FAKE SCREEN $1" ;;
  send) echo "send $1" >>"$FAKE/log" ;;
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
  ls) ts=""
      for d in "$FAKE"/t/*; do
        [[ "$(<"$d/state")" == live && -f "$d/pane" ]] && ts+="{\"terminal\":\"$(basename "$d")\",\"pane\":\"$(<"$d/pane")\"},"
      done
      echo "{\"spaces\":[{\"tabs\":[{\"id\":\"tab1\",\"terminals\":[${ts%,}]}]}]}" ;;
  do) [[ "$2" == pane.split ]] || exit 0
      mkdir "$FAKE/t/t2"; echo live >"$FAKE/t/t2/state"; echo working >"$FAKE/t/t2/status"; echo p2 >"$FAKE/t/t2/pane"; : >"$FAKE/t/t2/labels"
      ( sleep 0.5
        case "$FAKE_MODE" in
          report) printf 'report text\nBlocked: none\n' >"$FAKE_OUT"; echo done >"$FAKE/t/t2/status" ;;
          block) echo blocked >"$FAKE/t/t2/status" ;;
          die) echo finished >"$FAKE/t/t2/state" ;;
        esac ) </dev/null >/dev/null 2>&1 &
      echo '{"pane":"p2","terminal":"t2"}' ;;
esac
EOF
cat >"$F/bin/hc-grid" <<'EOF'
#!/usr/bin/env bash
[[ "$1" == slot ]] && echo "t1 right" || echo "grid $1" >>"$FAKE/log"
EOF
chmod +x "$F"/bin/*

reset() {
  rm -rf "$F/t" "$F/out.md" "$F/events.pid" "$F"/hc-agent-*.lock; mkdir -p "$F/t/t1"; : >"$F/log"
  echo live >"$F/t/t1/state"; echo p1 >"$F/t/t1/pane"; echo '"herdr.tab":"tab1"' >"$F/t/t1/labels"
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
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=1; fi; }
count() { grep -c "$1" "$F/log" || true; }

reset; run block worker
check "blocked during wait: exit 4 with the screen" '[[ $rc == 4 ]] && grep -q "FAKE SCREEN t2" "$F/stderr"'
check "blocked pane is neither sent anything nor closed" '[[ $(count "^send") == 0 && $(count "^kill") == 0 ]]'
check "no hc events process left after exit 4" '[[ -s "$F/events.pid" && $orphans == 0 ]]'

reset; mkdir "$F/t/t2"; echo live >"$F/t/t2/state"; echo blocked >"$F/t/t2/status"; echo p2 >"$F/t/t2/pane"; echo '"hc-agent.role":"worker"' >"$F/t/t2/labels"
run report worker
check "reuse of a blocked pane: exit 4, not 9, nothing sent" '[[ $rc == 4 && $(count "^send") == 0 ]]'

for role in scout planner planner-opus; do
  reset; run report "$role"
  check "$role: pane closed and regridded after its report" '[[ $rc == 0 && $(count "^kill t2") == 1 && $(count "^grid fit") == 2 ]] && grep -q "report text" "$F/stdout"'
done
check "no hc events process left after a report" '[[ -s "$F/events.pid" && $orphans == 0 ]]'
for role in worker worker-glm reviewer; do
  reset; run report "$role"
  check "$role: pane kept after its report" '[[ $rc == 0 && $(count "^kill") == 0 ]] && grep -q "report text" "$F/stdout"'
done
reset; start=$SECONDS; run report worker
check "a status event wakes it, not the 30s tick" '[[ $rc == 0 ]] && (( SECONDS - start < 10 ))'
reset; start=$SECONDS; FAKE_EVENTS=none POLL=0.3 run report worker
check "report written with no events: the fallback check finds it" '[[ $rc == 0 ]] && (( SECONDS - start < 10 )) && grep -q "report text" "$F/stdout" && [[ $orphans == 0 ]]'
reset; run die worker
check "terminal dying mid-stream: exit 1 with its screen, no stream left" '[[ $rc == 1 && $orphans == 0 ]] && grep -q "exited before writing" "$F/stderr"'

reset; HC_AGENT_CLOSE_DONE=reviewer run report reviewer
check "HC_AGENT_CLOSE_DONE overrides the list" '[[ $rc == 0 && $(count "^kill t2") == 1 ]]'

reset; mkdir "$F/hc-agent-t1.lock"; touch -t 200001010000 "$F/hc-agent-t1.lock"
start=$SECONDS; run report worker
check "stale placement lock is removed, not waited out" '[[ $rc == 0 ]] && (( SECONDS - start < 20 ))'

exit "$fails"
