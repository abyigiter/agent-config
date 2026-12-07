# Workflow panes (Herdr)

Every workflow in `~/.claude/commands/` and `~/.pi/agent/prompts/` runs its roles through these rules.

## Mode

- If `HC_TERMINAL_ID` is set, run every role as a live pane in this tab with `hc-agent`, so I can watch and steer it.
- `hc-agent` exits 3 when not in Herdr, or when called from inside an agent pane (`HC_AGENT_ROLE` set; no nested panes). Then use the fallback below.
- Any other non-zero exit is a failure: report it with the printed screen. Never silently fall back.

## Running a role

1. Write the role's full task (the same content a subagent would get) to `<dir>/<workflow>-<role>-prompt.md`. `<dir>`: the session scratchpad in Claude Code, `/tmp` in Pi.
2. Run `hc-agent [--fresh] <role> <dir>/<workflow>-<role>-prompt.md <dir>/<workflow>-<role>-out.md -- <command>` from the repo root. Its stdout is the role's report.
3. Use timeout 600000, or `run_in_background` for the worker and anything likely to run past 10 minutes.

## Pane rules

- Panes stay open after reporting. A later call with the same role sends the new task into that pane with its context intact.
- Pass `--fresh` on each role's first call in a run (replaces a pane left from an earlier run) and on every reviewer call (it reviews blind). Fix rounds and my follow-ups after the run reuse the pane.
- Never close panes yourself. I close them, or ask you to run `hc-agent close <role>` / `hc-agent close --all`.
- Placement is automatic: 2x2 grid, this pane top-left, 1st agent right, 2nd under this pane, 3rd under the 1st, more under the newest. `--place right|down` and `--of <terminal>` (before the role) override it, e.g. for parallel scouts.
- If an agent goes idle without writing its report, `hc-agent` reminds it once, then exits 1 with its screen: a failure, not a hang.

## Commands

| Role | Claude Code | Pi |
|---|---|---|
| scout | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash --tools read,grep,find,ls,bash --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/scout.md)"` | same |
| planner | `claude --model <fable\|opus> --permission-mode auto --tools Read,Grep,Glob,Write --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/planner.md)"` | `pi --provider openrouter --model moonshotai/kimi-k3.1-pro --thinking high --tools read,grep,find,ls,bash --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/planner.md)"` |
| worker | `pi --provider openrouter --model z-ai/glm-5.4` | same |
| reviewer | `claude --model opus --effort <medium\|high> --permission-mode auto --tools Read,Grep,Glob,Bash,Write --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/reviewer.md)"` | `pi --provider openrouter --model deepseek/deepseek-v4-pro-0813 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/reviewer.md)"` |
| cr | `claude --permission-mode auto` | same |
| verifier | `pi --provider openrouter --model z-ai/glm-5.4` (loads the `ego-browser` skill itself) | same |

Planner and reviewer get Write (or `write`) for the report file only; their prompts still forbid editing code. Not `--agent planner|reviewer`: an agent definition's tool list overrides `--tools`, so they could not write the report.

## Council (parallel panes)

A council runs 3 members of one role (`planner` or `reviewer`) on different models, in parallel, each blind to the others. Role names: `<role>-<member>`, e.g. `reviewer-opus`.

| Member | Claude Code | Pi |
|---|---|---|
| 1 | `opus`: the Claude command for the role above (planner: `--model fable`) | `glm`: `pi --provider openrouter --model z-ai/glm-5.4 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"` |
| 2 | `deepseek`: `pi --provider openrouter --model deepseek/deepseek-v4-pro-0813 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"` | same |
| 3 | `kimi`: `pi --provider openrouter --model moonshotai/kimi-k3.1-pro --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"` | same |

Role prompt: `~/.claude/agents/reviewer.md` for reviewers, `~/.claude/agents/planner.md` for planners, on both platforms. Pi has no Claude member, on purpose.

Run all 3 from ONE bash call, `--fresh` each, so they work at the same time: `hc-agent --fresh <role>-<m1> <prompt> <out1> -- <cmd1> >/dev/null & p1=$!; ` (same for 2 and 3), then `for p in $p1 $p2 $p3; do wait $p; echo "exit $?"; done`. Every member gets the same prompt file. In Claude Code use `run_in_background` and wait for it; then read the 3 out files. `hc-agent` serializes pane placement, so the grid stays tidy. A member that fails or times out is reported and the council goes on with the others; fewer than 2 reports is a failure.

Merge (you, the main session): dedupe, mark each point with how many members raised it (`3/3`, `2/3`, `1/3`), keep 1/3 points only when you can confirm them in the code, and say which member caught what. Without panes: run the 3 member commands with `-p "<task>"` appended, in parallel from one bash call (`&` and `wait`, stdout to the out files); in Claude Code the opus member runs through the Agent tool instead.

## Fallback (no panes)

Roles run one at a time in the foreground, each a fresh process with a fresh context:

- Claude Code: planner and reviewer through the Agent tool, passing `model` (and `effort` for the reviewer); scout, worker and verifier as their command above with `-p "<task>"` appended; cr through the Skill tool, as `/cr` describes.
- Pi: every role as its Pi command above with `-p "<task>"` appended. There is no subagent extension; this is the only fallback.
