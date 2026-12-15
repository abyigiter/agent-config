# Sourced from ~/.zshrc by install.sh. Herdr starts agents with `zsh -lic`, so these apply there too.
# Antigravity and the Cursor CLI ask to trust every new folder: trust it first (bin/agent-trust).
# agy also goes through agy-title, so Herdr's sidebar shows its conversation title.
# Interactive agy skips permission prompts: its auto-run safety check stops workflows on every long
# command. AGENTS.md still makes it ask before prod, destructive or secret actions. Role panes
# (bin/role-agent) keep their read-only allow list. `command agy` runs it with prompts.
agy() { agent-trust; agy-title --dangerously-skip-permissions "$@" }
cursor-agent() { agent-trust; command cursor-agent "$@" }
agent() { agent-trust; command agent "$@" }
