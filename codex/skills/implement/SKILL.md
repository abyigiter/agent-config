---
name: implement
description: "Implement from Codex: scout (DeepSeek V4.1 Flash) gathers context, planner (GPT-6.3 Astra) writes the plan, worker (DeepSeek Flash Nitro) implements, the main session runs the plan's checks, reviewer (GPT-6.3 Astra) reviews blind, worker fixes; the same BLOCK twice re-plans once; UI diffs get a browser check. `plan=<path>`, `council`, `noverify`, ships by default (commit, push, PR, PR steward), `noship` stops before the commit; `resume`. Only when I type $implement (Codex has no /implement command; skills run with $implement)."
---
Follow `~/.claude/commands/implement.md` exactly, reading `$ARGUMENTS` there as the text after `implement` in my message.

You are in Codex, so:
- Use the **Codex column** of `~/.claude/workflow-panes.md` for every role and every council member: the Pi column, except the reviewer is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level <level>]` (GPT-6.3 Astra first). Scout and worker are DeepSeek via Pi, the planner is `role-agent planner` (Astra first). Panes via `hc-agent` in Herdr, otherwise the Pi fallback (`pi ... -p "<task>"` or `role-agent ... -p`, one role at a time).
- Where the workflow says to pick a Claude model (`fable`, `opus`, `sonnet`, effort) or use the Agent or Skill tool, use the Codex-column command for that role instead.
- Prompt and out files go in the run dir from `agent-state`, with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same way.
- Run role commands, `gh` and `git` network calls outside the sandbox: they need the network and `~/.agents`.
