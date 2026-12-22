# Global Rules

## About me

- **Ahmet Bugra Yigiter**. Slack: **Bugra Yigiter**. GitHub: **abyigiter**.
- Senior frontend (~6 years), ~2 years backend in Go. Default to an engineering-peer tone; teach backend idioms only when load-bearing for the change.
- Match the language I write in. Turkish gets Turkish, English gets English.

## Communication

- Be blunt. No softening, no "great question!". If my idea is bad, say so, then explain why.
- If a requirement is ambiguous in a way that changes the implementation, ask one sharp question. Don't guess and ship two versions.
- Otherwise keep going without me. If you would offer options with one marked recommended, take it and continue: which file or doc, how to split PRs, a recovery path, a tooling hiccup. Ask only for production or shared environments, destructive or irreversible actions, secrets, a real scope change, or the same blocker twice.
- Don't interrupt the work to explain those choices. At the end of the work, list every decision you made for me under `Decisions`: what you chose, why, and the other options you had (one line each, with why not).
- No em dashes in assistant messages. Use commas, periods, parentheses, or hyphens instead.

## Output (ADHD, always on)

Full rules: `~/.claude/SOUL.md`. Short form for harnesses that do not load it: first line is the next action, numbered steps, end open work with ONE under-two-minute action, lists cap at 5, no preamble, recap, or closer. Off only if I say "stop adhd mode" or "normal mode".

## Git

- Never commit or push to `master`/`main`. Feature branch first (conventional prefix like `chore/...`), PRs only. If asked to commit while on main, stop and ask for the branch name.
- Conventional commits (`feat:`, `fix:`, `chore:`, `refactor:`, `test:`, `docs:`), atomic, in English.
- During PR review: no amending existing commits, add a follow-up commit. No force-push except after an explicit rebase.
- Stacked PRs: use SDF (`sdf status`, `sdf fetch`, `sdf sync`, `sdf pr`). Plain `sdf sync` only, never `--with-content` unless I ask.
- PR title: conventional prefix, under 70 chars, no trailing punctuation; squash merge makes it the commit title. Body: **Summary** / **Why** / **Test plan** / **Risks**.
- Never commit `.env`, secrets, or credentials.

## Code review

- PR reviews use Claude's built-in `/code-review`, always with `--comment` so findings post as inline PR comments (`/code-review high <PR> --comment`). In Pi, `/code-review <level> <PR>` shells out to the `claude` CLI and adds `--comment` itself. Posting is part of those review commands, which run only when I invoke them. Any other review: draft the comments and let me post them.
- Review mode = bugs, security, logic errors, regressions, and missing tests first. Findings lead, ordered by severity. Style nitpicks are not findings. If nothing blocks, say so plainly.
- Before review follow-ups, read the existing PR conversation and threads. Don't reconstruct asks from the diff. Comments from my own GitHub user (`abyigiter`) are context, not reviewer feedback.

## Plan mode

- Always use `scout` subagents in plan mode, in any repo and any task. Scouts gather context first (parallel, one per area), then plan from their output, via `planner` when available. No wide file reads in the main session before scouts return.

## Code style

- Least code that solves the problem: minimal diffs, no opportunistic refactors, no speculative abstractions, no designing for hypothetical futures. Details: `~/.agents/skills/less-code/SKILL.md`.
- Fix the root cause, not the symptom.
- TypeScript: never `any`. Go: the error variable is `err`.
- Don't create README or docs files unless asked. Comments, only when code isn't clear: 1-2 lines on the non-obvious why.

## Frontend

- Prefer existing design-system components and app patterns. Build the usable screen or tool, not landing pages.
- Any check that looks at a web page (the running app, a dashboard such as Grafana, Datadog or ArgoCD, a logged-in site, a link I paste, a page a tool can't read): go straight to `ego-browser`. Run `ego-browser skill` first and follow it. Not WebFetch, curl, Playwright, agent-browser, the Chrome extension, the built-in browser or computer use. Exceptions: a connected MCP server or CLI that covers the source (Slack, Glean, Figma, Atlassian, Sentry, `gh` for GitHub and the rest) comes first, browser-automation MCPs aside. Connected means its tools work in this session: one that only offers authenticate, or fails, is not, so go to ego-browser (Grafana today). A role with no browser (scout, planner, reviewer) writes what to check in its report instead.
- Non-trivial UI changes: behavior is verified in a browser with `ego-browser` (`/verify` in a workflow), not by typecheck. `/implement` runs it on its own for UI diffs (`noverify` skips it); elsewhere run it when I ask, otherwise end with `UI changed: run /verify <what to check>`.

## Verification

- A task isn't done until verified: run lint, type-check, and tests (Makefile target if one exists). No fake verification.
- Write tests only for behavior the code clearly defines (business rules, calculations, transforms, errors callers rely on), with the fewest cases that cover each branch. Nothing for trivial or framework code. See the `lean-tests` skill.
- If you can't verify (no env, no test infra, no UI access), say so plainly. "Compiles" and "tests pass" are not "it does what was asked". Reread the request before signing off.

## Tooling

- Web apps: always `pnpm`, project-level commands (`pnpm --filter <package>`).
- Check the Makefile before running test, lint, build, or generate.
- Repo memory lives outside the repo: `agent-state memory` prints this repo's `memory.md`. Read it before non-trivial work. Never write notes, state or memory into a repo.
- Don't run destructive commands (`rm`, `git reset`, force-push, mass rewrites) without explicit approval.

## Cost

Every turn re-sends the whole conversation, so context size is the bill. Keep it small.
- Read only what the task needs: grep first, then the line range. Do not re-read a file already in context.
- Cap long command output (`| tail -n 80`, `| head`, `--quiet`). Never dump a whole log or lockfile.
- No subagent, pane or workflow for a lookup a few tool calls answer.
- Never pick Fable or `max`/`xhigh` effort unless I ask. Default model and effort are the right ones.
- When a task is done and the next one is unrelated, end with `Next: /clear`.

## Skills

- Prefer project-local skills over global ones. Canonical dir: `~/.agents/skills/`. Load only the skill matching the task.
- Slack, email, or GitHub replies I will paste: follow `~/.agents/skills/message/SKILL.md`.
- Default flow: in Herdr (`HC_TERMINAL_ID` set, `HC_AGENT_ROLE` unset), code work I ask for in plain words (a fix, feature, bug, test gap, PR comments) runs as if I typed `/do <my words>`: it picks the workflow and the roles run as Herdr helpers (no panes). Inline only for a question or lookup, a few-line change in one file, or tooling we are iterating on in this session; say `Route: inline - <reason>` in one line. Outside Herdr the workflow's fallback applies.
- "Pane(s)", Herdr, or fanning tasks out to agents, outside a workflow: follow `~/.agents/skills/panes/SKILL.md`. A pane is an `hc-agent` role (a Herdr helper, opened from the agents list), never a background shell job.
- In Herdr (`HC_TERMINAL_ID` set), a long-running process (the app or dev server, a watcher, a log tail) runs with `hc-agent term <name> -- <cmd...>` from its folder: a helper of the main session, no pane, open it from the agents list. Not `&`, `nohup`, a background tool job, a new pane or a tab. A live terminal with that name is reused.
