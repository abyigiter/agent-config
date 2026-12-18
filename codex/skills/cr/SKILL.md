---
name: cr
description: "Code review from Codex: reviewer (GPT-6.3 Astra, then Gemini 4 Neon via agy, Cursor, DeepSeek V4 Pro) reviews the PR, the main session posts ONE review with inline comments. Args: [level] <PR>, level low|medium|high|xhigh (default high). Only when I type $cr (Codex has no /cr command; skills run with $cr)."
---
Follow `~/.pi/agent/prompts/cr.md` exactly, reading `$@` there as the text after `cr` in my message. That file is self-contained: no Claude roles.

You are in Codex, so:
- Use the **Codex column** of `~/.claude/workflow-panes.md`: the Pi column, except the reviewer command is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level <level>]` (GPT-6.3 Astra first; the rest is the fallback chain).
- Panes via `hc-agent` in Herdr when `HC_TERMINAL_ID` is set, otherwise its fallback (`role-agent reviewer ... -p "<task>"`).
- Run role commands, `gh` and `git fetch` outside the sandbox: they need the network and `~/.agents`.
- Post the review the way that file says: ONE review, inline comments, then check it landed.
