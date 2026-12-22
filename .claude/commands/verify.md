---
description: Verifier (DeepSeek Flash Nitro via Pi) starts the app if needed and checks the change in the real browser with ego-browser; screenshots plus pass/fail per check. Read-only.
argument-hint: <what changed or what to check> [url]
---
Verify in the browser: $ARGUMENTS

Read `~/.claude/workflow-panes.md` first and follow it (role `verifier`). Workflow name: `verify`. Without panes, run the verifier command with `-p "<task>"` appended.

1. Build the check list yourself: from "$ARGUMENTS", plus the acceptance criteria of the plan if this follows `/implement`, plus `git diff --stat` for the UI files touched. Each check: page or route, steps, expected result. Then add the user paths that apply to the changed screen: empty state, error state, invalid or boundary input, refresh and back, double submit, missing or wrong permissions (another user's or project's data), a narrow screen, keyboard only. Max 10 checks; criteria first.
2. Find how the app runs: the repo's Makefile / package.json dev target and its URL, or the URL in the arguments. If a server already answers on that URL, reuse it.
3. Run `verifier` with this task:
   - "Load the ego-browser skill (`ego-browser skill`) and follow it. Use ego-browser only, no other browser tool.
   - First confirm <URL>, its API and the logged-in account are local or development. Production or a shared environment: stop and mark every check BLOCKED.
   - If <URL> does not answer, start the app with `hc-agent term app-<repo> -- <dev command>` from <repo root> (a helper of the main session, no pane) and wait until <URL> answers (max 3 minutes). Leave it running.
   - For each check: do the steps, take a screenshot to <dir>/verify-<n>.png, read the console errors and failed network requests, and mark PASS or FAIL with what you saw. A FAIL gives reproducible steps, expected and actual. Never pass from code or tests: only from what the running app showed. Error pages must show no stack trace, internal path, secret or another user's data.
   - Read-only: do not edit code, commit, or change data beyond what a check needs. If a check needs a login or real data you don't have, mark it BLOCKED and say what is needed.
   - Report: table of check, PASS / FAIL / BLOCKED, evidence, screenshot path; then console errors and failed requests; then UX notes as a first-time user (where you hesitated, what was unclear, with a concrete fix), apart from the bugs; then the exact command that started the app, if you started it."
   Then the checks and the URL.
4. If any check FAILs and a `worker` role from this run exists, offer to send the failures to it; do not send them unasked.

Return the verifier's table and screenshot paths. The app keeps running in `app-<repo>`, a helper of the main session: open it from the agents list, stop it with `hc kill app-<repo>`.
