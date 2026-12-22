---
description: Scout traces the symptom, planner ranks root-cause hypotheses with a check each, worker (DeepSeek Flash Nitro via Pi) confirms the cause, proves it with a failing regression test, then fixes it; the main session reruns the test. Ships by default (commit, push, PR, PR steward); `noship` stops before the commit. `resume`: continue an unfinished run.
argument-hint: <error or symptom> [noship] [nosteward] [resume]
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise), including Run state, Closing report, Failure handling and Ship. Workflow name: `debug`. Planner: GPT-6.3 Astra via `role-agent planner`.

0. Run state: find or resume, then create the run dir and get the memory path (panes file).
1. Run `scout` to trace the code path behind: $ARGUMENTS. Include the error text, call chain, recent `git log` on those files, and related tests.
2. Run `planner` with the scout's out file (by path) and the symptom. It returns up to 3 root-cause hypotheses ranked by likelihood, each with one concrete check (command, log line, or test) that confirms or kills it, then a fix plan for the top hypothesis.
3. Pick the lane (Lanes, panes file) from the planner's ranked causes and run that lane's worker, called `worker` below, with the symptom and the planner's out file path (do not copy the output into the prompt). Task, in this order: run the checks in rank order and stop at the first confirmed cause; write ONE regression test that reproduces it and run it, it must fail for the confirmed reason; only then apply the planned fix and run the test again, it must pass. Report both runs (last 20 lines each). If no test can reproduce it (no harness, UI, infra, timing), say why and use the confirming check as the reproduction. [checks rule and learned rule from the panes file, word for word.] Any tests you write follow ~/.agents/skills/lean-tests/SKILL.md (few cases, only clearly defined behavior). If no hypothesis is confirmed, report that and edit nothing. Do not commit or push.
4. Rerun the new test yourself: `agent-state check <dir> -- <test command>` must exit 0. If it fails, send the `checks.txt` path up the Escalation ladder (panes file). Append the `learned` field of the worker's result, if any, with `agent-state learn`.
5. Unless the arguments include `noship`: Ship (panes file).

Finish with the confirmed root cause (or "unconfirmed") and the Closing report (panes file). Its Checks list the failing run (worker-reported) and the passing run (yours).
