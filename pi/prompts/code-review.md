---
description: Claude's built-in /code-review via the claude CLI, always posting inline PR comments. Args pass through, e.g. `high 42`. Runs as a Herdr pane when available.
---
**Pane (Herdr).** If `HC_TERMINAL_ID` is set, run the review as a live pane per `~/.claude/workflow-panes.md`: role `cr`, `--fresh`, command `claude --permission-mode auto`, files `/tmp/pi-code-review-cr-{prompt,out}.md`. The pane's task is exactly: `Run /cr $@ and follow it fully, including its verification step. Your report: the review URL, the finding counts per section, and the verification result.` Print its report unchanged and stop.

Otherwise (or if `hc-agent` exits 3), run this command exactly once and print its output unchanged. Do nothing else.

```bash
claude -p "/cr $@"
```

`/cr` always adds `--comment` and writes a structured review body, so findings post as inline comments on the PR. Give it a PR number or URL.
