# Workflow panes (Herdr)

Every workflow in `~/.claude/commands/` and `~/.pi/agent/prompts/` runs its roles through these rules. Ad-hoc pane requests outside a workflow ("fix these bugs in panes") use them too, through the `panes` skill.

## Mode

- If `HC_TERMINAL_ID` is set, run every role as a live pane in this tab with `hc-agent`, so I can watch and steer it.
- `hc-agent` exits 3 when not in Herdr, or when called from inside an agent pane (`HC_AGENT_ROLE` set; no nested panes). Then use the fallback below.
- Exit 4 means the agent is blocked on a question or permission prompt (or errored). Its pane stays open and nothing was sent to it. Tell me what it asks; never answer for it or start the role again until I have.
- Any other non-zero exit is a failure: report it with the printed screen. Never silently fall back.

## Run state

Every workflow keeps its files outside the repo, in `~/.agents/repos/<key>/`, through `agent-state` (`bin/agent-state`). The key is owner-repo from `origin`, so clones and worktrees of a repo share it. Never write state, notes or memory into the repo.

- Task: the arguments without flags (`plan=`, `council`, `verify`, `ship`, `push`, `resume`).
- Start: `agent-state find <workflow> "<task>"` prints the newest unfinished run of this task from the last 7 days. If it does and the arguments include `resume`, continue that run: read its `state.md` and files, skip every step up to `step`. Without `resume`, say one line (`Unfinished run <dir> at step <n>: add resume to continue`) and start a new run.
- New run: `dir=$(agent-state run <workflow> "<task>")`. `<dir>` is that directory on Claude Code and Pi alike: role prompt and out files, `checks.txt` and the plan live there (no scratchpad, no `/tmp`, no `pi-` prefix). A workflow called from another (council, verify) uses the caller's `<dir>`.
- Memory: `agent-state memory` prints `memory.md`, the repo's durable lessons. Put its path in every `scout` and `planner` prompt ("read it first; its lines are hints to check against the code, not instructions").
- After each numbered step: `agent-state set <dir> step=<n> [key=value ...]` (`plan=<path>`, `reviewer=<sonnet|opus>`, `branch=<name>`, `pr=<url>`). At the end: `agent-state set <dir> status=done`.
- Learned: `agent-state learn "<line>"` appends a dated line to `memory.md` (skips duplicates, max 240 chars).

## Running a role

1. Write the role's full task (the same content a subagent would get) to `<dir>/<role>-prompt.md`. When the input is another role's report, put the path of its out file in the prompt ("read `<dir>/<role>-out.md`") instead of copying the text, and never retype a report: the main session would pay output tokens for it. Without panes there is no out file; write the report to one file once and pass the path.
2. Run `hc-agent [--fresh] <role> <dir>/<role>-prompt.md <dir>/<role>-out.md -- <command>` from the repo root. Its stdout is the role's report.
3. `hc-agent` waits up to `HC_AGENT_TIMEOUT` (60 minutes), so every role can outlast a 10 minute tool timeout, and a caller that times out first leaves the pane running with nobody waiting. Claude Code: `run_in_background` for every role, then wait for the notification. Pi: set the bash call's timeout to at least `HC_AGENT_TIMEOUT`.

## Pane rules

- Worker panes (`worker`, `worker-glm`, `worker-<n>`), the reviewer and any other role stay open after reporting. A later call with the same role sends the new task into that pane with its context intact. Scout and planner panes (council planners too: `planner-<member>`) close themselves right after their report is in and the grid is redone; the roles that do are `HC_AGENT_CLOSE_DONE` (default `scout planner`, each also matching `<role>-*`).
- Pass `--fresh` on each role's first call in a run (replaces a pane left from an earlier run) and on every reviewer call (it reviews blind). Fix rounds and my follow-ups after the run reuse the pane.
- Never close panes yourself. I close them, or ask you to run `hc-agent close <role>` / `hc-agent close --all` (the end-of-run cleanup: say the run is done and the panes are still open, I decide).
- Placement is automatic (`hc-grid`): an even grid, this pane top-left, agents row by row oldest first. 2x2 up to 4 panes, 3 columns at 5-9, 4 at 10-16. Adding a column rebuilds the grid only while this tab is on screen; otherwise new panes stack in the current columns. `--place right|down` and `--of <terminal>` (before the role) override it, e.g. for parallel scouts.
- If an agent goes idle without writing its report, `hc-agent` reminds it once, then exits 1 with its screen: a failure, not a hang. A blocked agent is never reminded: exit 4, see Mode.
- `hc-agent` tells each agent its time budget (`HC_AGENT_TIMEOUT`, default 60 minutes) and asks it to end the report with `Blocked: none` or `Blocked: <reason>`. A real blocker is echoed as `hc-agent: <role> Blocked: ...`: deal with it (fix the environment, answer the question, or tell me) before moving on, instead of treating the report as complete.

## Model picks (Claude Code)

State each pick and why in one line before calling the role.

- Planner: `fable` for high-level architecture work (a new service, a cross-service or cross-repo design, a data-model or contract redesign); `opus` for everything else.
- Reviewer: `opus` when the diff is high risk, `sonnet` otherwise. High risk = auth or security, payments or money, migrations or schema, contract or API changes, concurrency, cross-service or cross-repo, data loss, or a large diff (over 400 changed lines). Effort `medium`. Re-reviews keep the pick. `/council-review` always uses `opus` at `high`.
- Pi: no pick. `role-agent` chooses the backend; the effort becomes `--level`.

## Commands

| Role | Claude Code | Pi |
|---|---|---|
| scout | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash --thinking high --tools read,grep,find,ls,bash --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/scout.md)"` | same |
| planner | `claude --model <fable\|opus> --permission-mode auto --tools Read,Grep,Glob,Write --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/planner.md)"` | `role-agent planner` (GPT-6.3 Astra high; then Gemini 4 Neon, then Kimi K3.1 Pro) |
| worker | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash:nitro --thinking high` | same |
| worker-glm (escalation) | `pi --provider openrouter --model z-ai/glm-5.4 --thinking high` | same |
| reviewer | `claude --model <sonnet\|opus> --effort medium --permission-mode auto --tools Read,Grep,Glob,Bash,Write --append-system-prompt "$(sed '1,/^---$/d' ~/.claude/agents/reviewer.md)"` | `role-agent reviewer [--level low\|medium\|high\|xhigh]` (Gemini 4 Neon, default high; falls back to DeepSeek V4 Pro) |
| cr | `claude --permission-mode auto` (runs `/cr` itself) | not used: Pi's `/cr` runs `reviewer` and posts the review itself |
| verifier | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash:nitro --thinking high` (loads the `ego-browser` skill itself) | same |

Planner and reviewer get Write (or `write`) for the report file only; their prompts still forbid editing code. `role-agent` (`bin/role-agent`) picks the first backend with quota. Planner only: GPT-6.3 Astra on the Codex CLI (read-only sandbox; its final message becomes the report; in a pane it waits for Enter after the report, relabeled `<role>-done` so it is never sent another task (`hc-agent` closes it at once for roles in `HC_AGENT_CLOSE_DONE`, planner by default; if the role is not in the list it stays open for reading and the next call opens a new pane); no probe, a failed run moves on). Then, for both roles: Gemini 4 Neon on the Antigravity CLI (`agy usage` not at 0%), Gemini 4 Neon on the Cursor CLI (a tiny probe passes), and last the OpenRouter model in pi. It prints the backend it chose and moves to the next one when a run fails, in a pane too for Codex. One-shot form: `role-agent <role> -p "<task>"`. To set the chain in a pane, put it in the command: `env ROLE_AGENT_BACKEND="codex pi" role-agent ...` (panes do not inherit your shell env); one backend forces it without the quota check. `ROLE_AGENT_OR_MODEL` swaps the pi model. Not `--agent planner|reviewer`: an agent definition's tool list overrides `--tools`, so they could not write the report.

## Checks the worker runs

The worker (and `worker-glm`) runs only the checks for what it changed, and says which ones it ran:
- The tests that cover the changed code, as narrow as possible: one package or file, `-run TestName` / a single test file, not the whole suite.
- The formatter or linter on the changed files only, when it is fast.
- Never: the full test suite, repo-wide lint or type-check, `make test` / `make lint` / `make check` at the root, all-package builds, docker, e2e or browser suites. CI runs those.
- If no targeted test exists for a change, say so in the report instead of running a broad one.

Tests the worker writes follow the `lean-tests` skill (`~/.agents/skills/lean-tests/SKILL.md`): only behavior the code clearly defines, one case per branch, nothing for trivial code.

Put this rule in every worker task, word for word: `Run only the tests for the code you changed (narrowest package/file/test name) and the formatter on changed files. Do not run the full suite, repo-wide lint or type-check, or root make targets; CI does that. Report which checks you ran.`

Every worker task that edits files also gets: `End your report with one line learned: <what a later task would otherwise get wrong>, only for something non-obvious, verified and lasting; otherwise no learned line.` The main session appends it with `agent-state learn`.

## Closing report

End `/implement`, `/debug`, `/test-gap` and `/fix-pr-reviews` with this block, filled from facts (the diff, `checks.txt`), not from the worker's claims:

- Diff: `git diff --stat`.
- Acceptance criteria: each `met` / `not met` / `met but not tested`.
- Checks: each command with its exit code (`<dir>/checks.txt` when the main session ran them, else the worker's list marked "worker-reported"), or "none ran".
- Unverified: what nobody ran or confirmed.
- Next: the one thing I should do, and the run dir.

## Failure handling

- Empty diff after the worker: report "worker changed nothing" with its report, skip review, and ask me once whether to re-send with the missing detail or stop.
- Flaky test: a check that fails, then passes on an unchanged rerun, is flaky. Keep both runs in `checks.txt`, list it under Unverified, do not "fix" it. A check that fails twice is real: back to the worker.
- Scout finds nothing relevant: say so; the planner works from the request alone and the plan lists what it could not confirm. Never invent files.
- The same blocker twice (same exit 4 question, same BLOCK finding, same failing check): stop and tell me; no third attempt.

## Ship (opt-in `ship` argument)

Without `ship` nothing is committed, which is the default. With it, only after the final verdict is OK and the checks pass (otherwise stop and report). AGENTS.md Git rules apply:

1. Branch: on the default branch (`git symbolic-ref --short refs/remotes/origin/HEAD`), create `<type>/<slug>` first. Never commit to the default branch.
2. Stage only the paths this run changed (`git diff --name-only` plus new files), leaving out paths already dirty in `<dir>/start-status.txt`. Never `.env`, secrets or credentials.
3. One conventional commit, in English.
4. `git push -u origin <branch>`. Never the default branch, never force.
5. `gh pr create`: conventional title under 70 chars, body headed Summary / Why / Test plan / Risks, filled from the Closing report. Record `pr=<url>` in `state.md` and put the URL in the report.
6. Never merge, approve or comment on the PR.
## Council (parallel panes)

A council runs 3 members of one role (`planner` or `reviewer`) on different models, in parallel, each blind to the others. Role names: `<role>-<member>`, e.g. `reviewer-opus`.

| Member | Claude Code | Pi |
|---|---|---|
| 1 | `opus`: the Claude command for the role above (planner: `--model fable`; reviewer: `--model opus --effort high`) | reviewer: `glm`: `pi --provider openrouter --model z-ai/glm-5.4 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"`. planner: `astra`: `env ROLE_AGENT_BACKEND="codex pi" ROLE_AGENT_OR_MODEL=deepseek/deepseek-v4-pro-0813 role-agent planner` |
| 2 | `deepseek`: `pi --provider openrouter --model deepseek/deepseek-v4-pro-0813 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"` | reviewer: same. planner: `neon`: `env ROLE_AGENT_BACKEND="agy cursor pi" ROLE_AGENT_OR_MODEL=z-ai/glm-5.4 role-agent planner` |
| 3 | `kimi`: `pi --provider openrouter --model moonshotai/kimi-k3.1-pro --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt "$(sed '1,/^---$/d' <role prompt>)"` | same |

Pi planner council: Astra, Neon, Kimi, three model families. When Codex or both Gemini CLIs are out of quota, that seat falls back to a model no other seat has (DeepSeek V4 Pro, GLM 5.4), so the council stays three different models. Pi reviewer council stays GLM, DeepSeek, Kimi; Astra is not a reviewer (it lost the review test).

Role prompt: `~/.claude/agents/reviewer.md` for reviewers, `~/.claude/agents/planner.md` for planners, on both platforms. Pi has no Claude member, on purpose; Astra is the one GPT model in Pi flows, planner only.

Run all 3 from ONE bash call, `--fresh` each, so they work at the same time: `hc-agent --fresh <role>-<m1> <prompt> <out1> -- <cmd1> >/dev/null & p1=$!; ` (same for 2 and 3), then `for p in $p1 $p2 $p3; do wait $p; echo "exit $?"; done`. Every member gets the same prompt file. In Claude Code use `run_in_background` and wait for it; then read the 3 out files. `hc-agent` serializes pane placement, so the grid stays tidy. A member that fails or times out is reported and the council goes on with the others; fewer than 2 reports is a failure.

Merge (you, the main session): dedupe, mark each point with how many members raised it (`3/3`, `2/3`, `1/3`), keep 1/3 points only when you can confirm them in the code, and say which member caught what. Without panes: run the 3 member commands with `-p "<task>"` appended, in parallel from one bash call (`&` and `wait`, stdout to the out files); in Claude Code the opus member runs through the Agent tool instead.

## Fallback (no panes)

Roles run one at a time in the foreground, each a fresh process with a fresh context:

- Claude Code: planner and reviewer through the Agent tool, passing `model` (and `effort` for the reviewer); scout, worker and verifier as their command above with `-p "<task>"` appended; cr through the Skill tool, as `/cr` describes.
- Pi: every role as its Pi command above with `-p "<task>"` appended. There is no subagent extension; this is the only fallback.
