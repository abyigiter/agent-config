---
description: "Scout (DeepSeek V4.1 Flash) gathers context, planner (Kimi K3.1 Pro) writes the plan, worker (DeepSeek Flash Nitro) implements, reviewer (DeepSeek V4 Pro) reviews blind, worker fixes (max 2 rounds). `council`: 3 planners; `verify`: browser check"
---
Follow `~/.claude/commands/implement.md` exactly, reading `$ARGUMENTS` there as: $@

You are in Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Put prompt and out files in `/tmp`, names prefixed `pi-` (e.g. `/tmp/pi-implement-worker-prompt.md`); "scratchpad" means `/tmp`.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
