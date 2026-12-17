---
description: Three blind reviewers on different models (Opus, GPT-6.3 Astra, Kimi K3.1 Pro) review a PR or diff in parallel panes; the main session merges, dedupes and ranks by agreement.
argument-hint: [PR number or URL; default the current diff] [comment]
---
Council review of: $ARGUMENTS

Read `~/.claude/workflow-panes.md` first and follow its Council section (role `reviewer`, members `opus`, `astra`, `kimi`, reviewer effort high). Workflow name: `council-review`.

1. Resolve the target yourself. PR given: `gh pr view <arg> --json number,url,headRefName,headRefOid,baseRefName`; check it out only if the working tree is clean, else stop and ask. Nothing given: the current uncommitted diff plus commits not on the base branch. Note the exact commit (`git rev-parse HEAD`) or changed paths.
2. Write ONE prompt file for all 3 members: the target (PR number and URL, or "the current diff"), the commit or paths, the PR title and description if any, and this task: "Review this change blind for bugs, security, data loss, regressions and missing tests. Style is not a finding. A missing test is a finding only for new or changed behavior (a rule, branch, calculation, bug fix) that nothing covers. Never ask for tests of removed code, a feature that is gone, trivial code, or more cases for a branch that already has one. Ask for the one test that fails if the logic breaks. Each finding: severity (must fix / should fix / nit), file:line, what breaks and when, the fix. End with VERDICT: OK or VERDICT: BLOCK." Never include any member's or worker's reasoning.
3. Run the 3 members in parallel (Council section). Report any member that failed.
4. Merge: one list, deduped, sorted by severity then agreement (`3/3`, `2/3`, `1/3`). Confirm every 1/3 finding in the code before keeping it; drop it with a one-line reason otherwise. Tag each finding with the members that raised it.
5. If the arguments include `comment` and the target is a PR, post the merged list as ONE review, following the posting rules and body format in `~/.claude/commands/cr.md` (one `pulls/{pr}/reviews` call, inline comments, structured body). Otherwise do not post anything.

Return the merged findings, the final verdict (BLOCK if any confirmed must fix), and which member caught what.
