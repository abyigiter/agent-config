---
description: "Code review with Pi agents: reviewer (Gemini 4 Neon via agy, then Cursor, then DeepSeek V4 Pro) reviews the PR, the main session posts ONE review with inline comments. Args: [level] <PR>, level low|medium|high|xhigh (default high)."
---
Review and post on PR: $@

No Claude here. Roles and panes per `~/.claude/workflow-panes.md`, Pi column. Workflow name: `cr`; `<dir>` is its run dir (Run state in the panes file).

1. Parse the arguments: an optional level (`low`, `medium`, `high`, `xhigh`; default `high`) and the PR number or URL. No PR: use the current branch's PR. Level sets the reviewer's `--level` and the bar: `low`/`medium` report only must-fix and clear should-fix findings; `high`/`xhigh` also nits and test gaps.
2. Resolve the PR yourself: `gh pr view <pr> --json number,title,body,url,headRefOid,baseRefName,files`. Take `OWNER/REPO` from the URL. Fetch the head without touching my checkout: `git fetch origin pull/<N>/head` (code at head: `git show <headRefOid>:<path>`). Save `gh pr diff <N> --repo OWNER/REPO` to `<dir>/pr-<N>.diff`.
3. Run `reviewer` (`--fresh`, reviewer command with `--level <level>`). Task: "Review PR #<N> (<title>) blind. The diff is in <dir>/pr-<N>.diff; read full files at the head with `git show <headRefOid>:<path>`. Do not edit files or check out branches. Look for bugs, security, data loss, regressions and missing tests; style is not a finding. A missing test is a finding only for new or changed behavior (a rule, branch, calculation, bug fix) that nothing covers. Never ask for tests of removed code, a feature that is gone, trivial code, or more cases for a branch that already has one. Ask for the one test that fails if the logic breaks. <level bar>. For every finding give: severity (must fix / should fix / nit), path, ONE line number on the NEW side of the diff (a line that is in the diff; no ranges or lists, pick the line where the fix goes), a 1-3 sentence comment saying what breaks and when and the fix. Then 1-3 Overall bullets and the test gaps that matter. Output findings as a list, one per finding, in exactly this form: `- [severity] path:line | comment`."
4. Build the review yourself:
   - Check every finding's `path:line` is on the new side of a diff hunk in `<dir>/pr-<N>.diff`. A finding whose line is not in the diff goes into the body only, with its file ref.
   - Check each finding against the code and drop the ones you can show are wrong (e.g. a claimed missing step that another script or file already handles). Do not add your own beyond what you confirm. Say in your report how many you dropped and why.
   - Get CI with `gh pr checks <N> --repo OWNER/REPO`.
5. Post it following the POSTING RULES block in `~/.claude/commands/cr.md` (from `--- POSTING RULES` to the end): ONE `POST repos/OWNER/REPO/pulls/<N>/reviews` with `commit_id` = headRefOid, `event: "COMMENT"`, the structured body (Overall, Must fix, Should fix, Nits, Tests, CI) and the `comments` array (`path`, `line`, `side: "RIGHT"`, `body`). Build the JSON in `<dir>/review-<N>.json` and send it with `gh api ... --input`. No findings at all: post one review whose body is the Overall bullets and CI, with no comments.
6. Verify with `gh api repos/OWNER/REPO/pulls/<N>/reviews`: exactly ONE new review by me with a non-empty body. If not, say so plainly and offer to delete and repost. Never report success without this check.

Report: the review URL, counts per section, and the verification result.
