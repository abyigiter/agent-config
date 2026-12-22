---
description: Scout traces the symptom, planner ranks root-cause hypotheses with a check each, worker (DeepSeek Flash Nitro) confirms the cause, proves it with a failing test, then fixes it. ships by default (commit, push, PR, PR steward), `noship` stops before the commit; `resume`
---
Follow `~/.claude/commands/debug.md` exactly, reading `$ARGUMENTS` there as: $@

You are in Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Prompt and out files go in the run dir from `agent-state` (Run state in the panes file), with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
