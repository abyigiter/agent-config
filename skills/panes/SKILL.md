---
name: panes
description: >-
  Run agents in Herdr panes for ad-hoc work outside a workflow. Use whenever the
  user says pane, panes, "in panes", Herdr, "parallel agents", or asks to fan out
  several bugs, fixes or tasks to agents, without naming /implement or another
  workflow. A pane means an hc-agent pane, never a background shell job, tmux or
  a subagent. Do not use inside a workflow command (it already follows
  ~/.claude/workflow-panes.md) or when HC_AGENT_ROLE is set (no nested panes).
---

# Panes

A pane is a live agent in the user's Herdr tab, started with `hc-agent`. The user watches and steers it there. Commands, models and rules are in `~/.claude/workflow-panes.md`: read it first, every time.

## Check

1. `echo "${HC_TERMINAL_ID:-none} ${HC_AGENT_ROLE:-}"`. `none`: not in Herdr, say so in one line and ask whether to run the agents one at a time without panes (workflows fall back by themselves; an explicit pane request asks first). `HC_AGENT_ROLE` set: you are inside a pane, no nested panes; do the work yourself.
2. Never stand in for a pane with `&` jobs, `nohup`, tmux or the Agent tool. If `hc-agent` fails, report its output.

## Many tasks (e.g. "fix these 10 bugs in panes")

1. Read each bug far enough to know which files it touches (a scout pane is fine when that is unclear).
2. Group: bugs that touch the same files go to one worker, done in order. Groups with disjoint files run in parallel. At most 4 workers at once; queue the rest.
3. Per group, write the task to `<dir>/panes-worker-<n>-prompt.md` (`<dir>`: session scratchpad in Claude Code, `/tmp` in Pi): the bugs, the files, the checks to run, "do not touch other files, do not commit".
4. Start the batch from ONE bash call, `--fresh` each, worker command from the Commands table:
   `hc-agent --fresh worker-<n> <prompt> <dir>/panes-worker-<n>-out.md -- <worker cmd> >/dev/null & p<n>=$!` per group, then `for p in ...; do wait $p; echo "exit $?"; done`. Claude Code: `run_in_background`, then wait for the notification.
5. Read every out file and `git diff`. A `Blocked:` line or a non-zero exit: deal with it before the next batch (exit 4: the agent waits for the user in its pane; tell them what it asks). Next batch reuses the same `worker-<n>` panes (no `--fresh`).
6. When all groups are done: one reviewer pane on the whole diff (`--fresh`, reviewer command from the table), then report per bug: fixed / not fixed, with the file.

## One task

`hc-agent --fresh <role> <prompt> <out> -- <cmd>` with the role the user named (worker if they did not). Same files and checks as above.

Scout and planner panes close themselves after their report; worker and reviewer panes stay open. Never close panes yourself; the user does, or asks for `hc-agent close <role>` / `hc-agent close --all`.
