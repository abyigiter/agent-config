#!/usr/bin/env bash
# Tests for bin/agent-run with a fake claude/pi. Needs zsh and git.
# shellcheck disable=SC2034,SC2294  # variables are read in the eval strings of check
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export AGENT_STATE_DIR="$T/state" HOME="$T"
unset AGENT_STATE_RUN AGENT_RUN_PROVIDER FACTORY_CLAIM CODEX_THREAD_ID PI_CODING_AGENT
fails=0
check() { local name="$1"; shift; if eval "$@"; then echo "ok   $name"; else echo "FAIL $name"; fails=1; fi; }
mkdir -p "$T/bin" "$T/repo"
(cd "$T/repo" && git init -q && git -c user.email=t@t -c user.name=t commit -q --allow-empty -m init)
# The fake main session records its argv, sets FAKE_STATUS (if any) on the run dir and writes a report.
for c in claude pi; do
  cat >"$T/bin/$c" <<EOF
#!/usr/bin/env bash
echo "$c \$*" >"\$AGENT_STATE_RUN/argv"
[[ -z "\$FAKE_STATUS" ]] || "$here/bin/agent-state" set "\$AGENT_STATE_RUN" status="\$FAKE_STATUS"
echo "report from $c" >"\$AGENT_STATE_RUN/report.md"
EOF
done
chmod +x "$T/bin"/*
# ar <status> <args...>: agent-run in the repo; sets rc, dir (its first stdout line) and out
ar() {
  rc=0; out="$(cd "$T/repo" && PATH="$T/bin:$PATH" FAKE_STATUS="$1" zsh "$here/bin/agent-run" "${@:2}" 2>/dev/null)" || rc=$?
  dir="$(head -1 <<<"$out")"
}

ar "done" implement "Add a flag" ship
check "done: exit 0, prints the run dir and report" '[[ $rc == 0 && -f "$dir/state.md" && $out == *"report from claude"* ]]'
check "claude -p gets the workflow, task and flags" '[[ "$(cat "$dir/argv")" == "claude -p /implement Add a flag ship --permission-mode auto" ]]'
ar blocked --pi debug "It crashes"
check "blocked: exit 4; --pi runs pi -p" '[[ $rc == 4 && "$(cat "$dir/argv")" == "pi -p /debug It crashes" ]]'
ar "" implement "No status"
check "status never set: exit 1" '[[ $rc == 1 ]]'
check "missing status marks the standalone run failed" '[[ "$("$here/bin/agent-state" get "$dir" status)" == failed ]]'
# Literal workflow arguments after -- are preserved, not consumed as declarations.
ar "done" implement "literal" -- --files literal
check "--files after -- stays a workflow argument" '[[ "$(cat "$dir/argv")" == "claude -p /implement literal --files literal --permission-mode auto" ]]'
# A standalone --provider contradicting the launcher is rejected before any launch.
rc=0; spoof_err="$(cd "$T/repo" && PATH="$T/bin:$PATH" zsh "$here/bin/agent-run" implement "spoof" --provider unknown 2>&1 >/dev/null)" || rc=$?
check "standalone --provider unknown cannot launch the claude backend" '[[ $rc == 2 && "$spoof_err" == *"conflicts with the claude launcher"* ]]'
printf '{"global":1,"per_repo":1}\n' > "$AGENT_STATE_DIR/factory.json"
rc=0; out2="$(cd "$T/repo" && PATH="$T/bin:$PATH" FAKE_STATUS="done" zsh "$here/bin/agent-run" implement "after" 2>/dev/null)" || rc=$?
d2="$(head -1 <<<"$out2")"
check "the released slot admits the next run at capacity one" '[[ $rc == 0 && "$("$here/bin/agent-state" get "$d2" status)" == done ]]'

exit "$fails"
