---
name: implement
description: "Scout (DeepSeek V4.1 Flash) gathers context, planner (GPT-6.3 Astra) writes the plan, worker (DeepSeek Flash Nitro) implements, the main session runs the plan's checks, reviewer (Gemini 4 Neon) reviews blind, worker fixes; the same BLOCK twice re-plans once; UI diffs get a browser check. `plan=<path>`: use that plan; `council`: 3 planners; `noverify`: skip the browser check; ships by default (commit, push, PR, PR steward), `noship` stops before the commit; `resume`. Only when I type /implement."
---
Follow `~/.claude/commands/implement.md` exactly, reading `$ARGUMENTS` there as the text after `/implement` in my message.

You are in Antigravity, which runs the same roles as Pi, so:
- Use the **Pi column** of `~/.claude/workflow-panes.md` for every role and every council member: panes via `hc-agent` in Herdr, otherwise its Pi fallback (`pi ... -p "<task>"`, one role at a time).
- Where it says to pick a Claude model (`fable`, `opus`, effort) or use the Agent or Skill tool, use the Pi command for that role instead.
- Prompt and out files go in the run dir from `agent-state` (Run state in the panes file), with the same names as Claude Code: no `/tmp`, no `pi-` prefix; "scratchpad" means that run dir.
- A reference to another `~/.claude/commands/<x>.md` means that workflow, run the same Pi way.
- Run role commands in the terminal as written; they need the network and `~/.agents`, so outside the sandbox. Your terminal is not a Herdr pane unless Antigravity was started from one (`HC_TERMINAL_ID` set), so roles normally use the Pi fallback.
