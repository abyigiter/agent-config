---
description: Three blind planners on different models (Fable, DeepSeek V4 Pro, Kimi K3.1 Pro) answer a plan or decision question in parallel panes; the main session merges them into one plan or decision memo.
argument-hint: <question, design choice, or task to plan>
---
Council on: $ARGUMENTS

Read `~/.claude/workflow-panes.md` first and follow its Council section (role `planner`, members `opus` (runs Fable), `deepseek`, `kimi`). Workflow name for file names: `council`. `/implement` calls this for its plan step; then the question is the task, and the context is the scout's output plus settled decisions.

1. If the question is trivial or already settled, answer it directly and stop. Say why in one line.
2. Gather context once, so all members start from the same facts: the scout's output if called from `/implement`, otherwise run `scout` on the code the question touches. Skip the scout for questions that need no code.
3. Write ONE prompt file for all 3 members: the question, the context, settled decisions and constraints, and this task: "Answer independently. Give: your recommendation, the approach step by step with exact files when code is involved, acceptance criteria, the risks, and the strongest alternative you rejected and why." Never include another member's answer.
4. Run the 3 members in parallel (Council section). Report any member that failed.
5. Merge, as the supervisor, not a vote:
   - Where all agree: state it once.
   - Where they differ: name each side, which members took it, and your pick with the reason (code facts beat opinions; check them).
   - Points only one member raised: keep them only if you confirm them.
   - Output: from `/implement`, ONE implementation plan with acceptance criteria (the union, deduped), written to `<scratchpad>/implement-plan.md`. Standalone, a decision memo: Recommendation, Why, Plan, Acceptance criteria (if code), Risks, Rejected options, Who said what.

Return the merged plan or memo. Do not implement anything.
