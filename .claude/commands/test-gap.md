---
description: Reviewer finds changed code with no tests, worker (DeepSeek Flash Nitro via Pi) writes them. Tests only, no production edits. Ships by default; `noship` stops before the commit.
argument-hint: [scope, default current diff] [noship] [nosteward] [resume]
---
Run this as an agent chain. Read `~/.claude/workflow-panes.md` first and follow it for every role (panes in Herdr, fallback otherwise). Workflow name: `test-gap`. Reviewer: GPT-6.3 Astra at `--level medium`, see Model picks in the panes file.

1. Run `reviewer` on the current diff (or "$ARGUMENTS" if given). Task: list changed or new behavior that has no test, judged by the `lean-tests` skill (`~/.agents/skills/lean-tests/SKILL.md`): only behavior the code clearly defines; trivial, framework and generated code are never gaps. For each gap give the file, function, the behavior to assert, and the nearest existing test file or pattern to copy. Report gaps only, no style findings. If there are none, say NO GAPS.
2. If there are no gaps, stop and say so.
3. Pick the lane (Lanes, panes file) from the gap list and run that lane's worker, called `worker` below, with the path of the reviewer's out file (the gap list; do not copy it into the prompt). Write the missing tests following the repo's existing test style and the `lean-tests` skill: one test function per subject, one case per branch, no speculative cases. Do not edit production code. If a gap needs a production change to be testable, report it instead. Run only the new tests (by name or file), not the full suite; CI does that. Do not commit or push. End the report with the `learned:` line (panes file).
4. Rerun the new tests yourself with `agent-state check <dir> -- <test command>`, and append the `learned` field of the worker's result, if any, with `agent-state learn`.
5. Unless the arguments include `noship`: Ship (panes file). Its commit holds only the new tests.

Finish with the gap list, the tests added, and the Closing report (panes file).
