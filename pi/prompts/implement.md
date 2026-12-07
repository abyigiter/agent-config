---
description: Full implementation workflow - scout gathers context, planner creates plan, worker (GLM 5.4) implements, reviewer (DeepSeek V4 Pro) reviews blind, worker fixes (max 2 rounds). `council`: 3 planners; `verify`: browser check
---
Task: $@

First, classify the task. Ready means goal, scope, and done-criteria are clear and no open decision would change the plan: write one line `Classifier: ready - <reason>` and set DECISIONS to "none". If thin, load the `grilling` skill and grill me only on the open decisions, wait until I confirm shared understanding, then set DECISIONS to a short summary of the settled decisions.

**Panes (Herdr).** Read `~/.claude/workflow-panes.md` and follow it (Pi column). Workflow name for file names: `pi-implement`. In panes, run the same chain as the workflow below, role by role, with the same tasks:
1. `scout`, then `planner` (plan with acceptance criteria), then `worker` (do not commit or push).
   Planner council: if the task includes `council`, or you classified it as large, ambiguous, cross-cutting or architecture-heavy and I say yes to `Council plan? 3 planners (GLM 5.4, DeepSeek V4 Pro, Kimi K3), about 3x planner cost.`, run 3 planners per the Council section of `~/.claude/workflow-panes.md` (Pi column, role `planner`) and merge them yourself into ONE plan (strongest approach, disagreements and why you picked a side, union of acceptance criteria). Without panes, run the same 3 as one parallel `subagent` call (agent `planner`, models `openrouter/z-ai/glm-5.4:high`, `openrouter/deepseek/deepseek-v4-pro-0813:high`, `openrouter/moonshotai/kimi-k3:high`), merge, then continue from the worker with the workflow below minus its scout and plan steps.
2. `reviewer` (`--fresh`, blind): the task and the plan's acceptance criteria only, never the worker's report. It ends with `VERDICT: OK` or `VERDICT: BLOCK`.
3. On BLOCK, send the full review to `worker` (same pane) to fix, then review again. At most 2 fix/review rounds; still BLOCK after that: stop and ask me.

Without panes, launch exactly this workflow: put the block below in your reply as a ```js workflow fenced block and call `subagent({ workflow: true })` in the same reply. Do not write it to a file. Replace TASK and DECISIONS with the task and the settled decisions, as JS strings.

```js workflow
const TASK = "<task>";
const DECISIONS = "<decisions>";
const WORKER = "openrouter/z-ai/glm-5.4";
const scout = await runs.run("scout", { agent: "scout", task: "Find all code relevant to: " + TASK });
const plan = await runs.run("plan", { agent: "planner", task: "Create an implementation plan (with acceptance criteria) for: " + TASK + "\n\nSettled decisions:\n" + DECISIONS + "\n\nScout context:\n" + scout.output });
let report = (await runs.run("implement", { agent: "worker", model: WORKER, task: "Implement this plan for: " + TASK + "\n\nPlan:\n" + plan.output + "\n\nDo not commit or push." })).output;
let review;
for (let round = 0; ; round++) {
  review = await runs.run("review" + round, { agent: "reviewer", task: "Review the current uncommitted diff blind against: " + TASK + "\n\nAcceptance criteria are in the Acceptance Criteria section of this plan (ignore the rest):\n" + plan.output + "\n\nName the changed paths, mark each criterion met / not met / met but not tested, list Bugs and Design findings, and end with VERDICT: OK or VERDICT: BLOCK." });
  if (/VERDICT:\s*OK/.test(review.output) || round === 2) break;
  report += "\n\n" + (await runs.run("fix" + round, { agent: "worker", model: WORKER, task: "Fix these review findings for: " + TASK + "\n\nReview:\n" + review.output + "\n\nDo not commit or push." })).output;
}
return { report, review: review.output };
```

Return the worker's report, the diff stat, and the reviewer's final verdict. If it is still BLOCK, say so and ask me.

If the task includes `verify`, run `/verify` (`~/.pi/agent/prompts/verify.md`) with the plan's acceptance criteria afterwards; FAIL items go to the worker for one fix round, then verify again. Otherwise, if the diff touches UI files, end with `UI changed: run /verify <what to check>`.

Notes: if this project has factory state (factory-lite skill: FACTORY.md in `~/.agents/factory/<repo-dir-name>/`), append to the worker task: `End your report with a learned: <one line> for anything non-obvious, verified and durable that later tasks would otherwise get wrong; otherwise no learned line.` After the run, promote qualifying `learned:` lines into the state dir's notes yourself per the factory-lite skill.
