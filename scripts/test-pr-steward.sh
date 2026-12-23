#!/usr/bin/env bash
# Tests for bin/pr-steward reply validation and posting, with fake gh/pi and a local git remote.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
F="$(mktemp -d)"; F="$(cd "$F" && pwd -P)"; trap 'rm -rf "$F"' EXIT
unset AGENT_STATE_RUN HC_TERMINAL_ID HC_AGENT_ROLE
export AGENT_STATE_DIR="$F/state"
mkdir -p "$F/bin"

# Fake gh: logs every call to $F/gh.log. The first `pr view` returns the OPEN snapshot, later ones CLOSED.
# A resolve mutation for the thread named in $F/fail-resolve returns a GraphQL error (exit 0, like gh).
cat >"$F/bin/gh" <<'EOF'
#!/usr/bin/env bash
log() { printf '%s\n' "$*" >>"$FAKE/gh.log"; }
case "$1" in
  api)
    if [[ "$2" == user ]]; then echo me; exit 0; fi
    if [[ "$2" == graphql ]]; then
      if [[ "$*" == *resolveReviewThread* ]]; then
        log "resolve $*"
        if [[ -f "$FAKE/fail-resolve" ]] && [[ "$*" == *"t=$(<"$FAKE/fail-resolve")"* ]]; then
          echo '{"errors":[{"message":"resolve boom"}]}'; exit 0
        fi
        echo '{"data":{"resolveReviewThread":{"thread":{"id":"THREAD1"}}}}'; exit 0
      fi
      log "threads-query"
      cat "$FAKE/threads.json"; exit 0
    fi
    if [[ "$2" == -X ]]; then
      log "post $*"
      if [[ -f "$FAKE/fail-post" ]]; then echo "post boom" >&2; exit 1; fi
      exit 0
    fi
    ;;
  pr)
    if [[ "$2" == view ]]; then
      log "pr-view"
      if [[ -f "$FAKE/viewed" ]]; then cat "$FAKE/snap-closed.json"; else : >"$FAKE/viewed"; cat "$FAKE/snap.json"; fi
      exit 0
    fi
    ;;
esac
echo "unexpected gh: $*" >&2; exit 1
EOF

# Fake pi: writes a valid steward report to stdout and copies the pre-configured replies into the round dir.
cat >"$F/bin/pi" <<'EOF'
#!/usr/bin/env bash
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

# Git fixtures: a remote and a clean clone on main (the branch the snapshot reports).
mkdir -p "$F/remote"
(cd "$F/remote" && git init -q -b main && git -c user.email=t@t -c user.name=t commit -q --allow-empty -m init)
git clone -q "$F/remote" "$F/work"
sha="$(git -C "$F/work" rev-parse HEAD)"
cat >"$F/snap.json" <<EOF
{"state":"OPEN","headRefName":"main","headRefOid":"$sha","statusCheckRollup":[],"number":1,"url":"https://github.com/o/r/pull/1"}
EOF
cat >"$F/snap-closed.json" <<EOF
{"state":"CLOSED","headRefName":"main","headRefOid":"$sha","statusCheckRollup":[],"number":1,"url":"https://github.com/o/r/pull/1"}
EOF
cat >"$F/threads.json" <<'EOF'
{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[
{"id":"THREAD1","isResolved":false,"comments":{"nodes":[{"databaseId":101,"author":{"login":"alice"},"body":"fix this","path":"a.txt","line":1,"url":"https://x"}]}},
{"id":"THREAD2","isResolved":false,"comments":{"nodes":[{"databaseId":202,"author":{"login":"bob"},"body":"fix that","path":"b.txt","line":2,"url":"https://x"}]}}
]}}}}}
EOF

watch() {
  rm -f "$F/gh.log" "$F/viewed" "$F/fail-resolve" "$F/fail-post" "$F/replies.json"
  d="$("$here/bin/agent-state" run implement "steward test")"
  "$here/bin/agent-state" set "$d" pr=1 steward_cwd="$F/work"
  [[ -z "${1:-}" ]] || printf '%s\n' "$1" >"$F/replies.json"
  [[ -z "${2:-}" ]] || echo THREAD2 >"$F/$2"
  PATH="$F/bin:$PATH" FAKE="$F" FAKE_REPLIES_PATH="$d/steward/round-1/replies.json" \
    PR_STEWARD_POLL=1 "$here/bin/pr-steward" watch "$d"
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
