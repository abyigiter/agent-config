---
description: Wraps the built-in /code-review and always posts inline PR comments (adds --comment). Named cr so it does not shadow code-review.
argument-hint: [level] [PR number, branch, or path]
---
Before choosing an execution mode, a top-level invocation must follow Run state in `~/.claude/workflow-panes.md`. Run `agent-state run cr "<task>"` with the review arguments as the task. Stop on denial before launching or posting. Use the returned directory in either mode and record the result with `agent-state set <dir> status=done` after verification, or `status=failed` on failure. A nested helper (`HC_AGENT_ROLE` set) uses its parent run and leaves admission and completion to the parent.

**Pane (Herdr).** If `HC_TERMINAL_ID` is set and `HC_AGENT_ROLE` is not, run the review as a live pane instead, per `~/.claude/workflow-panes.md` (role `cr`, `--fresh`, command `claude --permission-mode auto`, workflow name `cr`). The pane's task is exactly: `Run /cr $ARGUMENTS and follow it fully, including its verification step. Your report: the review URL, the finding counts per section, and the verification result.` Return that report and stop; do not run the steps below yourself. If `hc-agent` exits 3, continue below.

Before a top-level fallback review, including after exit 3, run `agent-state budget <dir> review`. Stop on any refusal before launching or posting and preserve the blocked status. Skip this charge inside a helper because `hc-agent` already charged the `cr` dispatch.

After admission and the review charge, call the Skill tool with skill `code-review`. Set `args` to `$ARGUMENTS --comment` followed by a newline and the ENTIRE posting rules block below, copied verbatim. The skill runs in a forked agent that cannot see this file, so rules left out of `args` are never followed.

After the agent finishes, verify with `gh api repos/{owner}/{repo}/pulls/{pr}/reviews`: exactly ONE new review by the user, with a non-empty body. If there are several or the body is empty, say so plainly and offer the delete-and-repost fix. Never report success without this check.

--- POSTING RULES (pass verbatim in args) ---
When posting to GitHub, post ALL findings as ONE review, never one comment per call:
`POST repos/{owner}/{repo}/pulls/{pr}/reviews` with `commit_id` (PR head SHA), `event: "COMMENT"`, a structured `body` (format below), and a `comments` array (`path`, `line`, `side: "RIGHT"`, `body` each). Build the JSON in a scratchpad file and send it with `gh api ... --input <file>`. Do not use `pulls/{pr}/comments` or the per-comment inline tool: each of those calls creates its own review.

Review `body` format (markdown, only the sections that apply, in this order). Never mention the effort level, flags, model, or finding counts like "4 important, 10 nits":

```
**Overall**
- 1-3 bullets: is the approach sound, and what is the main risk.

**Must fix (N)**
- What breaks and when, with the file ref (`file.ts:59`). One bullet per blocking finding.

**Should fix (N)**
- Real issues that are not blocking, with file refs.

**Nits (N)**
- One line each, or "N minor style nits inline" if they are all trivial.

**Tests**
- New or changed behavior that is untested and matters, one line each. Never tests for removed code. Omit if nothing.

**CI:** status of checks, and name any failed or cancelled one.
```

Get CI status with `gh pr checks <pr> --repo {owner}/{repo}`. Every bullet in the body must match an inline comment, and the section counts must match the `comments` array. Details live in the inline comments, the body only summarizes.
