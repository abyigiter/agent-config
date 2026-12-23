#!/usr/bin/env zsh
set -euo pipefail

repo_dir="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.claude/skills" "$HOME/.codex/skills" "$HOME/.agents/skills" "$HOME/.cursor/rules" "$HOME/.config/opencode" "$HOME/.pi/agent"

if [[ -f "$repo_dir/local/AGENTS.append.md" ]]; then
  combined="$HOME/.agents/AGENTS.combined.md"
  cat "$repo_dir/AGENTS.md" "$repo_dir/local/AGENTS.append.md" > "$combined"
  ln -sfn "$combined" "$HOME/AGENTS.md"
  ln -sfn "$combined" "$HOME/.claude/AGENTS.md"
  ln -sfn "$combined" "$HOME/.codex/AGENTS.md"
  ln -sfn "$combined" "$HOME/.config/opencode/AGENTS.md"
else
  ln -sfn "$repo_dir/AGENTS.md" "$HOME/AGENTS.md"
  ln -sfn "$repo_dir/.claude/AGENTS.md" "$HOME/.claude/AGENTS.md"
  ln -sfn "$repo_dir/.codex/AGENTS.md" "$HOME/.codex/AGENTS.md"
  ln -sfn "$repo_dir/AGENTS.md" "$HOME/.config/opencode/AGENTS.md"
fi

ln -sf "$repo_dir/CLAUDE.md" "$HOME/CLAUDE.md"
ln -sf "$repo_dir/.claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
ln -sfn "$repo_dir/SOUL.md" "$HOME/.claude/SOUL.md"
ln -sfn "$repo_dir/SOUL.md" "$HOME/.codex/SOUL.md"
mkdir -p "$HOME/.local/bin"
ln -sfn "$repo_dir/bin/hc-agent" "$HOME/.local/bin/hc-agent"
rm -f "$HOME/.local/bin/hc-grid"  # removed: roles have no pane, so no grid
ln -sfn "$repo_dir/bin/role-agent" "$HOME/.local/bin/role-agent"
ln -sfn "$repo_dir/bin/agent-state" "$HOME/.local/bin/agent-state"
ln -sfn "$repo_dir/bin/agent-run" "$HOME/.local/bin/agent-run"
ln -sfn "$repo_dir/bin/agent-queue" "$HOME/.local/bin/agent-queue"
ln -sfn "$repo_dir/bin/pr-steward" "$HOME/.local/bin/pr-steward"
ln -sfn "$repo_dir/bin/agent-stats" "$HOME/.local/bin/agent-stats"
ln -sfn "$repo_dir/bin/factory-board" "$HOME/.local/bin/factory-board"
ln -sfn "$repo_dir/bin/role-result" "$HOME/.local/bin/role-result"
ln -sfn "$repo_dir/bin/agy-title" "$HOME/.local/bin/agy-title"
ln -sfn "$repo_dir/bin/agent-trust" "$HOME/.local/bin/agent-trust"
ln -sfn "$repo_dir/bin/pr-worktree" "$HOME/.local/bin/pr-worktree"
ln -sfn "$repo_dir/bin/sessions-index" "$HOME/.local/bin/sessions-index"
ln -sfn "$repo_dir/bin/trim-test-output" "$HOME/.local/bin/trim-test-output"
ln -sfn "$repo_dir/bin/route-hint" "$HOME/.local/bin/route-hint"
# Herdr mods (review-queue, ai-spend, sessions, factory, and agent-usage and pane-menu vendored from herdr-powertools):
# copied, not linked, because Herdr skips symlinked mod folders. Herdr hot-reloads them; rerun install.sh after editing.
if [[ -d "$HOME/.config/herdr-app/mods" ]]; then
  for m in "$repo_dir/herdr/mods/"*(/); do
    mkdir -p "$HOME/.config/herdr-app/mods/${m:t}"
    rsync -a --exclude keys.json --exclude '*.md' --exclude LICENSE --exclude NOTICE "$m/" "$HOME/.config/herdr-app/mods/${m:t}/"
  done
  # A mod's keys.json binds its shortcut (agent-usage: cmd-shift-u) unless that key is already taken. pane-menu
  # becomes the right-click menu of the main layout unless that layout already names another.
  python3 - "$repo_dir/herdr/mods" "$HOME/.config/herdr-app" <<'PY'
import json, os, sys, glob
mods, home = sys.argv[1], sys.argv[2]
kp = os.path.join(home, "keys.json")
keys = json.load(open(kp)) if os.path.exists(kp) else {}
changed = False
for f in glob.glob(os.path.join(mods, "*", "keys.json")):
    for scope, binds in json.load(open(f)).items():
        for k, v in binds.items():
            if k not in keys.setdefault(scope, {}):
                keys[scope][k] = v; changed = True
if changed:
    json.dump(keys, open(kp, "w"), indent=2)
lp = os.path.join(home, "layouts", "main.json")
if os.path.exists(lp):
    lay = json.load(open(lp))
    if "terminal_menu" not in lay:
        lay["terminal_menu"] = "pane-menu"
        json.dump(lay, open(lp, "w"), indent=2)
PY
  command -v codeburn >/dev/null || print "install.sh: the ai-spend Herdr mod needs codeburn: npm i -g codeburn"
  command -v node >/dev/null || print "install.sh: the agent-usage Herdr mod needs Node.js 18+"
fi
# Auto Title (github.com/kryptamine/herdr-auto-title) names Herdr tabs and panes we leave unnamed, from the branch,
# process or agent session topic; names we set (queue tabs, role panes) stay ours. Built from a pinned commit, never a
# downloaded binary, then run as a login service (desktop install). Config: herdr/auto-title/config.env.
at_rev=95e025d4a834027f1bd537029603b243a999ecee
at_src="$HOME/.local/share/agent-config/herdr-auto-title"
mkdir -p "${at_src:h}"
mkdir -p "$HOME/.config/herdr-auto-title"
ln -sfn "$repo_dir/herdr/auto-title/config.env" "$HOME/.config/herdr-auto-title/config.env"
if [[ -d "$HOME/.config/herdr-app" ]] && command -v go >/dev/null; then
  if [[ "$(cat "$at_src/.built" 2>/dev/null)" != "$at_rev" ]]; then
    [[ -d "$at_src/.git" ]] || git clone -q https://github.com/kryptamine/herdr-auto-title.git "$at_src"
    git -C "$at_src" fetch -q origin && git -C "$at_src" checkout -q "$at_rev" \
      && (cd "$at_src" && go build -o herdr-auto-title ./cmd/herdr-auto-title) \
      && "$at_src/herdr-auto-title" desktop install >/dev/null \
      && print -r -- "$at_rev" > "$at_src/.built" \
      || print -u2 "install.sh: Auto Title build or install failed; see $at_src"
  fi
elif [[ -d "$HOME/.config/herdr-app" ]]; then
  print "install.sh: Auto Title needs Go to build: brew install go"
fi
# Per-repo workflow state and memory live here, never inside a repo.
mkdir -p "$HOME/.agents/repos"
if git -C "$HOME/.agents/repos" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  print -u2 "install.sh: ~/.agents is inside a git work tree; agent-state refuses to write there"
fi
mkdir -p "$HOME/.claude/agents" "$HOME/.claude/commands"
ln -sfn "$repo_dir/.claude/agents/"*.md "$HOME/.claude/agents/"
# Role prompts without frontmatter, for --append-system-prompt <file> (pi) and
# --append-system-prompt-file (claude): role commands need no $(...), which agents' allow rules cannot match.
mkdir -p "$HOME/.agents/roles"
for f in "$repo_dir/.claude/agents/"*.md; do sed '1,/^---$/d' "$f" > "$HOME/.agents/roles/${f:t}"; done
ln -sfn "$repo_dir/.claude/commands/"*.md "$HOME/.claude/commands/"
ln -sfn "$repo_dir/.claude/workflow-panes.md" "$HOME/.claude/workflow-panes.md"

link_skill() {
  local src="$1"
  local name="$2"
  local root dest
  # A skill name is one path segment, so dest is always a direct child of a skills dir.
  if [[ -z "$src" || -z "$name" || "$name" == */* || "$name" == . || "$name" == .. ]]; then
    print -u2 "install.sh: refusing to link skill with unsafe name: ${(q)name}"
    return 1
  fi
  for root in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.codex/skills"; do
    dest="$root/$name"
    if [[ -e "$dest" && ! -L "$dest" ]]; then
      rm -rf -- "$dest"
    fi
    ln -sfn "$src" "$dest"
  done
}

for src in "$repo_dir"/skills/*/; do
  [[ -f "$src/SKILL.md" ]] || continue
  link_skill "${src%/}" "$(basename "$src")"
done
# skill-inject was removed: drop its old links.
rm -f "$HOME/.local/bin/skill-inject" "$HOME/.agents/skill-triggers.json"

if [[ -d "$repo_dir/local/skills" ]]; then
  for s in "$repo_dir/local/skills"/*; do
    [[ -d "$s" ]] || continue
    link_skill "$s" "$(basename "$s")"
  done
fi

# Keep Claude/Codex copies in lockstep with AGENTS.md for clones that have no local overlay.
sync_agents_copy() {
  local dest="$1"
  cmp -s "$repo_dir/AGENTS.md" "$dest" && return 0
  cp "$repo_dir/AGENTS.md" "$dest"
}
sync_agents_copy "$repo_dir/.claude/AGENTS.md"
sync_agents_copy "$repo_dir/.codex/AGENTS.md"

for f in "$repo_dir"/cursor/rules/*.mdc "$repo_dir"/local/cursor/rules/*.mdc(N); do
  [[ -f "$f" ]] || continue
  ln -sfn "$f" "$HOME/.cursor/rules/$(basename "$f")"
done

if [[ -d "$HOME/wiki" ]]; then
  ln -sfn "$repo_dir/cursor/rules/wiki.mdc" "$HOME/wiki/AGENTS.md"
fi

# Plugin cache re-applies on update. Re-run install after a GitLab/Granola plugin bump.
for f in "$HOME/.cursor/plugins/cache/cursor-public/gitlab/"*/rules/gitlab-workflow.mdc(N) \
         "$HOME/.cursor/plugins/cache/cursor-public/granola/"*/rules/check-meeting-context.mdc(N); do
  [[ -f "$f" ]] || continue
  perl -i -pe 's/^alwaysApply: true$/alwaysApply: false/' "$f"
done

# ── OpenCode ─────────────────────────────────────────────────────────
ln -sfn "$repo_dir/opencode/opencode.json" "$HOME/.config/opencode/opencode.json"
for t in bruin lightdash allium; do
  [[ -f "$HOME/.config/opencode/$t.token" ]] || echo "  OpenCode $t MCP needs a token: put it in ~/.config/opencode/$t.token (chmod 600)"
done

# ── Pi ───────────────────────────────────────────────────────────────
ln -sfn "$repo_dir/pi/settings.json" "$HOME/.pi/agent/settings.json"
mkdir -p "$HOME/.pi/agent/themes"
ln -sfn "$repo_dir/pi/themes/"*.json "$HOME/.pi/agent/themes/"
ln -sfn "$repo_dir/pi/keybindings.json" "$HOME/.pi/agent/keybindings.json"
ln -sfn "$repo_dir/pi/models.json" "$HOME/.pi/agent/models.json"
mkdir -p "$HOME/.pi/agent/prompts"
ln -sfn "$repo_dir/pi/prompts/"*.md "$HOME/.pi/agent/prompts/"
mkdir -p "$HOME/.pi/agent/extensions"
ln -sfn "$repo_dir/pi/extensions/"*.ts "$HOME/.pi/agent/extensions/"

# ── Codex workflow skills ─────────────────────────────────────────────
# /cr and /implement for Codex (codex/skills), linked only into ~/.codex/skills. Never replaces a real folder of yours.
for src in "$repo_dir"/codex/skills/*(/N); do
  dest="$HOME/.codex/skills/${src:t}"
  if [[ -e "$dest" && ! -L "$dest" ]]; then
    print -u2 "install.sh: skipping $dest: not a link"
    continue
  fi
  ln -sfn "$src" "$dest"
done

# ── Antigravity ──────────────────────────────────────────────────────
# Only when Antigravity is installed. Never replaces a real file or folder of yours.
if [[ -d "$HOME/.gemini" ]]; then
  mkdir -p "$HOME/.gemini/config/rules" "$HOME/.gemini/config/skills"
  for src in "$repo_dir"/antigravity/rules/*.md "$repo_dir"/antigravity/skills/*(/); do
    case "$src" in */rules/*) dest="$HOME/.gemini/config/rules/${src:t}" ;; *) dest="$HOME/.gemini/config/skills/${src:t}" ;; esac
    if [[ -e "$dest" && ! -L "$dest" ]]; then
      print -u2 "install.sh: skipping $dest: not a link"
      continue
    fi
    ln -sfn "$src" "$dest"
  done
fi

# ── Safety net ───────────────────────────────────────────────────────
# Agents skip permission prompts (agy) or run alone in panes, so CC Safety Net (installed with Pi as
# npm:cc-safety-net) hard-blocks destructive commands in Pi, Antigravity, Codex and Cursor. Its
# built-in rules cover git/rm/secrets; safety-net/agent-config adds push to main, gh pr merge and
# cluster/cloud writes. Copied, not linked: the safety net refuses symlinked rule files.
sn_js="$HOME/.pi/agent/npm/node_modules/cc-safety-net/dist/bin/cc-safety-net.js"
if [[ -f $sn_js ]] && command -v node >/dev/null; then
  mkdir -p "$HOME/.cc-safety-net/rules/agent-config"
  cp "$repo_dir/safety-net/agent-config/rulebook.json" "$HOME/.cc-safety-net/rules/agent-config/rulebook.json"
  python3 - "$HOME/.cc-safety-net/rules/rule.json" <<'PY2'
import json, os, sys
p = sys.argv[1]
d = json.load(open(p)) if os.path.exists(p) else {"version": 1}
rules = d.setdefault("rules", [])
if "agent-config" not in rules:
    rules.append("agent-config")
    json.dump(d, open(p, "w"), indent=2)
PY2
  # Install each agent's hook once per safety-net version. Re-running the installer rewrites the plugin
  # files, and Codex then asks to approve the hook again ("plugin contents changed").
  sn_ver="$(node -p 'require(process.argv[1]).version' "${sn_js:h:h:h}/package.json" 2>/dev/null)"
  sn_stamp() {  # sn_stamp <agent> <flag> <binary>
    command -v "$3" >/dev/null || return 0
    local f="$HOME/.cc-safety-net/.installed-$1"
    [[ -n "$sn_ver" && "$(cat "$f" 2>/dev/null)" == "$sn_ver" ]] && return 0
    node "$sn_js" install "$2" >/dev/null && [[ -n "$sn_ver" ]] && print -r -- "$sn_ver" > "$f"
  }
  sn_stamp agy --agy-cli agy
  sn_stamp codex --codex codex
  sn_stamp cursor --cursor cursor-agent
else
  echo "  CC Safety Net not found: install Pi packages (pi/settings.json lists npm:cc-safety-net) and re-run"
fi

# ── Trust ────────────────────────────────────────────────────────────
# Agents should not ask "do you trust this folder?". Claude and Pi: once for all of $HOME.
# Antigravity and Cursor trust exact folders only: shell/agents.zsh (sourced from ~/.zshrc)
# runs agent-trust before agy, cursor-agent and agent.
if [[ -f "$HOME/.claude.json" ]]; then
  python3 - "$HOME" <<'PY' || print -u2 "install.sh: could not set Claude trust for $HOME"
import json, os, sys, tempfile
home = sys.argv[1]; p = os.path.join(home, ".claude.json"); d = json.load(open(p))
proj = d.setdefault("projects", {}).setdefault(home, {})
if not proj.get("hasTrustDialogAccepted"):
    proj["hasTrustDialogAccepted"] = True
    fd, tmp = tempfile.mkstemp(dir=home)
    with os.fdopen(fd, "w") as f: json.dump(d, f, indent=2)
    os.chmod(tmp, 0o600); os.replace(tmp, p)
PY
fi
# Codex: start every session in Full Access (no approval prompts, no sandbox). cc-safety-net
# still blocks destructive commands as a hook. Adds the keys once, above the first [table];
# a value already set in ~/.codex/config.toml is kept.
if [[ -f "$HOME/.codex/config.toml" ]]; then
  python3 - "$HOME/.codex/config.toml" <<'PY' || print -u2 "install.sh: could not set Codex full access"
import os, re, sys, tempfile
p = sys.argv[1]; lines = open(p).read().splitlines(keepends=True)
first = next((i for i, l in enumerate(lines) if l.lstrip().startswith("[")), len(lines))
top = "".join(lines[:first])
add = [f'{k} = "{v}"\n' for k, v in (("approval_policy", "never"), ("sandbox_mode", "danger-full-access"))
       if not re.search(rf"^\s*{k}\s*=", top, re.M)]
if add:
    if first and not lines[first - 1].strip():
        first -= 1
    lines[first:first] = add
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p))
    with os.fdopen(fd, "w") as f: f.write("".join(lines))
    os.chmod(tmp, 0o600); os.replace(tmp, p)
PY
fi
grep -qs 'agent-config/shell/agents.zsh' "$HOME/.zshrc" \
  || print "\nsource ${(q)repo_dir}/shell/agents.zsh  # agent-config/shell/agents.zsh: agent trust, agy title" >> "$HOME/.zshrc"

# Claude Code hooks: bin/trim-test-output (a test run's output is cut to its last 80 lines).
# Also sets autoCompactWindow to 200K for every model (default `auto` waits until ~400K on 1M models).
# Adds the entries to ~/.claude/settings.json once; never touches the rest of the file.
# An existing autoCompactWindow is kept, so `/autocompact` choices win.
if [[ -f "$HOME/.claude/settings.json" ]]; then
  python3 - "$HOME/.claude/settings.json" <<'PY' || print -u2 "install.sh: could not add the hooks to Claude settings"
import json, os, sys, tempfile
p = sys.argv[1]; d = json.load(open(p)); hooks = d.setdefault("hooks", {})
want = [
    ("PreToolUse", "Bash", "trim-test-output"),
    ("UserPromptSubmit", "", "route-hint"),
]
changed = False
# skill-inject was removed: drop its old hooks.
for event in list(hooks):
    for g in hooks[event]:
        keep = [h for h in g.get("hooks", []) if not h.get("command", "").startswith("skill-inject")]
        if len(keep) != len(g.get("hooks", [])): g["hooks"] = keep; changed = True
    hooks[event] = [g for g in hooks[event] if g.get("hooks")]
    if not hooks[event]: del hooks[event]
if "autoCompactWindow" not in d:
    d["autoCompactWindow"] = 200000
    changed = True
for event, matcher, cmd in want:
    groups = hooks.setdefault(event, [])
    if not any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
        groups.append({"matcher": matcher, "hooks": [{"type": "command", "command": cmd, "timeout": 10}]})
        changed = True
if changed:
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p))
    with os.fdopen(fd, "w") as f: json.dump(d, f, indent=2)
    os.chmod(tmp, 0o600); os.replace(tmp, p)
PY
fi

# Drop links into this repo whose target was removed (renamed or deleted workflows, agents, extensions, skills).
for l in "$HOME"/.pi/agent/{agents,prompts,extensions}/*(N@) "$HOME"/.claude/{agents,commands}/*(N@) "$HOME"/{.agents,.claude,.codex}/skills/*(N@) "$HOME"/.gemini/config/{rules,skills}/*(N@); do
  [[ ! -e "$l" && "$(readlink "$l")" == "$repo_dir"/* ]] && rm -f "$l"
done
# Pi already loads ~/AGENTS.md via the cwd chain; a ~/.pi/agent/AGENTS.md copy would double-load.
rm -f "$HOME/.pi/agent/AGENTS.md"
[[ -f "$HOME/.pi/agent/mcp.json" ]] || echo "  Pi MCPs are machine-local: create ~/.pi/agent/mcp.json (not in the repo)"
