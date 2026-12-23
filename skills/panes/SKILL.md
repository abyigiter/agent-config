---
name: panes
description: >-
  Runs agents in Herdr panes for ad-hoc work outside a workflow. Use when the
  user says pane(s), Herdr, or "parallel agents", or asks to fan several tasks
  out to agents without naming a workflow. A pane is an hc-agent role (a Herdr
  helper of this session), never a background job, tmux, or subagent. Not inside
  a workflow command, and not when HC_AGENT_ROLE is set (no nested roles).
---

# Panes

A "pane" is a live agent started with `hc-agent`: a Herdr helper of this session with no pane of its own. The user opens it from Herdr's agents list (floating window) to watch or steer it. Commands, models and rules are in `~/.claude/workflow-panes.md`: read it first, every time.

## Check

1. `echo "${HC_TERMINAL_ID:-none} ${HC_AGENT_ROLE:-}"`. `none`: not in Herdr, say so in one line and ask whether to run the agents one at a time without panes (workflows fall back by themselves; an explicit pane request asks first). `HC_AGENT_ROLE` set: you are inside a role, no nested roles; do the work yourself.
2. Never stand in for a pane with `&` jobs, `nohup`, tmux or the Agent tool. If `hc-agent` fails, report its output.

## Many tasks (e.g. "fix these 10 bugs in panes")

1. Read each bug far enough to know which files it touches (a scout role is fine when that is unclear).
2. Group: bugs that touch the same files go to one worker, done in order. Groups with disjoint files run in parallel. At most 4 workers at once; queue the rest.
3. Per group, write the task to `<dir>/worker-<n>-prompt.md` (`<dir>`: `agent-state run panes "<task>"`, see Run state in the panes file): the bugs, the files, the checks to run, "do not touch other files, do not commit".
4. Start the batch from ONE bash call, `--fresh` each, worker command from the Commands table:
   `hc-agent --fresh worker-<n> <prompt> <dir>/worker-<n>-out.md -- <worker cmd> >/dev/null & p<n>=$!` per group, then `for p in ...; do wait $p; echo "exit $?"; done`. Claude Code: `run_in_background`, then wait for the notification.
5. Read every out file and `git diff`. A `Blocked:` line or a non-zero exit: deal with it before the next batch (exit 4: the agent waits for the user; tell them what it asks). Next batch reuses the same `worker-<n>` roles (no `--fresh`).
6. When all groups are done: one reviewer on the whole diff (`--fresh`, reviewer command from the table), then report per bug: fixed / not fixed, with the file.

## One task

`hc-agent --fresh <role> <prompt> <out> -- <cmd>` with the role the user named (worker if they did not). Same files and checks as above.

Helpers close after success. The main agent can pass `--keep` for a specific follow-up. Call that role again without `--fresh` to reuse it and omit `--keep` on the last call. If the follow-up is cancelled, close only that idle role with `hc-agent close <role>`. Leave blocked or working helpers alone.
