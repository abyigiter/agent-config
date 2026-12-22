---
name: council
description: "Three blind planners (GPT-6.3 Astra, Gemini 4 Neon, Kimi K3.1 Pro) answer a plan or decision question in parallel; the main session merges them into one plan or decision memo. Only when I type $council (Codex has no /council command; skills run with $council)."
---
Follow `~/.claude/commands/council.md` exactly, reading `$ARGUMENTS` there as the text after `council` in my message.

You are in Codex, so:
- Use the **Codex column** of `~/.claude/workflow-panes.md` for every role and every council member: the Pi column, except the reviewer is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level <level>]` (GPT-6.3 Astra first). Scout and worker are DeepSeek via Pi, the planner is `role-agent planner` (Astra first). Panes via `hc-agent` in Herdr, otherwise the Pi fallback (`pi ... -p "<task>"` or `role-agent ... -p`, one role at a time).
- Where the workflow says to pick a Claude model (`fable`, `opus`, `sonnet`, effort) or use the Agent or Skill tool, use the Codex-column command for that role instead.
- Prompt and out files go in the run dir from `agent-state`, with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same way.
- Run role commands, `gh` and `git` network calls outside the sandbox: they need the network and `~/.agents`.
- Council members are the Pi seats of that workflow, each its own Herdr helper or `-p` process. Your own session is not a seat: the Astra seat still runs as a separate `role-agent` call, so the three stay blind to each other.
