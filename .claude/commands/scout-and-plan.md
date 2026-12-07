---
description: Scout gathers context, planner writes the implementation plan. No implementation.
argument-hint: <task>
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise). Workflow name for file names: `scout-and-plan`. Planner model: `fable` for large, ambiguous or cross-cutting work, `opus` otherwise; state the pick in one line.

1. Run `scout` to find all code relevant to: $ARGUMENTS
2. Run `planner` to create an implementation plan for "$ARGUMENTS", with acceptance criteria. Pass it the scout's full output and the original request.

Return the planner's plan. Do NOT implement anything.
