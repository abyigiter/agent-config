#!/usr/bin/env zsh
# One-shot setup for a new Mac: installs the tools this repo drives, links the config,
# and asks for the two secrets (Claude login, OpenRouter key). Safe to re-run: every
# step skips what is already there.
#   ./setup.sh           install what's missing, link config, log in
#   ./setup.sh --check   only report what's installed and logged in
set -euo pipefail

repo_dir="${0:A:h}"
check_only=0
[[ "${1:-}" == "--check" ]] && check_only=1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

say()  { print -P "%F{blue}==>%f $*"; }
ok()   { print -P "  %F{green}ok%f   $*"; }
miss() { print -P "  %F{yellow}todo%f $*"; }
has()  { command -v "$1" >/dev/null 2>&1; }

pi_key_set() {
  [[ -f "$HOME/.pi/agent/auth.json" ]] && /usr/bin/python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
sys.exit(0 if (d.get("openrouter") or {}).get("key") else 1)' "$HOME/.pi/agent/auth.json"
}

report() {
  say "Status"
  for c in brew gh node claude pi codex agy cursor-agent herdr-app hc ego-browser hc-agent; do
    if has "$c"; then ok "$c"; else miss "$c"; fi
  done
  if has claude && claude auth status >/dev/null 2>&1; then ok "claude logged in"; else miss "claude login: claude auth login"; fi
  if has gh && gh auth status >/dev/null 2>&1; then ok "gh logged in"; else miss "gh login: gh auth login"; fi
  if has codex && codex login status >/dev/null 2>&1; then ok "codex logged in (Pi planner, GPT-6.3 Astra)"; else miss "Codex CLI: install it and codex login; Pi planner uses it first"; fi
  if has agy && agy usage >/dev/null 2>&1; then ok "agy logged in (Pi planner/reviewer)"; else miss "Antigravity CLI (agy): install it and log in; Pi planner and reviewer use it first"; fi
  if has cursor-agent && cursor-agent status 2>/dev/null | grep -q 'Logged in'; then ok "cursor-agent logged in (fallback when agy is out)"; else miss "Cursor CLI: install it and cursor-agent login; fallback for Pi planner and reviewer"; fi
  if pi_key_set; then ok "OpenRouter key in ~/.pi/agent/auth.json"; else miss "OpenRouter key: ./setup.sh asks for it"; fi
  [[ ":$PATH:" == *":$HOME/.local/bin:"* ]] && grep -qs '.local/bin' "$HOME/.zprofile" "$HOME/.zshrc" \
    && ok "~/.local/bin on PATH" || miss "~/.local/bin on PATH in ~/.zprofile"
}

if (( check_only )); then report; exit 0; fi
[[ "$(uname -s)" == Darwin ]] || { print -u2 "setup.sh supports macOS only"; exit 1; }

say "Xcode command line tools (git, python3)"
if xcode-select -p >/dev/null 2>&1; then ok "installed"; else
  xcode-select --install || true
  print "  Finish the Xcode tools dialog, then run ./setup.sh again."; exit 1
fi

say "Homebrew"
if has brew; then ok "installed"; else
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  eval "$(/opt/homebrew/bin/brew shellenv)"
fi

say "gh, node, jq"
for f in gh node jq; do has "$f" && ok "$f" || brew install "$f"; done

say "Claude Code"
has claude && ok "$(claude --version)" || curl -fsSL https://claude.ai/install.sh | bash

say "Pi"
has pi && ok "pi $(pi --version 2>/dev/null)" || curl -fsSL https://pi.dev/install.sh | sh

say "Herdr app (and herdr-core / hc)"
has herdr-app && ok "$(herdr-app --version)" || curl -fsSL https://releases.herdr.dev/app/install.sh | sh

say "~/.local/bin on PATH"
if grep -qs '.local/bin' "$HOME/.zprofile" "$HOME/.zshrc"; then ok "already in your shell profile"; else
  print 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zprofile"; ok "added to ~/.zprofile"
fi

say "Link this repo's config (install.sh)"
"$repo_dir/install.sh"

say "OpenRouter key (Pi, and every pane that runs pi)"
if pi_key_set; then ok "already set"; else
  key="${OPENROUTER_API_KEY:-}"
  [[ -n "$key" ]] || { print -n "  Paste your OpenRouter API key (input hidden): "; read -rs key; print; }
  [[ -n "$key" ]] || { print -u2 "  no key given; re-run ./setup.sh to add it"; exit 1; }
  mkdir -p "$HOME/.pi/agent"
  KEY="$key" /usr/bin/python3 -c '
import json, os, sys
p = sys.argv[1]
d = json.load(open(p)) if os.path.exists(p) else {}
d["openrouter"] = {"type": "api_key", "key": os.environ["KEY"]}
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f: json.dump(d, f, indent=2)' "$HOME/.pi/agent/auth.json"
  chmod 600 "$HOME/.pi/agent/auth.json"; unset key
  ok "saved to ~/.pi/agent/auth.json (mode 600)"
fi

say "Logins"
claude auth status >/dev/null 2>&1 && ok "claude" || claude auth login
gh auth status >/dev/null 2>&1 && ok "gh" || gh auth login

say "Pi packages (first start installs the ones in pi/settings.json)"
pi --provider openrouter --model deepseek/deepseek-v4.1-flash-1214 --thinking low -p "Reply OK only." 2>/dev/null | tail -1 | grep -q OK \
  && ok "pi answers through OpenRouter" || miss "pi did not answer: check the OpenRouter key and ZDR settings"

report
print
print "Left for you:"
print "  1. ego lite (browser for /verify): install from https://lite.ego.app/ and finish its onboarding; it adds ego-browser."
print "  2. Open Herdr (herdr-app) and run claude or pi inside it so workflow roles run as live Herdr helpers (open them from the agents list)."
print "  3. Machine-local MCPs, if you use them: ~/.pi/agent/mcp.json and ~/.config/opencode/*.token (see README)."
