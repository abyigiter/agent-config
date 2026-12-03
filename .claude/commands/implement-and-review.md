---
description: Worker implements, reviewer reviews the diff, worker applies the feedback.
argument-hint: <task>
---
Run this as a subagent chain. Pass `model` on every Agent call: `scout` -> `haiku`, `planner` and `reviewer` -> `opus`, `worker` -> `sonnet`.

1. Use the `worker` subagent to implement: $ARGUMENTS
2. Use the `reviewer` subagent to review the resulting diff against the request "$ARGUMENTS". Pass it the request only, not the worker's report.
3. If the reviewer found Bugs or Design issues, use the `worker` subagent to fix them. Pass it the full review and the original request. Skip this step if the verdict is OK.
4. After a fix, run the reviewer again (same inputs). Allow at most 2 fix/review cycles in total. If the verdict is still BLOCK after the second, stop and ask me.

Review rules (factory-lite skill): a verdict names what it reviewed (the exact commit via `git rev-parse HEAD`, or the changed paths for uncommitted work) and marks each acceptance criterion `met` / `not met` / `met but not tested`. If the change could lose data or touch security, run a second independent reviewer on the same commit and integrate only after both approve.

Return the final worker report and the reviewer's verdict.
