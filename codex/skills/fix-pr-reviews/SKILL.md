---
name: fix-pr-reviews
description: "Address every review comment on your PR. Scout collects, planner triages, worker (DeepSeek Flash Nitro) fixes, main session approves, then commit, push, reply and resolve. Only when I type $fix-pr-reviews (Codex has no /fix-pr-reviews command; skills run with $fix-pr-reviews)."
---
Follow `~/.claude/commands/fix-pr-reviews.md` exactly, reading `$ARGUMENTS` there as the text after `fix-pr-reviews` in my message.

You are in Codex, so:
- Use the **Codex column** of `~/.claude/workflow-panes.md` for every role and every council member: the Pi column, except the reviewer is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level <level>]` (GPT-6.3 Astra first). Scout and worker are DeepSeek via Pi, the planner is `role-agent planner` (Astra first). Panes via `hc-agent` in Herdr, otherwise the Pi fallback (`pi ... -p "<task>"` or `role-agent ... -p`, one role at a time).
- Where the workflow says to pick a Claude model (`fable`, `opus`, `sonnet`, effort) or use the Agent or Skill tool, use the Codex-column command for that role instead.
- Prompt and out files go in the run dir from `agent-state`, with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same way.
- Run role commands, `gh` and `git` network calls outside the sandbox: they need the network and `~/.agents`.
