---
description: Address every review comment on your PR. Scout collects, planner triages, worker (DeepSeek Flash Nitro) fixes, main session approves, then commit, push, reply and resolve
---
Follow `~/.claude/commands/fix-pr-reviews.md` exactly, reading `$ARGUMENTS` there as: $@

You are in Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Put prompt and out files in `/tmp`, names prefixed `pi-` (e.g. `/tmp/pi-fix-pr-reviews-worker-prompt.md`); "scratchpad" means `/tmp`.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
