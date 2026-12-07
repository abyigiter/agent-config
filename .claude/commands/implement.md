---
description: Scout (DeepSeek V4.1 Flash via Pi) gathers context, planner writes the plan, worker (GLM 5.4 via Pi) implements it, reviewer (Opus 5.5 medium) reviews blind, worker fixes (max 2 rounds).
argument-hint: <task>
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise). Workflow name for file names: `implement`. Reviewer effort: medium. For `planner`, you pick per task: `fable` for large, ambiguous, cross-cutting, or architecture-heavy work; `opus` for small or well-scoped work. State the pick and why in one line before calling it.

1. Run `scout` to find all code relevant to: $ARGUMENTS
2. Classify "$ARGUMENTS" using the scout's output for facts. Ready means goal, scope, and done-criteria are clear from the request plus scout context, and no open decision would change the plan. If ready, write one line `Classifier: ready - <reason>` and go to step 3. If thin, load the `grilling` skill in this session and grill me only on the open decisions, not the whole tree. Do not proceed until I confirm shared understanding.
3. Run `planner` to create an implementation plan for "$ARGUMENTS". Pass it the scout's full output, the original request, and any settled decisions from the grilling. It must include acceptance criteria.
4. Run `worker`. Write the original request and the planner's full plan verbatim to a scratchpad file; the worker task is: "Implement the plan in <file> for: $ARGUMENTS. Edit files, run the repo's scoped checks (Makefile first), do not commit or push. End your report with a learned: <one line> for anything non-obvious, verified and durable that later tasks would otherwise get wrong; otherwise no learned line." Then check `git status` / `git diff --stat` to confirm the edits landed.
5. Run `reviewer` (`--fresh`, blind) on the resulting diff against "$ARGUMENTS". Pass it the original request and the plan's Acceptance Criteria only, not the worker's output or reasoning. Its verdict names the exact commit or changed paths and marks each criterion `met` / `not met` / `met but not tested`, then Bugs and Design findings, then OK or BLOCK.
6. If the verdict has Bugs or Design findings or any criterion `not met`, send the full review to `worker` (same pane, no `--fresh`) to fix, then repeat step 5 with the same inputs. At most 2 fix/review rounds in total. If it is still BLOCK after the second, stop and ask me.
7. If this project has factory state (factory-lite skill: FACTORY.md in `~/.agents/factory/<repo-dir-name>/`), promote the worker's qualifying `learned:` lines into the state dir's notes yourself. If the change could lose data or touch security, run a second independent `reviewer` (`--fresh`, role name `reviewer2`) on the same commit before integrating.

Return the worker's report, the diff stat, and the reviewer's final verdict.
