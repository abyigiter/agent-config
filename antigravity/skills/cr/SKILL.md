---
name: cr
description: "Code review with Pi agents: reviewer (Gemini 4 Neon via agy, then Cursor, then DeepSeek V4 Pro) reviews the PR, the main session posts ONE review with inline comments. Args: [level] <PR>, level low|medium|high|xhigh (default high). Only when I type /cr."
---
Follow `~/.pi/agent/prompts/cr.md` exactly, reading `$@` there as the text after `/cr` in my message. That file is self-contained: Pi roles, no Claude.

You are in Antigravity, which runs the same roles as Pi, so:
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
- Run role commands in the terminal as written; they need the network and `~/.agents`, so outside the sandbox. Your terminal is not a Herdr pane unless Antigravity was started from one (`HC_TERMINAL_ID` set), so roles normally use the Pi fallback.
