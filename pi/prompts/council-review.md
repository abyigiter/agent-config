---
description: Three blind reviewers on different models (GLM 5.4, DeepSeek V4 Pro, Kimi K3.1 Pro) review a PR or diff in parallel panes; the main session merges, dedupes and ranks by agreement.
---
Council review of: $@

Read `~/.claude/workflow-panes.md` and follow its Council section, Pi column (role `reviewer`, members `glm`, `deepseek`, `kimi`). Workflow name for file names: `pi-council-review`. Without panes, run the 3 members as one parallel `subagent` call: agent `reviewer` with `model` set to `openrouter/z-ai/glm-5.4:high`, `openrouter/deepseek/deepseek-v4-pro-0813:high` and `openrouter/moonshotai/kimi-k3.1-pro:high`.

1. Resolve the target yourself. PR given: `gh pr view <arg> --json number,url,headRefName,headRefOid,baseRefName`; check it out only if the working tree is clean, else stop and ask. Nothing given: the current uncommitted diff plus commits not on the base branch. Note the exact commit (`git rev-parse HEAD`) or changed paths.
2. Write ONE prompt for all 3 members: the target (PR number and URL, or "the current diff"), the commit or paths, the PR title and description if any, and this task: "Review this change blind for bugs, security, data loss, regressions and missing tests. Style is not a finding. Each finding: severity (must fix / should fix / nit), file:line, what breaks and when, the fix. End with VERDICT: OK or VERDICT: BLOCK."
3. Run the 3 members in parallel. Report any member that failed.
4. Merge: one list, deduped, sorted by severity then agreement (`3/3`, `2/3`, `1/3`). Confirm every 1/3 finding in the code before keeping it; drop it with a one-line reason otherwise. Tag each finding with the members that raised it.
5. If the arguments include `comment` and the target is a PR, post the merged list as ONE review, following the posting rules and body format in `~/.claude/commands/cr.md` (one `pulls/{pr}/reviews` call, inline comments, structured body). Otherwise do not post anything.

Return the merged findings, the final verdict (BLOCK if any confirmed must fix), and which member caught what.
