---
description: Three blind planners (GPT-6.3 Astra, Gemini 4 Neon, Kimi K3.1 Pro) answer a plan or decision question in parallel panes; the main session merges them into one plan or decision memo
---
Follow `~/.claude/commands/council.md` exactly, reading `$ARGUMENTS` there as: $@

You are in Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Members are `astra`, `neon` and `kimi` (role names `planner-astra`, `planner-neon`, `planner-kimi`), with the Pi planner commands from the Council table, not `opus`, `deepseek`, `kimi`.
- Put prompt and out files in `/tmp`, names prefixed `pi-` (e.g. `/tmp/pi-council-worker-prompt.md`); "scratchpad" means `/tmp`.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
