---
description: Scout gathers context, planner writes the plan, worker (GLM 5.4, run via Pi) implements it, reviewer (Opus 5.5 medium) does a fast review.
argument-hint: <task>
---
Run this as an agent chain. Models: `scout` -> `haiku`, `reviewer` -> `opus` at medium effort. For `planner`, you pick per task: `fable` for large, ambiguous, cross-cutting, or architecture-heavy work; `opus` for small or well-scoped work. State the pick and why in one line before calling it.

**Panes (Herdr).** If `HC_TERMINAL_ID` is set, every role runs as a live pane in this tab via `hc-agent` instead of the Agent tool, so I can watch and steer it. For each role: write its full task (the same content you would pass the subagent) to `<scratchpad>/<role>-prompt.md`, then run `hc-agent <role> <scratchpad>/<role>-prompt.md <scratchpad>/<role>-out.md -- <cmd>` from the repo root. Its stdout is the role's report. Panes stay open after reporting: a later `hc-agent` call with the same role sends the new task into that pane with its context intact. Pass `--fresh` on each role's first call in this run (so a pane left from an earlier run is replaced) and on every reviewer call (it reviews blind); later calls in this run, fix rounds, and my follow-ups after the run reuse the pane. Never close panes yourself; I close them, or ask you to run `hc-agent close <role>` / `hc-agent close --all`. Placement is automatic (first extra pane right, later ones below this pane); pass `--place right|down` and `--of <terminal>` before the name to override, e.g. for parallel scouts. Use timeout 600000, or `run_in_background` for the worker and anything likely to run past 10 minutes. Commands:
- scout: `claude --agent scout --model haiku --permission-mode auto`
- planner: `claude --agent planner --model <fable|opus> --permission-mode auto`
- worker: `pi --provider openrouter --model z-ai/glm-5.4`
- reviewer: `claude --agent reviewer --model opus --effort medium --permission-mode auto`

If `HC_TERMINAL_ID` is unset or `hc-agent` exits 3, use the Agent tool subagents (passing `model`, and `effort: medium` for the reviewer) and run the worker as `pi --provider openrouter --model z-ai/glm-5.4 -p "<worker task>"` in the foreground. Any other non-zero exit is a failure: report it with the printed screen, do not silently fall back.

1. Run `scout` to find all code relevant to: $ARGUMENTS
2. Classify "$ARGUMENTS" using the scout's output for facts. Ready means goal, scope, and done-criteria are clear from the request plus scout context, and no open decision would change the plan. If ready, write one line `Classifier: ready - <reason>` and go to step 3. If thin, load the `grilling` skill in this session and grill me only on the open decisions, not the whole tree. Do not proceed until I confirm shared understanding.
3. Run `planner` to create an implementation plan for "$ARGUMENTS". Pass it the scout's full output, the original request, and any settled decisions from the grilling. It must include acceptance criteria.
4. Run the worker (GLM 5.4 through Pi, never the Agent tool). Write the original request and the planner's full plan verbatim to a scratchpad file; the worker task is: "Implement the plan in <file> for: $ARGUMENTS. Edit files, run the repo's scoped checks (Makefile first), do not commit or push. End your report with a learned: <one line> for anything non-obvious, verified and durable that later tasks would otherwise get wrong; otherwise no learned line." Then check `git status` / `git diff --stat` to confirm the edits landed.
5. Run `reviewer` for a fast review of the resulting diff against "$ARGUMENTS". Pass it the original request and the plan's Acceptance Criteria only, not the worker's output or reasoning. Report only; do not apply fixes. Its verdict names the exact commit or changed paths and marks each criterion `met` / `not met` / `met but not tested`.
6. If this project has factory state (factory-lite skill: FACTORY.md in `~/.agents/factory/<repo-dir-name>/`), promote the worker's qualifying `learned:` lines into the state dir's notes yourself. If the change could lose data or touch security, run a second independent `reviewer` on the same commit before integrating.

Return the worker's report, the diff stat, and the reviewer's verdict.
