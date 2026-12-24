#!/usr/bin/env bash
# Tests for bin/pr-steward reply validation and posting, with fake Git, GitHub and workers.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
F="$(mktemp -d)"; F="$(cd "$F" && pwd -P)"; trap 'rm -rf "$F"' EXIT
unset AGENT_STATE_RUN HC_TERMINAL_ID HC_AGENT_ROLE
export AGENT_STATE_DIR="$F/state" HOME="$F" FAKE="$F" PATH="$F/bin:$PATH"
mkdir -p "$F/bin"

# The first poll sees an open PR. Guards read the current head without advancing the poll.
# A resolve mutation for the thread named in $F/fail-resolve returns a GraphQL error (exit 0, like gh).
cat >"$F/bin/gh" <<'EOF'
#!/usr/bin/env bash
log() { printf '%s\n' "$*" >>"$FAKE/gh.log"; }
case "$1" in
  api)
    if [[ "$2" == user ]]; then log user; echo me; exit 0; fi
    if [[ "$2" == graphql ]]; then
      if [[ "$*" == *resolveReviewThread* ]]; then
        log "resolve $*"
        if [[ -f "$FAKE/fail-resolve" ]] && [[ "$*" == *"t=$(<"$FAKE/fail-resolve")"* ]]; then
          echo '{"errors":[{"message":"resolve boom"}]}'; exit 0
        fi
        echo '{"data":{"resolveReviewThread":{"thread":{"id":"THREAD1","comments":{"nodes":[{"databaseId":303}]}}}}}'; exit 0
      fi
      if [[ "$*" == *'node(id:'* ]]; then
        id=101 thread=THREAD1 resolved=false extra=""
        [[ "$*" != *t=THREAD2* ]] || { id=202; thread=THREAD2; }
        [[ ! -f "$FAKE/resolved" ]] || resolved=true
        if [[ -f "$AGENT_STATE_DIR/posted-$id" ]]; then
          extra=',{"databaseId":303,"viewerDidAuthor":true,"body":"<!-- agent-ship:'"$thread:$id"' -->"}'
        fi
        [[ ! -f "$FAKE/new-comment" ]] || extra+=',{"databaseId":304,"viewerDidAuthor":false,"body":"wait"}'
        printf '{"data":{"node":{"isResolved":%s,"root":{"nodes":[{"databaseId":%d}]},"comments":{"nodes":[{"databaseId":%d,"viewerDidAuthor":false,"body":"fix"}%s]}}}}\n' "$resolved" "$id" "$id" "$extra"
        exit 0
      fi
      log "threads-query"
      cat "$FAKE/threads.json"; exit 0
    fi
    if [[ "$2" == -X ]]; then
      log "post $*"
      [[ "${RACE:-}" != reply ]] || cp "$FAKE/new-head" "$FAKE/changed"
      if [[ -f "$FAKE/fail-post" ]]; then echo "post boom" >&2; exit 1; fi
      [[ "$*" =~ comments/([0-9]+)/replies ]]
      touch "$AGENT_STATE_DIR/posted-${BASH_REMATCH[1]}"
      echo '{"id":303}'
      exit 0
    fi
    ;;
  run)
    case "$2" in
      view)
        log "run-view"
        [[ "${RACE:-}" != probe ]] || cp "$FAKE/new-head" "$FAKE/changed"
        [[ "${RACE:-}" != replacement ]] || sed 's/FAILURE/SUCCESS/;s|runs/42|runs/43|' "$FAKE/snap.json" > "$FAKE/changed"
        state=completed
        [[ "${RACE:-}" != running ]] || state=in_progress
        printf '{"headSha":"%s","attempt":1,"status":"%s","conclusion":"failure"}\n' "$sha" "$state"
        ;;
      rerun)
        log "rerun $*"
        if [[ "${RACE:-}" == multi && "$3" == 42 ]]; then
          sed 's/COMPLETED/IN_PROGRESS/' "$FAKE/snap.json" > "$FAKE/changed"
        fi ;;
    esac
    exit 0
    ;;
  pr)
    if [[ "$2" == view ]]; then
      if [[ "$*" != *mergeStateStatus* && "$*" == *headRefOid* ]]; then
        log guard
        if [[ "${RACE:-}" == reservation && "$*" == *statusCheckRollup* ]] && grep -q '^rollup$' "$FAKE/gh.log"; then
          cp "$FAKE/new-head" "$FAKE/changed"
        fi
        [[ "$*" != *statusCheckRollup* ]] || log rollup
        if [[ -f "$FAKE/pushed" ]]; then
          log lag
          mv "$FAKE/pushed" "$FAKE/changed"
          cat "$FAKE/snap.json"
          exit 0
        fi
        if [[ -f "$FAKE/changed" ]]; then cat "$FAKE/changed"; else cat "$FAKE/snap.json"; fi
        exit 0
      fi
      log "pr-view"
      if [[ -n "${PROBE_RUN:-}" ]]; then
        factory-board 0 >"$FAKE/live.json"
        touch -t 202001010000 "$PROBE_RUN/steward/watch.0"
        factory-board 0 >"$FAKE/overdue.json"
      fi
      if [[ -n "${CHANGE_RUN:-}" ]]; then agent-state set "$CHANGE_RUN" pr=2; fi
      if [[ -f "$FAKE/viewed" ]]; then
        if [[ -f "$FAKE/merged" ]]; then cat "$FAKE/snap-merged.json"; else cat "$FAKE/snap-closed.json"; fi
      else : >"$FAKE/viewed"; cat "$FAKE/snap.json"; fi
      exit 0
    fi
    ;;
esac
echo "unexpected gh: $*" >&2; exit 1
EOF

# Fake pi: writes a valid steward report to stdout and copies the pre-configured replies into the round dir.
cat >"$F/bin/pi" <<'EOF'
#!/usr/bin/env bash
echo worker >>"$FAKE/gh.log"
[[ "${RACE:-}" != worker ]] || cp "$FAKE/new-head" "$FAKE/changed"
if [[ -n "${REASSIGN_RUN:-}" ]]; then agent-state set "$REASSIGN_RUN" pr=2; fi
[[ ! -f "$FAKE/replies.json" ]] || cp "$FAKE/replies.json" "${FAKE_REPLIES_PATH:?}"
cat <<'REPORT'
report text
Blocked: none
```json
{"role":"steward","status":"ok","files":[],"ac":[],"blocker":"","learned":""}
```
REPORT
EOF
chmod +x "$F/bin"/*

# Keep the watcher and all shipping probes inside the fixture.
mkdir "$F/work"
export sha=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
cat > "$F/bin/git" <<'EOF'
#!/bin/sh
case "$1" in
  -C|symbolic-ref) exit 1 ;;
  remote)
    if [ "$3" = --push ] && [ "${RACE:-}" = wrongremote ]; then echo git@github.com:o/other.git
    else echo https://github.com/o/r.git; fi ;;
  branch) echo "${TEST_BRANCH:-main}" ;;
  rev-parse)
    case "$2" in
      --show-toplevel) echo "$FAKE/work" ;;
      HEAD) echo "${PUSH_SHA:-$sha}" ;;
      *) echo "$sha" ;;
    esac ;;
  ls-remote) if [ "$2" = --heads ]; then printf '%s\t%s\n' "$sha" "$4"; fi ;;
  push)
    echo push >> "$FAKE/gh.log"
    sed "s/$sha/$PUSH_SHA/" "$FAKE/snap.json" > "$FAKE/pushed" ;;
  status|fetch|merge) ;;
  rev-list) if [ -n "$PUSH_SHA" ]; then echo 1; else echo 0; fi ;;
  *) echo "unexpected git: $*" >&2; exit 1 ;;
esac
EOF
printf '#!/bin/sh\nexit 1\n' > "$F/bin/herdr-app"
chmod +x "$F/bin/git" "$F/bin/herdr-app"
cat >"$F/snap.json" <<EOF
{"state":"OPEN","headRefName":"main","headRefOid":"$sha","statusCheckRollup":[],"number":1,"url":"https://github.com/o/r/pull/1"}
EOF
cat >"$F/snap-closed.json" <<EOF
{"state":"CLOSED","headRefName":"main","headRefOid":"$sha","statusCheckRollup":[],"number":1,"url":"https://github.com/o/r/pull/1"}
EOF
cat >"$F/threads.json" <<'EOF'
{"data":{"repository":{"pullRequest":{"headRefOid":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","reviewThreads":{"nodes":[
{"id":"THREAD1","isResolved":false,"comments":{"nodes":[{"databaseId":101,"author":{"login":"alice"},"body":"fix this","path":"a.txt","line":1,"url":"https://x"}]}},
{"id":"THREAD2","isResolved":false,"comments":{"nodes":[{"databaseId":202,"author":{"login":"bob"},"body":"fix that","path":"b.txt","line":2,"url":"https://x"}]}}
]}}}}}
EOF

watch() {
  # Each scenario reuses the same remote thread IDs.
  AGENT_STATE_DIR="$(mktemp -d "$F/state.XXXXXX")"
  rm -f "$F/gh.log" "$F/viewed" "$F/fail-resolve" "$F/fail-post" "$F/replies.json"
  d="$("$here/bin/agent-state" run implement "steward test")"
  "$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work"
  [[ -z "${1:-}" ]] || printf '%s\n' "$1" >"$F/replies.json"
  [[ -z "${2:-}" ]] || echo THREAD2 >"$F/$2"
  PATH="$F/bin:$PATH" FAKE="$F" FAKE_REPLIES_PATH="$d/steward/round-1/replies.json" \
    PR_STEWARD_POLL=1 "${3:-$here/bin/pr-steward}" watch "$d"
  result="$("$here/bin/agent-state" get "$d" steward)"
  seen="$d/steward/seen"
}

cd "$F/work"
first='{"thread":"THREAD1","comment":101,"body":"fixed","resolve":true}'
second='{"thread":"THREAD2","comment":202,"body":"answered","resolve":false}'
for replies in '' 'not json' '[]' "[$first]" "[$first,$first]"; do
  watch "$replies"
  [[ "$result" == blocked && ! -s "$seen" ]]
  if grep -q "^post " "$F/gh.log"; then exit 1; fi
  grep -q replies.json "$d/steward/report.md"
done
echo "ok   missing, malformed, incomplete or duplicate replies block before posting"

watch "[$first,$second]"
[[ "$result" == "done" && "$(<"$seen")" == $'THREAD1:101\nTHREAD2:202' ]]
grep -q 'post .*comments/101/replies' "$F/gh.log"
grep -q 'post .*comments/202/replies' "$F/gh.log"
[[ "$(grep -c '^resolve ' "$F/gh.log")" == 1 ]]
echo "ok   mixed resolve flags post both replies and resolve only one"

watch "[$first,$second]" fail-post
[[ "$result" == blocked && ! -s "$seen" ]]
grep -q 'posting the reply failed' "$d/steward/report.md"
echo "ok   failed post leaves all threads unseen"

watch "[$first,${second/false/true}]" fail-resolve
[[ "$result" == blocked && "$(<"$seen")" == "THREAD1:101" ]]
grep -q 'reply posted but resolving failed' "$d/steward/report.md"
echo "ok   failed resolution preserves earlier success and reports the partial post"

mv "$F/viewed" "$F/new-comment"
PATH="$F/bin:$PATH" FAKE="$F" PR_STEWARD_POLL=1 "$here/bin/pr-steward" watch "$d"
[[ "$(<"$seen")" == "THREAD1:101" && "$(grep -c '^resolve ' "$F/gh.log")" == 2 ]]
grep -q "thread has changed" "$d/steward/report.md"
mv "$F/new-comment" "$F/checked"
mv "$F/viewed" "$F/resolved"
PATH="$F/bin:$PATH" FAKE="$F" PR_STEWARD_POLL=1 "$here/bin/pr-steward" watch "$d"
[[ "$(<"$seen")" == $'THREAD1:101\nTHREAD2:202' ]]
[[ "$(grep -c '^post ' "$F/gh.log")" == 2 ]]
echo "ok   restart confirms resolution without repeating either reply"

# A failed workflow still belongs to its old SHA after another push.
mv "$F/threads.json" "$F/review-threads"
mv "$F/snap.json" "$F/open"
echo '{"data":{"repository":{"pullRequest":{"headRefOid":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","reviewThreads":{"nodes":[]}}}}}' > "$F/threads.json"
sed 's|"statusCheckRollup":\[\]|"statusCheckRollup":[{"status":"COMPLETED","conclusion":"FAILURE","name":"test","detailsUrl":"https://github.com/o/r/actions/runs/42"}]|' "$F/open" > "$F/snap.json"
sed "s/$sha/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/" "$F/open" > "$F/new-head"
for race in worker probe running replacement reservation; do
  RACE="$race" watch '[]'
  [[ "$result" == "done" && ! -s "$seen" && "$(grep -c ^worker "$F/gh.log")" == 1 ]]
  [[ "$("$here/bin/agent-state" get "$d" steward_round)" == 1 ]]
  if grep -q '^rerun' "$F/gh.log"; then exit 1; fi
  python3 - "$d" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).parent.parent / "factory.sqlite3") as db:
    assert not db.execute("SELECT 1 FROM actions").fetchone()
PY
  if [[ "$race" == reservation ]]; then
    grep -q ship.released <("$here/bin/agent-state" events "$d")
  fi
  [[ "$race" == running ]] || mv "$F/changed" "$F/changed-$race"
done
watch '[]'
[[ "$result" == "done" && "$(<"$seen")" == "ci:$sha" && "$(grep -c ^rerun "$F/gh.log")" == 1 ]]
echo "ok   superseded or already running CI is skipped, a current failure reruns once"
sed 's|runs/42"}|runs/42"},{"status":"COMPLETED","conclusion":"FAILURE","name":"lint","detailsUrl":"https://github.com/o/r/actions/runs/43"}|' "$F/snap.json" > "$F/multi"
mv "$F/multi" "$F/snap.json"
RACE=multi watch '[]'
[[ "$result" == "done" && "$(<"$seen")" == "ci:$sha" && "$(grep -c ^rerun "$F/gh.log")" == 2 ]]
mv "$F/changed" "$F/changed-multi"
echo "ok   pending sibling does not prevent the second rerun in the same round"
mv "$F/review-threads" "$F/threads.json"
mv "$F/open" "$F/snap.json"
mv "$F/resolved" "$F/previous-resolution"
RACE=reply watch "[$first,$second]"
[[ "$result" == "done" && "$(grep -c '^post ' "$F/gh.log")" == 1 ]]
if grep -q '^resolve ' "$F/gh.log"; then exit 1; fi
[[ -z "$("$here/bin/agent-state" get "$d" steward_post)" ]]
mv "$F/changed" "$F/changed-reply"
echo "ok   a push after the first reply prevents a stale resolve and the rest of the batch"

# Drive both post-ship launch paths without contacting a model or creating a real commit.
mkdir "$F/cli"
cp "$here/bin/pr-steward" "$F/cli/"
for tool in agent-state factory_budget.py factory_pr.py role-result; do
  ln -s "$here/bin/$tool" "$F/cli/$tool"
done
cat > "$F/cli/role-agent" <<'EOF'
#!/bin/sh
printf '%s\n' '```json' '{"verdict":"OK"}' '```'
EOF
chmod +x "$F/cli/role-agent"
mv "$F/threads.json" "$F/both-threads"
python3 - "$F/both-threads" > "$F/threads.json" <<'PY'
import json, sys
threads = json.load(open(sys.argv[1]))
threads["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"].pop()
print(json.dumps(threads))
PY
mv "$F/snap.json" "$F/original"
for variant in fork wrongremote valid; do
  fork=false
  if [[ "$variant" == fork ]]; then fork=true; fi
  sed "s|\"headRefName\":\"main\"|\"isCrossRepository\":$fork,\"headRefName\":\"feat/test\"|" "$F/original" > "$F/snap.json"
  RACE="$variant" TEST_BRANCH=feat/test PUSH_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb watch "[$first]" "" "$F/cli/pr-steward"
  if [[ "$variant" != valid ]]; then
    [[ "$result" == blocked && ! -s "$seen" ]]
    if grep -Eq '^(push|post|resolve)' "$F/gh.log"; then exit 1; fi
  else
    [[ "$result" == "done" && "$(<"$seen")" == THREAD1:101 ]]
    [[ "$(grep -c ^push "$F/gh.log")" == 1 && "$(grep -c ^lag "$F/gh.log")" == 1 ]]
    [[ "$(grep -c '^post ' "$F/gh.log")" == 1 && "$(grep -c '^resolve ' "$F/gh.log")" == 1 ]]
  fi
done
mv "$F/changed" "$F/pushed-head"
mv "$F/original" "$F/snap.json"
mv "$F/both-threads" "$F/threads.json"
echo "ok   fork pushes are blocked and a delayed own head gets one reply and resolution"

cat > "$F/cli/role-agent" <<'EOF'
#!/bin/sh
echo reviewer >> "$FAKE/launched"
exec sleep 10
EOF
cat > "$F/cli/pi" <<'EOF'
#!/bin/sh
echo worker >> "$FAKE/launched"
if [ "$SLOW" = worker ]; then exec sleep 10; fi
exec "$FAKE/bin/pi" "$@"
EOF
cat > "$F/cli/git" <<'EOF'
#!/bin/sh
if [ "$1" = rev-list ]; then echo 1; exit 0; fi
exec "$REAL_GIT" "$@"
EOF
chmod +x "$F/cli/"{role-agent,pi,git}
REAL_GIT="$(command -v git)"
export REAL_GIT
for slow in worker reviewer; do
  mv "$F/viewed" "$F/previous-$slow"
  d="$("$here/bin/agent-state" run implement "bounded $slow")"
  "$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work" status=done
  python3 - "$d" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).parent.parent / "factory.sqlite3") as db:
    db.execute("UPDATE budgets SET max_seconds=3 WHERE dir=?", (sys.argv[1],))
PY
  PATH="$F/cli:$F/bin:$PATH" FAKE="$F" SLOW="$slow" FAKE_REPLIES_PATH="$d/steward/round-1/replies.json" \
    PR_STEWARD_POLL=1 "$F/cli/pr-steward" watch "$d"
  [[ "$(tail -1 "$F/launched")" == "$slow" ]]
  [[ "$("$here/bin/agent-state" get "$d" steward)" == blocked ]]
  [[ "$("$here/bin/agent-state" get "$d" status)" == "done" ]]
  grep -q 'budget.blocked' <("$here/bin/agent-state" events "$d")
  echo "ok   steward $slow timeout preserves completed task"
done

AGENT_STATE_DIR="$F/outcomes"
mkdir -p "$AGENT_STATE_DIR"
printf '{"global": 64, "per_repo": 64}\n' > "$AGENT_STATE_DIR/factory.json"
d="$("$here/bin/agent-state" run implement "headless watcher")"
"$here/bin/agent-state" set "$d" pr=1
python3 - "$d" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).parent.parent / "factory.sqlite3") as db:
    db.execute("UPDATE budgets SET max_seconds=30 WHERE dir=?", (sys.argv[1],))
PY
touch "$F/viewed"
PATH="$F/bin:$PATH" FAKE="$F" PR_STEWARD_POLL=1 \
  python3 -B "$here/bin/factory_budget.py" "$(dirname "$(dirname "$d")")" "$d" --task "$here/bin/pr-steward" start "$d"
for _ in {1..60}; do
  if grep -q '^steward: done' "$d/state.md"; then break; fi
  sleep .1
done
grep -q '^steward: done' "$d/state.md"
[[ "$("$here/bin/agent-state" get "$d" pr_outcome)" == closed_unmerged ]]
echo "ok   headless watcher survives normal task cleanup and observes PR closure"

# Stop targets only the active run and PR; a stale PR or inactive steward fails safely.
d="$("$here/bin/agent-state" run implement "stop test")"
"$here/bin/agent-state" set "$d" pr=1 steward=watching steward_cwd="$F/work"
printf '#!/bin/sh\necho "{}"\n' >"$F/bin/herdr-app"
chmod +x "$F/bin/herdr-app"
PATH="$F/bin:$PATH" "$here/bin/factory-board" 0 | python3 -c '
import json, sys
assert [r["dir"] for r in json.load(sys.stdin)["runs"]] == [sys.argv[1]]
' "$d"
if PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" stop "$d" 2 2>"$F/stop.err"; then exit 1; fi
grep -q "PR changed" "$F/stop.err"
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" stop "$d" 1
[[ -f "$d/steward/stop" ]]
: >"$F/gh.log"
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" watch "$d" 1 0
[[ ! -s "$F/gh.log" && "$("$here/bin/agent-state" get "$d" steward)" == stopped ]]
if PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" stop "$d" 1 2>"$F/stop.err"; then exit 1; fi
grep -q "no active steward" "$F/stop.err"
echo "ok   stop targets only the active run and PR, stale requests fail safely"

# Merged and closed-unmerged outcomes are recorded distinctly.
cat >"$F/snap-merged.json" <<EOF
{"state":"MERGED","headRefName":"main","headRefOid":"$sha","statusCheckRollup":[],"number":1,"url":"https://github.com/o/r/pull/1"}
EOF
touch "$F/merged"
d="$("$here/bin/agent-state" run implement "merged PR")"
"$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work" status=done
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" watch "$d"
[[ "$("$here/bin/agent-state" get "$d" pr_outcome)" == merged ]]
"$here/bin/agent-stats" | awk '$1=="implement" {ok = $(NF-2)==1 && $(NF-1)==1} END {exit !ok}'
"$here/bin/agent-state" set "$d" pr=2
if "$here/bin/agent-state" set "$d" expected_pr=1 steward=done pr_outcome=merged 2>"$F/stale.err"; then exit 1; fi
grep -q "PR changed" "$F/stale.err"
[[ -z "$("$here/bin/agent-state" get "$d" pr_outcome)" ]]
echo "ok   merged and closed-unmerged outcomes are recorded distinctly"

# Reassignment clears inherited watcher state and stale batches; Stop needs explicit reactivation.
d="$("$here/bin/agent-state" run implement "reassign PR")"
"$here/bin/agent-state" set "$d" pr=1 steward=watching steward_post=1
"$here/bin/agent-state" set "$d" pr=2
[[ "$("$here/bin/agent-state" get "$d" status)" == running ]]
[[ -z "$("$here/bin/agent-state" get "$d" steward)" ]]
[[ -z "$("$here/bin/agent-state" get "$d" steward_post)" ]]
if PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" stop "$d" 2 2>"$F/stop.err"; then exit 1; fi
grep -q "no active steward" "$F/stop.err"
[[ ! -f "$d/steward/stop" ]]
"$here/bin/agent-state" set "$d" steward=watching
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" stop "$d" 2
[[ -f "$d/steward/stop.1" ]]
echo "ok   reassignment clears inherited watcher state and Stop needs explicit reactivation"

cat >"$F/bin/hc" <<'EOF'
#!/usr/bin/env bash
printf '%s' "${@: -2:1}" >"$FAKE/started-pr"
printf '%s' "${!#}" >"$FAKE/started-rev"
echo '{"address":"fake"}'
EOF
chmod +x "$F/bin/hc"
d="$("$here/bin/agent-state" run implement "delayed watcher")"
"$here/bin/agent-state" set "$d" pr=1 terminal=fake
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" start "$d"
[[ "$(<"$F/started-pr")" == 1 && "$(<"$F/started-rev")" == 1 ]]
"$here/bin/agent-state" set "$d" pr=2
: >"$F/gh.log"
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" watch "$d" "$(<"$F/started-pr")" "$(<"$F/started-rev")"
"$here/bin/agent-state" set "$d" pr=1
PATH="$F/bin:$PATH" FAKE="$F" "$here/bin/pr-steward" watch "$d" 1 "$(<"$F/started-rev")"
[[ ! -s "$F/gh.log" ]]
echo "ok   a delayed watcher exits before contacting GitHub for a replacement PR"

mv "$F/viewed" "$F/previous-worker-switch"
"$here/bin/agent-state" set "$d" pr=1 terminal= steward=watching steward_cwd="$F/work"
PATH="$F/bin:$here/bin:$PATH" FAKE="$F" REASSIGN_RUN="$d" FAKE_REPLIES_PATH="$d/steward/round-1/replies.json" \
  PR_STEWARD_POLL=1 "$here/bin/pr-steward" watch "$d"
[[ "$("$here/bin/agent-state" get "$d" pr)" == 2 ]]
[[ -z "$("$here/bin/agent-state" get "$d" steward)" ]]
if grep -Eq '^(post|resolve) ' "$F/gh.log"; then exit 1; fi
echo "ok   a worker returning after reassignment cannot post or change the new watcher"

cat > "$F/cli/role-agent" <<'EOF'
#!/bin/sh
agent-state set "$SWITCH_AT_REVIEW" pr=2
printf '%s\n' '```json' '{"verdict":"BLOCK"}' '```'
EOF
mv "$F/viewed" "$F/previous-review-switch"
: > "$F/launched"
d="$("$here/bin/agent-state" run implement "reviewer switch")"
"$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work"
python3 - "$d" <<'PY'
import sqlite3, sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).parent.parent / "factory.sqlite3") as db:
    db.execute("UPDATE budgets SET max_retries=0 WHERE dir=?", (sys.argv[1],))
PY
PATH="$F/cli:$F/bin:$here/bin:$PATH" FAKE="$F" SWITCH_AT_REVIEW="$d" FAKE_REPLIES_PATH="$d/steward/round-1/replies.json" \
  PR_STEWARD_POLL=1 "$F/cli/pr-steward" watch "$d"
[[ "$("$here/bin/agent-state" get "$d" pr)" == 2 && "$(<"$F/launched")" == worker ]]
if "$here/bin/agent-state" budget "$d" retry 1 0 2>"$F/stale.err"; then exit 1; fi
grep -q 'PR changed' "$F/stale.err"
[[ "$("$here/bin/agent-state" get "$d" status)" == running ]]
echo "ok   stale review cannot charge a retry, block the run or launch a fix"

cat > "$F/bin/herdr-app" <<'EOF'
#!/bin/sh
agent-state set "$SWITCH_AT_PROBE" pr=2
exit 1
EOF
mv "$F/viewed" "$F/previous-herdr-switch"
: > "$F/launched"
d="$("$here/bin/agent-state" run implement "delayed Herdr probe")"
"$here/bin/agent-state" set "$d" pr=1 terminal=fake steward_cwd="$F/work"
PATH="$F/cli:$F/bin:$here/bin:$PATH" FAKE="$F" SWITCH_AT_PROBE="$d" \
  PR_STEWARD_POLL=1 "$F/cli/pr-steward" watch "$d"
[[ "$("$here/bin/agent-state" get "$d" pr)" == 2 && ! -s "$F/launched" ]]
echo "ok   reassignment during Herdr discovery prevents a fallback worker launch"

mkdir "$F/startup"
cp "$here/bin/pr-steward" "$F/startup/"
cat > "$F/startup/agent-state" <<'EOF'
#!/usr/bin/env bash
if [[ "$1" == get && "$3" == steward_round ]]; then "$STATE_BIN" set "$2" pr=2; fi
exec "$STATE_BIN" "$@"
EOF
chmod +x "$F/startup/agent-state"
d="$("$here/bin/agent-state" run implement "late startup switch")"
"$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work"
: >"$F/gh.log"
PATH="$F/bin:$PATH" FAKE="$F" STATE_BIN="$here/bin/agent-state" "$F/startup/pr-steward" watch "$d" 1 0
[[ "$("$here/bin/agent-state" get "$d" pr)" == 2 && ! -s "$F/gh.log" ]]
echo "ok   reassignment during startup state reads prevents the first GitHub call"

d="$("$here/bin/agent-state" run implement "legacy CI marker")"
mkdir -p "$d/steward"
echo "ci:$sha" > "$d/steward/seen"
echo '{"data":{"repository":{"pullRequest":{"headRefOid":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","reviewThreads":{"nodes":[]}}}}}' > "$F/threads.json"
for pr in 1 2; do
  mv "$F/viewed" "$F/before-ci-$pr"
  cat > "$F/snap.json" <<EOF
{"state":"OPEN","headRefName":"main","headRefOid":"$sha","number":$pr,"url":"https://github.com/o/r/pull/$pr",
"statusCheckRollup":[{"name":"test","status":"COMPLETED","conclusion":"FAILURE","detailsUrl":"https://x"}]}
EOF
  "$here/bin/agent-state" set "$d" pr="$pr" steward_cwd="$F/work" steward_round=1
  PATH="$F/bin:$PATH" FAKE="$F" PR_STEWARD_POLL=1 PR_STEWARD_ROUNDS=1 "$here/bin/pr-steward" watch "$d"
  result="$("$here/bin/agent-state" get "$d" steward)"
  [[ "$pr:$result" == 1:done || "$pr:$result" == 2:blocked ]]
done
echo "ok   legacy CI markers skip handled heads only on the original PR"
echo "stale report" > "$d/steward/report.md"
printf '#!/bin/sh\necho "{}"\n' > "$F/bin/herdr-app"
PATH="$F/bin:$PATH" "$here/bin/factory-board" 48 | python3 -c '
import json, sys
run = next(r for r in json.load(sys.stdin)["runs"] if r["dir"] == sys.argv[1])
assert "used 1 rounds" in run["question"], run
' "$d"
echo "ok   a delayed report cannot replace the active watcher report"

export PATH="$F/bin:$here/bin:$PATH" FAKE="$F" AGENT_STATE_DIR="$F/health"
pr=https://github.com/o/r/pull/1
d="$(agent-state run implement health)"
agent-state set "$d" pr="$pr" steward=watching steward_cwd="$F/work" status=done
health() {
  python3 -c 'import json,sys
r, = json.load(sys.stdin)["runs"]
assert r["watcher_health"] == sys.argv[1], r' "$1"
}
factory-board 0 | health unknown
[[ ! -f "$d/steward/watch.0" ]]
PROBE_RUN="$d" pr-steward watch "$d"
health live <"$F/live.json"
health overdue <"$F/overdue.json"
echo "ok   board distinguishes legacy, live and overdue watchers without starting them"

agent-state set "$d" steward=watching steward_started=1 pr_outcome=
factory-board 0 | health missing
: >"$F/gh.log"
python3 - "$d" <<'PY'
from pathlib import Path
import fcntl, subprocess, sys
with (Path(sys.argv[1]) / "steward/watch.0").open("a") as f:
    fcntl.lockf(f, fcntl.LOCK_EX)
    r = subprocess.run(["pr-steward", "reconcile", sys.argv[1]], capture_output=True, text=True)
    assert r.returncode and "already running" in r.stderr, r
PY
[[ ! -s "$F/gh.log" ]]
pr-steward reconcile "$d" "$pr" 0
[[ "$(agent-state get "$d" pr_outcome)" == merged && "$(agent-state get "$d" steward)" == "done" ]]
if pr-steward reconcile "$d" "$pr" 0 2>"$F/err"; then exit 1; fi
[[ "$(<"$F/gh.log")" == pr-view ]]
echo "ok   only an inactive revision can reconcile and a replay cannot query or publish"

agent-state set "$d" steward=watching pr_outcome=
mv "$F/viewed" "$F/before-open"
cat > "$F/snap.json" <<EOF
{"state":"OPEN","number":1,"url":"$pr","headRefName":"main","headRefOid":"$sha","mergeable":"MERGEABLE",
"mergeStateStatus":"CLEAN","isDraft":false,"reviewDecision":"APPROVED","statusCheckRollup":[{"status":"COMPLETED","conclusion":"SUCCESS"}]}
EOF
echo '{"data":{"repository":{"pullRequest":{"headRefOid":"'"$sha"'","reviewThreads":{"nodes":[],"pageInfo":{"hasNextPage":false}}}}}}' > "$F/threads.json"
pr-steward reconcile "$d"
factory-board --run "$d" | python3 -c '
import json, os, sys
r, = json.load(sys.stdin)["runs"]
assert r["pr_status"] == dict(state="ready", head=os.environ["sha"], checks="passing", pending=0,
                              failed=0, review="APPROVED", unresolved=0), r
assert r["watcher_health"] == "missing" and r["steward"] == "watching"
'
echo "ok   Check PR refreshes the open head and readiness without restarting monitoring"
python3 -B - "$here/bin" <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import factory_pr as pr
base = Path(os.environ["FAKE"])
data = json.loads((base/"snap.json").read_text())
threads = json.loads((base/"threads.json").read_text())
pr.gh = lambda *args: data if args[0] == "pr" else threads
target = pr.head(data)
for key, value in (("url", "https://github.com/other/r/pull/1"), ("headRefName", "other"), ("state", "CLOSED")):
    old, data[key] = data[key], value
    try:
        pr.require_head("1", target)
        raise AssertionError(key)
    except pr.Superseded:
        pass
    data[key] = old

def state(expected, **changes):
    original = data.copy()
    data.update(changes)
    actual = pr.snapshot("1")["summary"]["state"]
    assert actual == expected, (expected, actual)
    data.update(original)

state("conflicts", mergeable="CONFLICTING")
state("changes_requested", reviewDecision="CHANGES_REQUESTED")
state("review_required", reviewDecision="REVIEW_REQUIRED")
state("draft", isDraft=True)
state("checks_pending", statusCheckRollup=[{"status":"IN_PROGRESS"}])
state("checks_failing", statusCheckRollup=[{"__typename":"StatusContext","state":"ERROR","context":"build"}])
for key in ("reviewDecision","mergeStateStatus","mergeable","isDraft","statusCheckRollup"):
    state("unknown", **{key: None})
state("unknown", statusCheckRollup=[])
state("unknown", statusCheckRollup=[{"status":"COMPLETED"}])
reviews = threads["data"]["repository"]["pullRequest"]["reviewThreads"]
reviews["nodes"] = [{"isResolved":False, "comments":{"nodes":[]}}]
state("unresolved_threads")
reviews.update(nodes=[], pageInfo={"hasNextPage":True})
state("unknown")
PY
echo "ok   readiness requires complete, positive evidence and counts unresolved threads"
mv "$F/viewed" "$F/before-missing"
printf '{"state":"OPEN","number":1,"url":"%s"}\n' "$pr" >"$F/snap.json"
if pr-steward reconcile "$d" 2>"$F/err"; then exit 1; fi
grep -q 'still open' "$F/err"
[[ "$(agent-state get "$d" steward)" == watching && -z "$(agent-state get "$d" pr_outcome)" ]]
mv "$F/merged" "$F/before-closed"
pr-steward reconcile "$d"
[[ "$(agent-state get "$d" pr_outcome)" == closed_unmerged ]]
agent-state set "$d" steward=watching pr_outcome=
if CHANGE_RUN="$d" pr-steward reconcile "$d" 2>"$F/err"; then exit 1; fi
grep -q 'PR changed' "$F/err"
[[ "$(agent-state get "$d" pr)" == 2 && -z "$(agent-state get "$d" pr_outcome)" && -z "$(agent-state get "$d" pr_status)" ]]
echo "ok   open stays open, closed stays distinct from merged, reassignment wins over late results"
