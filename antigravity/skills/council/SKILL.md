---
name: council
description: "Three blind planners (GPT-6.3 Astra, Gemini 4 Neon, Kimi K3.1 Pro) answer a plan or decision question in parallel panes; the main session merges them into one plan or decision memo. Only when I type /council."
---
Follow `~/.claude/commands/council.md` exactly, reading `$ARGUMENTS` there as the text after `/council` in my message.

You are in Antigravity, which runs the same roles as Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Members are `astra`, `neon` and `kimi` (role names `planner-astra`, `planner-neon`, `planner-kimi`), with the Pi planner commands from the Council table, not `opus`, `deepseek`, `kimi`.
- Prompt and out files go in the run dir from `agent-state` (Run state in the panes file), with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
- Run role commands in the terminal as written; they need the network and `~/.agents`, so outside the sandbox. Your terminal is not a Herdr pane unless Antigravity was started from one (`HC_TERMINAL_ID` set), so roles normally use the Pi fallback.
