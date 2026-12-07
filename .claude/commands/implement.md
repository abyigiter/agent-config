---
description: "Scout (DeepSeek V4.1 Flash via Pi) gathers context, planner writes the plan, worker (DeepSeek Flash Nitro via Pi) implements it, reviewer (Opus 5.5 medium) reviews blind, worker fixes (max 2 rounds). `council`: 3 planners; `verify`: browser check."
argument-hint: <task> [council] [verify]
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise). Workflow name for file names: `implement`. Reviewer effort: medium. For `planner`, you pick per task: `fable` for large, ambiguous, cross-cutting, or architecture-heavy work; `opus` for small or well-scoped work. State the pick and why in one line before calling it.

1. Run `scout` to find all code relevant to: $ARGUMENTS
2. Classify "$ARGUMENTS" using the scout's output for facts. Ready means goal, scope, and done-criteria are clear from the request plus scout context, and no open decision would change the plan. If ready, write one line `Classifier: ready - <reason>` and go to step 3. If thin, load the `grilling` skill in this session and grill me only on the open decisions, not the whole tree. Do not proceed until I confirm shared understanding.
3. Planner, single or council:
   - **Council** if the arguments include `council`, or if you classified the task as large, ambiguous, cross-cutting or architecture-heavy and I say yes to one question: `Council plan? 3 planners (Fable, DeepSeek V4 Pro, Kimi K3.1 Pro), about 3x planner cost.` Follow `/council` (`~/.claude/commands/council.md`) with the task as the question and the scout's output as context; its merged plan is the plan.
   - **Single** otherwise: run `planner`.
   Either way the input is the scout's full output, the original request, and any settled decisions from the grilling, and the plan must include acceptance criteria.
4. Run `worker`. Write the original request and the planner's full plan verbatim to a scratchpad file; the worker task is: "Implement the plan in <file> for: $ARGUMENTS. Edit files. Run only the tests for the code you changed (narrowest package/file/test name) and the formatter on changed files. Do not run the full suite, repo-wide lint or type-check, or root make targets; CI does that. Report which checks you ran. Any tests you write follow ~/.agents/skills/lean-tests/SKILL.md (few cases, only clearly defined behavior). Do not commit or push. End your report with a learned: <one line> for anything non-obvious, verified and durable that later tasks would otherwise get wrong; otherwise no learned line." Then check `git status` / `git diff --stat` to confirm the edits landed.
5. Run `reviewer` (`--fresh`, blind) on the resulting diff against "$ARGUMENTS". Pass it the original request and the plan's Acceptance Criteria only, not the worker's output or reasoning. Its verdict names the exact commit or changed paths and marks each criterion `met` / `not met` / `met but not tested`, then Bugs and Design findings, then OK or BLOCK.
6. If the verdict has Bugs or Design findings or any criterion `not met`, fix and re-review, at most 2 rounds in total:
   - Round 1: send the full review to `worker` (same pane, no `--fresh`) to fix, then repeat step 5 with the same inputs.
   - Round 2 (still BLOCK): escalate to `worker-glm` (GLM 5.4, `--fresh`). Its task: the plan file, the latest full review, and "The previous worker's changes are in the working tree; fix what the review found, keep what is right." plus the checks rule. Then repeat step 5.
   - Still BLOCK after round 2: stop and ask me.
7. If the arguments include `verify`, run `/verify` (`~/.claude/commands/verify.md`) with the plan's acceptance criteria; FAIL items go to `worker` (same pane) for one fix round, then verify again. Without `verify`, if the diff touches UI files, end your report with `UI changed: run /verify <what to check>`.
8. If this project has factory state (factory-lite skill: FACTORY.md in `~/.agents/factory/<repo-dir-name>/`), promote the worker's qualifying `learned:` lines into the state dir's notes yourself. If the change could lose data or touch security, run a second independent `reviewer` (`--fresh`, role name `reviewer2`) on the same commit before integrating.

Return the worker's report, the diff stat, and the reviewer's final verdict.
