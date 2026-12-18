---
name: scout-and-plan
description: "Scout gathers context, planner (GPT-6.3 Astra) writes the implementation plan. No implementation. Only when I type $scout-and-plan (Codex has no /scout-and-plan command; skills run with $scout-and-plan)."
---
Follow `~/.claude/commands/scout-and-plan.md` exactly, reading `$ARGUMENTS` there as the text after `scout-and-plan` in my message.

You are in Codex, so:
- Use the **Codex column** of `~/.claude/workflow-panes.md` for every role and every council member: the Pi column, except the reviewer is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level <level>]` (GPT-6.3 Astra first). Scout and worker are DeepSeek via Pi, the planner is `role-agent planner` (Astra first). Panes via `hc-agent` in Herdr, otherwise the Pi fallback (`pi ... -p "<task>"` or `role-agent ... -p`, one role at a time).
- Where the workflow says to pick a Claude model (`fable`, `opus`, `sonnet`, effort) or use the Agent or Skill tool, use the Codex-column command for that role instead.
- Prompt and out files go in the run dir from `agent-state`, with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same way.
- Run role commands, `gh` and `git` network calls outside the sandbox: they need the network and `~/.agents`.
