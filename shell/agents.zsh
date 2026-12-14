# Sourced from ~/.zshrc by install.sh. Herdr starts agents with `zsh -lic`, so these apply there too.
# Antigravity and the Cursor CLI ask to trust every new folder: trust it first (bin/agent-trust).
# agy also goes through agy-title, so Herdr's sidebar shows its conversation title.
agy() { agent-trust; agy-title "$@" }
cursor-agent() { agent-trust; command cursor-agent "$@" }
agent() { agent-trust; command agent "$@" }
