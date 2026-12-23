#!/usr/bin/env bash
# Exercise startup recovery with a disposable queue and no external agents.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export AGENT_STATE_DIR="$T/state"
unset HC_TERMINAL_ID AGENT_STATE_RUN
git init -q "$T/repo"
cd "$T/repo"
q="$("$here/bin/agent-state" root)/queue"
export PATH="$T:$here/bin:$PATH"
mkdir -p "$q/leases"
cat >"$T/claude" <<'EOF'
#!/usr/bin/env bash
set -eu
grep -Fx "run=$AGENT_STATE_RUN" "$AGENT_STATE_DIR"/repo/queue/running/* >>"$AGENT_STATE_DIR/launches"
agent-state set "$AGENT_STATE_RUN" status=done
EOF
chmod +x "$T/claude"

for task in live fresh unknown complete before; do
  id="$(agent-queue add "$task")"
  f="$q/running/$id"
  mv "$q/pending/$id" "$f"
  lease="$q/leases/$id.info"
  case "$task" in
    live) echo "pid $$" >"$lease" ;;
    fresh) echo "launching" >"$lease"; continue ;;
    unknown) echo "launching" >"$lease" ;;
    complete)
      d="$(agent-state run "do" "$task")"
      agent-state set "$d" status=blocked
      echo "run=$d" >>"$f"
      echo "launching" >"$lease" ;;
    before) echo "claimed" >"$lease" ;;
  esac
  touch -t 200001010000 "$lease"
done
agent-queue run
agent-queue run
grep -qx live "$q"/running/*
grep -qx fresh "$q"/running/*
grep -qx unknown "$q"/failed/*
grep -qx complete "$q"/blocked/*
grep -qx before "$q"/done/*
[[ "$(wc -l <"$AGENT_STATE_DIR/launches")" -eq 1 ]]
echo "ok   recovery protects live and fresh jobs, files completed and ambiguous jobs, launches only preflight claims once"
