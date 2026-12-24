#!/usr/bin/env bash
# Repo checks run by CI (.github/workflows/ci.yml) and locally: ./scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."
fail=0
files="$(git ls-files --cached --others --exclude-standard '*.sh' 'bin/*')"

echo "== shell"
for f in $files; do
  case "$(head -1 "$f")" in
    *zsh)
      zsh -n "$f" || { echo "FAIL zsh -n $f"; fail=1; }
      # ShellCheck does not parse zsh; in bash mode only real errors count, since
      # zsh-only syntax shows up as parse errors and zsh expands tildes in strings.
      errs="$(shellcheck -s bash -S error -f gcc "$f" 2>/dev/null | grep -vE 'SC(1072|1073|1036|1058|1027|1009)\b' || true)"
      if [[ -n "$errs" ]]; then echo "$errs"; echo "FAIL shellcheck $f"; fail=1; fi
      ;;
    *bash*|*"/sh")
      if ! bash -n "$f" || ! shellcheck -S warning "$f"; then echo "FAIL shellcheck $f"; fail=1; fi
      ;;
    *) continue ;;
  esac
done
echo "shell checked"

echo "== sessions-index"
python3 scripts/test-sessions-index.py || fail=1

echo "== hc-agent"
./scripts/test-hc-agent.sh || fail=1

echo "== agent-state"
./scripts/test-agent-state.sh || fail=1
python3 -B scripts/test-agent-stats.py || fail=1

echo "== agent-run"
./scripts/test-agent-run.sh || fail=1

echo "== agent-queue"
./scripts/test-agent-queue.sh || fail=1
python3 -B scripts/test-factory-dispatch.py || fail=1
python3 -B scripts/test-factory-feature.py || fail=1

echo "== factory scheduler and shipping"
node scripts/test-factory-board.mjs || fail=1
./scripts/test-factory-scheduler.sh || fail=1
./scripts/test-factory-ship.sh || fail=1

echo "== pr-steward"
./scripts/test-pr-steward.sh || fail=1

echo "== role-agent"
python3 -B scripts/test-role-agent.py || fail=1

echo "== role-result"
./scripts/test-role-result.sh || fail=1

echo "== antigravity"
# Each Pi workflow prompt has its Antigravity skill twin.
for p in pi/prompts/*.md; do
  n="$(basename "$p" .md)"
  [[ -f "antigravity/skills/$n/SKILL.md" ]] || { echo "FAIL antigravity/skills/$n/SKILL.md missing (twin of $p)"; fail=1; }
done
echo "checked $(find pi/prompts -name '*.md' | wc -l) workflow skills"

echo "== skill frontmatter"
for d in skills/*/; do
  name="$(basename "$d")"
  f="${d}SKILL.md"
  if [[ ! -f "$f" ]]; then echo "FAIL $d has no SKILL.md"; fail=1; continue; fi
  if [[ "$(head -1 "$f")" != "---" ]]; then echo "FAIL $f: no frontmatter"; fail=1; continue; fi
  fm="$(awk 'NR>1 && /^---[[:space:]]*$/ {exit} NR>1 {print}' "$f")"
  n="$(printf '%s\n' "$fm" | sed -n 's/^name:[[:space:]]*//p' | head -1 | tr -d '"'"'")"
  desc="$(printf '%s\n' "$fm" | sed -n 's/^description:[[:space:]]*//p' | head -1)"
  [[ -n "$n" ]] || { echo "FAIL $f: missing name"; fail=1; }
  [[ -n "$desc" ]] || { echo "FAIL $f: missing description"; fail=1; }
  [[ -z "$n" || "$n" == "$name" ]] || { echo "FAIL $f: name '$n' != folder '$name'"; fail=1; }
done
echo "checked $(find skills -mindepth 1 -maxdepth 1 -type d | wc -l) skills"

echo "== leak grep"
# Employer, internal, and machine-specific identifiers that must not be in this public repo.
patterns=(
  'polygon'
  'omsx'
  '\bbpn\b'
  'polygon\.technology'
  'grafanacloud-[a-z]+'
  '\bC0[A-Z0-9]{8,}\b'
  '/Users/[a-z]'
  '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
  'ghp_[A-Za-z0-9]{20,}'
  'github_pat_[A-Za-z0-9_]{20,}'
  'sk-or-v1-[A-Za-z0-9]{20,}'
  'xox[abpr]-[A-Za-z0-9-]{10,}'
)
# agent-usage and pane-menu are vendored third-party code (herdr/mods/*/SOURCE.md); their own words (add_polygon, /Users/me) are not ours.
joined="$(IFS='|'; echo "${patterns[*]}")"
if git grep --untracked -nIiE "$joined" -- . ':!scripts/check.sh' ':!local' ':!herdr/mods/agent-usage' ':!herdr/mods/pane-menu'; then
  echo "FAIL leak patterns found above"; fail=1
else
  echo "ok   no leak patterns"
fi

exit "$fail"
