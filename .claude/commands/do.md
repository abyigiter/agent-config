---
description: "Routes a task to /debug, /implement, /test-gap, /scout-and-plan or /rollout-check, prints `Route: <workflow> - <reason>`, then runs it with the same arguments (`plan=`, `noship`, `resume` and the rest pass through)."
argument-hint: <task> [plan=<path>] [lane=pi|agy|claude] [noship] [nosteward] [resume]
---
Pick one workflow for "$ARGUMENTS", first match wins:

1. `plan=<path>` given: `implement`.
2. A symptom to explain or fix (bug, error, crash, failing test, regression, "why does"): `debug`.
3. Tests for existing code ("add tests", "coverage", "untested"): `test-gap`.
4. Checking a deploy, rollout or environment drift in manifests: `rollout-check`.
5. A plan, design, investigation or estimate, with no change asked for: `scout-and-plan`.
6. Any other code change: `implement`.

If two fit equally and the choice changes the work, ask me one question. Otherwise print one line, `Route: <workflow> - <reason>`, and follow `~/.claude/commands/<workflow>.md` exactly, with $ARGUMENTS unchanged (task and flags). Do not pick models here: the workflow's own picks and the risk rule in `~/.claude/workflow-panes.md` apply. A flag the workflow does not take (`ship` on `/scout-and-plan`): say it was ignored.
