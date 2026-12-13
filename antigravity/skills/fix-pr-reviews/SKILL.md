---
name: fix-pr-reviews
description: "Address every review comment on your PR. Scout collects, planner triages, worker (DeepSeek Flash Nitro) fixes, main session approves, then commit, push, reply and resolve. Only when I type /fix-pr-reviews."
---
Follow `~/.claude/commands/fix-pr-reviews.md` exactly, reading `$ARGUMENTS` there as the text after `/fix-pr-reviews` in my message.

You are in Antigravity, which runs the same roles as Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Prompt and out files go in the run dir from `agent-state` (Run state in the panes file), with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
- Run role commands in the terminal as written; they need the network and `~/.agents`, so outside the sandbox. Your terminal is not a Herdr pane unless Antigravity was started from one (`HC_TERMINAL_ID` set), so roles normally use the Pi fallback.
