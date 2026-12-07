---
description: Read-only check of devops/ArgoCD manifest changes across dev and stg for drift, missing config, and rollout risk
---
Follow `~/.claude/commands/rollout-check.md` exactly, reading `$ARGUMENTS` there as: $@

You are in Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Put prompt and out files in `/tmp`, names prefixed `pi-` (e.g. `/tmp/pi-rollout-check-worker-prompt.md`); "scratchpad" means `/tmp`.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
