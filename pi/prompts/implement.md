---
description: Full implementation workflow - scout gathers context, planner creates plan, worker (GLM 5.4) implements
---
Task: $@

First, classify the task. Ready means goal, scope, and done-criteria are clear and no open decision would change the plan: write one line `Classifier: ready - <reason>` and set DECISIONS to "none". If thin, load the `grilling` skill and grill me only on the open decisions, wait until I confirm shared understanding, then set DECISIONS to a short summary of the settled decisions.

**Panes (Herdr).** If `HC_TERMINAL_ID` is set, skip the workflow block and run the same chain (scout, planner, worker, same tasks) as live panes in this tab with bash: write each role's task to `/tmp/pi-implement-<role>-prompt.md` and run `hc-agent <role> /tmp/pi-implement-<role>-prompt.md /tmp/pi-implement-<role>-out.md -- <cmd>` from the repo root; stdout is the role's report. Panes stay open and a later call with the same role reuses that pane and its context; pass `--fresh` on each role's first call in this run. Do not close panes unless I ask (`hc-agent close <role>|--all`). Commands: scout `pi --provider openrouter --model deepseek/deepseek-v4.1-flash --tools read,grep,find,ls,bash --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/scout.md)"`, planner `pi --provider openrouter --model moonshotai/kimi-k3 --thinking high --tools read,grep,find,ls,bash --append-system-prompt "$(sed '1,/^---$/d' ~/.pi/agent/agents/planner.md)"`, worker `pi --provider openrouter --model z-ai/glm-5.4`. If `hc-agent` exits 3, use the workflow below; any other non-zero exit is a failure to report.

Otherwise launch exactly this workflow: put the block below in your reply as a ```js workflow fenced block and call `subagent({ workflow: true })` in the same reply. Do not write it to a file. Replace TASK and DECISIONS with the task and the settled decisions, as JS strings.

```js workflow
const TASK = "<task>";
const DECISIONS = "<decisions>";
const scout = await runs.run("scout", { agent: "scout", task: "Find all code relevant to: " + TASK });
const plan = await runs.run("plan", { agent: "planner", task: "Create an implementation plan (with acceptance criteria) for: " + TASK + "\n\nSettled decisions:\n" + DECISIONS + "\n\nScout context:\n" + scout.output });
return runs.run("implement", { agent: "worker", model: "openrouter/z-ai/glm-5.4", task: "Implement this plan for: " + TASK + "\n\nPlan:\n" + plan.output });
```

Return the worker's report.

Notes: if this project has factory state (factory-lite skill: FACTORY.md in `~/.agents/factory/<repo-dir-name>/`), append to the worker task string: `End your report with a learned: <one line> for anything non-obvious, verified and durable that later tasks would otherwise get wrong; otherwise no learned line.` After the run, promote qualifying `learned:` lines into the state dir's notes yourself per the factory-lite skill.
