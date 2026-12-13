---
description: Scout traces the symptom, planner ranks root-cause hypotheses with a check each, worker (DeepSeek Flash Nitro via Pi) runs the checks and fixes the confirmed cause.
argument-hint: <error or symptom>
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise). Workflow name for file names: `debug`. Planner model: `opus`.

1. Run `scout` to trace the code path behind: $ARGUMENTS. Include the error text, call chain, recent `git log` on those files, and related tests.
2. Run `planner` with the scout's out file (by path) and the symptom. It returns up to 3 root-cause hypotheses ranked by likelihood, each with one concrete check (command, log line, or test) that confirms or kills it, then a fix plan for the top hypothesis.
3. Run `worker` with the symptom and the planner's out file path (do not copy the output into the prompt). Run the checks in rank order, stop at the first confirmed cause, apply the planned fix, and add a regression test when one fits. Run only the tests for the code you changed (narrowest package/file/test name) and the formatter on changed files. Do not run the full suite, repo-wide lint or type-check, or root make targets; CI does that. Report which checks you ran. Any tests you write follow ~/.agents/skills/lean-tests/SKILL.md (few cases, only clearly defined behavior). If no hypothesis is confirmed, report that and edit nothing. Do not commit or push.

Return the confirmed root cause (or "unconfirmed"), the diff stat, and the worker's verification output.
