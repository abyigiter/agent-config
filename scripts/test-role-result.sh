#!/usr/bin/env bash
# Tests for bin/role-result. Needs python3.
# shellcheck disable=SC2034,SC2294  # variables are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fails=0 nl=$'\n'
check() { local name="$1"; shift; if eval "$@"; then echo "ok   $name"; else echo "FAIL $name"; fails=1; fi; }
# res <json>: a report ending in that result block; rr [field]: role-result on it, sets rc and out
res() { printf 'Report prose.\n\n```json\n%s\n```\n' "$1" >"$T/out.md"; }
rr() { rc=0; out="$("$here/bin/role-result" "$T/out.md" "$@" 2>"$T/err")" || rc=$?; }

res '{"role":"worker","status":"ok","files":["a.go","b.go"],"ac":[{"id":"AC1","pass":true},{"id":"AC2","pass":false}],"learned":"x"}'
rr status; check "valid result: prints a field" '[[ $rc == 0 && $out == ok ]]'
rr files; check "files: one path per line" '[[ $out == "a.go${nl}b.go" ]]'
rr ac; check "ac: <id> pass|fail per line" '[[ $out == "AC1 pass${nl}AC2 fail" ]]'
rr; check "no field: one json line, missing fields filled" '[[ $rc == 0 && $out == *"\"blocker\": \"\""* ]]'
res '{"role":"reviewer","status":"ok","verdict":"BLOCK"}'; rr verdict
check "reviewer verdict" '[[ $rc == 0 && $out == BLOCK ]]'
res '{"role":"reviewer","status":"ok"}'; rr
check "reviewer without verdict: exit 2" '[[ $rc == 2 ]]'
res '{"role":"worker","status":"blocked"}'; rr
check "blocked without blocker: exit 2" '[[ $rc == 2 ]]'
res '{"role":"worker","status":"done"}'; rr
check "unknown status: exit 2" '[[ $rc == 2 ]]'
res '{"role":"worker", bad'; rr
check "invalid json: exit 2 with the reason" '[[ $rc == 2 ]] && grep -q "invalid json" "$T/err"'
printf 'no block\nBlocked: none\n' >"$T/out.md"; rr
check "no block: exit 2" '[[ $rc == 2 ]] && grep -q "no fenced json block" "$T/err"'
printf '```json\n{"role":"scout","status":"error","blocker":"old"}\n```\nmore\n```json\n{"role":"scout","status":"ok"}\n```\nBlocked: none\n' >"$T/out.md"; rr status
check "the last block is the result" '[[ $out == ok ]]'

exit "$fails"
