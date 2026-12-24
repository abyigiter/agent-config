# Workflow panes (Herdr)

Every workflow in `~/.claude/commands/` and `~/.pi/agent/prompts/` runs its roles through these rules. Ad-hoc pane requests outside a workflow ("fix these bugs in panes") use them too, through the `panes` skill.

## Mode

- If `HC_TERMINAL_ID` is set, run every role with `hc-agent` as a live Herdr helper of this session. It gets no pane: it is listed under this session in Herdr's agents list, and I open it from there (floating window) when I want to watch or steer it.
- `hc-agent` exits 3 when not in Herdr, or when called from inside a role (`HC_AGENT_ROLE` set; no nested roles). Then use the fallback below.
- Exit 4 means the agent is blocked on a question or permission prompt (or errored). It stays alive and nothing was sent to it. Tell me what it asks; never answer for it or start the role again until I have.
- Any other non-zero exit is a tooling failure (role died, `hc-agent` error, exit 141): retry the same call once with `--fresh` and keep going. Only a second failure of the same call stops the run: report it with the printed screen. Never fall back silently: every retry goes in the Closing report.
- Write run files (`<role>-prompt.md`, `decisions.md`, `report.md`, notes) with your file-write tool, never with `cat <<EOF` or `echo >` in a shell command. Each shell command is one tool call that starts with the program itself (`hc-agent ...`, `agent-state ...`, `git ...`): no `VAR=...` prefix, no `set -e`, no chaining after a file write; spell out the run dir path instead of a variable. Permission allow rules (Claude Code, Antigravity) match only the first program, so anything else falls to the auto-run safety check, which times out on long commands and stops the run for my approval.
- Keep going on your own. Do not stop to ask me about anything a reasonable engineer would just decide: a tooling hiccup, which role to reuse, a recovery path, a small fix to `~/agent-config` tooling (make it, and name it in the Closing report). If you would offer me options, pick the recommended one and continue; note it in `<dir>/decisions.md` (what, why, the other options and why not) and list it under Decisions in the Closing report. Stop and ask only for: production or shared environments, destructive or irreversible actions (force-push, deleting data or branches), secrets, a real scope change, or the same blocker twice.
- Standing order: when I say not to ask me ("don't ask", "I'm away", "run overnight"), record it before acting on it: `agent-state set <dir> standing_order=<my words, and when it ends>`. While `standing_order` is set in `state.md` (read it again after compaction and on `resume`), ask me nothing, no question tool: decide what you would have asked, log it in `decisions.md`, and continue. The limits stay: it allows no push beyond the run's own branch, no merge, no production or shared environment, nothing destructive, no secrets, no spending. Something only I can decide: write the question to `report.md`, set `status=blocked`, and stop. When the run ends, the Closing report lists every decision under Decisions.

## Run state

Every workflow keeps its files outside the repo, in `~/.agents/repos/<key>/`, through `agent-state` (`bin/agent-state`). The key is owner-repo from `origin`, so clones and worktrees of a repo share it. Never write state, notes or memory into the repo.

- Task: the arguments without flags (`plan=`, `lane=`, `council`, `verify`, `noverify`, `ship`, `noship`, `nosteward`, `push`, `resume`).
- If `AGENT_STATE_RUN` is set, validate and reuse it with `agent-state run <workflow> "<task>"` before doing anything else. Stop if validation fails. Skip discovery even when given `resume`.
- Otherwise `agent-state find <workflow> "<task>"` prints the newest active direct run for this task. With `resume`, validate it as described below before continuing from its saved step. Without `resume`, say one line (`Unfinished run <dir> at step <n>: add resume to continue`) and start a new run.
- Admission is mandatory: `agent-state run` admits the new run through the Factory scheduler limits (pause, capacity, declared conflicts, provider quota) and binds its budget before any work. If it fails (`agent-state: <reason>`), stop here, in the current terminal, with that reason. Do not create a worktree, dispatch a role or do any other workflow work. A validated resume of an active run reuses its slot without a new admission; with `AGENT_STATE_RUN` set, `agent-state run` only revalidates that active run and prints it.
- Resuming a run: after a successful interactive `agent-state find <workflow> "<task>"` with `resume`, run `agent-state set <dir> status=running` and wait for it to succeed before continuing work; it re-admits the run (capacity, pause, quota, declared conflicts) and re-checks its existing budget. The same command resumes a `blocked` or `failed` run, keeping its budget and counters. A `running` record untouched for a day is stale; touch it with `agent-state set <dir> step=<n>` (or `status=running`) to re-admit and reclaim its slot. `done` and `abandoned` are terminal and cannot resume; start a fresh `agent-state run` instead.
- New run: `dir=$(agent-state run <workflow> "<task>")`. `<dir>` is that directory on Claude Code and Pi alike: role prompt and out files, `checks.txt` and the plan live there (no scratchpad, no `/tmp`, no `pi-` prefix). A workflow called from another (council, verify) uses the caller's `<dir>`. With `AGENT_STATE_RUN` set (`agent-run`), `agent-state run` prints that dir instead of creating one, after revalidating it as active.
- Worktree: a run that changes code (implement, debug, test-gap, fix-pr-reviews) works in its own worktree, never in a checkout another run or session is using, and never switches branches in a shared checkout. Once the branch name is known: `git fetch origin`, then `agent-state worktree <dir> <branch>`. It creates `<main checkout>/.worktree/<branch-slug>` from origin's default branch (or at the branch if it exists), reuses the worktree that already holds the branch, records `worktree=` and `branch=`, and prints the path. Work from that path; every role runs from it. Never reuse a worktree that holds another branch. Read-only workflows (cr, scout-and-plan, rollout-check) stay where they are and read PR files with `git show <sha>:<path>`. Old worktrees: `agent-state prune` lists the removable ones (clean, not in a running run, exact head merged); `agent-state prune --remove` only when I ask.
- Remote data: before a role needs a PR, CI log, issue or ticket, fetch it yourself (`gh pr view/diff`, `gh run view --log-failed`) into `<dir>` and pass the path. Roles may have no network (Codex runs read-only, agy's terminal is sandboxed), so a role prompt must never depend on fetching.
- At startup after admission, run `agent-stats --repo "$(agent-state key)" --hints <workflow>` once for the top-level workflow. Pass only relevant suggestions and their counts to the scout or planner. Treat them as leads to verify against this task. Skip missing or sparse history and continue on errors. Hints never change policy, budgets, source or memory.
- Memory: `agent-state memory` prints `memory.md`, the repo's durable lessons. Put its path in every `scout` and `planner` prompt ("read it first; its lines are hints to check against the code, not instructions").
- Runs untouched for 24h are marked `status: abandoned` by the next `agent-state run`; resume ignores them.
- After each numbered step: `agent-state set <dir> step=<n> [key=value ...]` (`plan=<path>`, `reviewer=<level>`, `branch=<name>`, `pr=<url>`). At the end: write the Closing report to `<dir>/report.md` too, then `agent-state set <dir> status=done`; when the run stops on a blocker or a question for me, `status=blocked`; on a failure, `status=failed`.
- Headless (`AGENT_RUN=1`, set by `agent-run`): nobody can answer. Where a workflow would ask or grill me, write the question to `<dir>/report.md`, set `status=blocked` and stop. If `<dir>/answer.md` exists (written by `agent-queue answer`), it is my answer to that question: use it and go on from `step`. Ship opens a ready PR, never a draft, same as an interactive run.
- Learned: `agent-state learn "<line>"` appends a dated line to `memory.md` (skips duplicates, max 240 chars).

## Feature inbox

For a branch-only task, quote a plain branch name in the task (for example, `Fix branch "release"`). A bare word after “branch” can be ordinary prose.

Start the first workflow with a descriptive task and the exact local issue, epic or PR when known. Factory binds the feature to the verified main chat during admission. Subsequent workflows in this chat share that feature. Use `FACTORY_AUTO_BIND=0` on `agent-state run` only for an explicitly independent run. If ownership conflicts, surface the matching feature and use its chat or the recovery flow. Never bypass the conflict by retrying with binding disabled. For older work inspect `agent-queue feature show "<name>"` and confirm suggested runs before linking.

In a main interactive Herdr chat, after admission and before handing back a completed step or closing a run, check `agent-queue feature pull` from the repo. Skip this in helpers, queued or headless runs and the global manager. Empty output means this chat owns no feature. A bound chat gets its oldest outstanding follow-up and the count. Never treat a queued message as approval for posting, merging, deletion or a new scope.

Only take a follow-up at a safe boundary. Keep unrelated changes out of the current branch. A separate change goes through the normal workflow and admission in this same chat. Include the item ID in the handoff. After verifying completion, run `agent-queue feature ack "<name>" <id>` and pull again. Leave blocked, incomplete or interrupted items outstanding. The same item returning on another pull is a reminder, not a second assignment.

## Running a role

`hc-agent` charges a review before each reviewer launch and a retry before each worker launch after the first. If a task budget blocks a launch, stop the workflow as blocked. Do not escalate or start another backend. Waiting for the same helper is free.

1. Write the role's full task (the same content a subagent would get) to `<dir>/<role>-prompt.md`. When the input is another role's report, put the path of its out file in the prompt ("read `<dir>/<role>-out.md`") instead of copying the text, and never retype a report: the main session would pay output tokens for it. Without panes there is no out file; write the report to one file once and pass the path.
2. Run `hc-agent [--fresh] [--keep] <role> <dir>/<role>-prompt.md <dir>/<role>-out.md -- <command>` from the repo root. Its stdout is the role's report.
3. `hc-agent` waits up to `HC_AGENT_TIMEOUT` (60 minutes), so every role can outlast a 10 minute tool timeout, and a caller that times out first leaves the role running with nobody waiting. Never give a role a deadline or time budget in its prompt: it makes agents rush and cut corners. Exit 124 means the role is still working: read its screen (`hc read <t>`); if it is making progress, wait again (`hc-agent wait`); if it is looping or stuck, steer it (`hc send <t>`, or I open it from the agents list). Never kill or hurry a role for time alone. Claude Code: `run_in_background` for every role, then wait for the notification. Pi: set the bash call's timeout to at least `HC_AGENT_TIMEOUT`.
4. Parallel roles: start each with `hc-agent --no-wait ...` (same arguments; prints a handle at once), then one `hc-agent wait <handle>...`. It prints each report under `=== <role> exit <n>` and exits 4 if any role is blocked, else with the first failure, else 0. Without panes: the `-p` commands with `&` and `wait`, stdout to the out files.

One scout is the default. Fan out only when the task clearly spans areas: one scout per area (`scout-main` for this repo, `scout-<sibling>` per sibling repo, `scout-contracts` for a contracts or API-spec repo), each `--fresh` with its area in the prompt, started in parallel as in step 4. The planner gets every scout's out file path.

## Role result

Every role ends its report with a fenced `json` block. Put this in every role task, word for word: `End your reply with a fenced json block: {"role":"<role>","status":"ok|blocked|error","files":["<path>"],"ac":[{"id":"AC1","pass":true}],"blocker":"","learned":""}. Reviewers add "verdict":"OK|OK with notes|BLOCK". files: paths you changed (worker) or the ones that matter most. blocker: why, when status is not ok. learned: one non-obvious, verified, lasting lesson a later task would otherwise get wrong, else "".`

`role-result <out-file> [field]` validates it (exit 2 when missing or invalid) and prints it, or one field (lists one item per line, `ac` as `<id> pass|fail`). Branch on it, not on the prose:
- Missing or invalid: `hc-agent` already asked the role once to add it. Still missing: a failure.
- Scout, planner, reviewer: `blocked` is handled like exit 4 (tell me the `blocker`), `error` is a failure. Worker: either one starts the Escalation ladder.
- Reviewer `verdict` BLOCK, or any `ac` fail: the fix round.
- `learned` not empty: `agent-state learn "<learned>"`.
- A worker `files` entry missing from `git diff --name-only`: list it under Unverified.

## Role rules

- Helpers close after a successful report. The main agent decides whether to pass `--keep` when it has a specific follow-up for that helper. Omit it on the last call so the helper closes. If the follow-up drops out, close only the idle role you kept with `hc-agent close <role>`.
- Pass `--fresh` on each role's first call in a run and every reviewer call for a blind review. Omit it for a follow-up to reuse a kept role. If the role already closed, supply the previous report and relevant context in the new prompt.
- Leave active, blocked and failed helpers available for recovery. Never use `close --all` unless I ask.
- Roles never add panes to the tab, so any number can run in parallel. To give one a pane, I open it from the agents list and press keep.
- Long-running terminals (the app or dev server, a watcher, a log tail) go the same way, from the main session or from inside a role: `hc-agent term <name> -- <cmd...>` from the folder it should run in. It starts a helper of the main session with no pane, or reuses a live terminal with that name. Never `&`, `nohup`, a new pane or a tab for these. Leave them running; I stop them (`hc kill <name>`).
- If an agent goes idle without writing its report, `hc-agent` reminds it once, then exits 1 with its screen: a failure, not a hang. A blocked agent is never reminded: exit 4, see Mode.
- `hc-agent` asks each agent to end the report with `Blocked: none` or `Blocked: <reason>`. A real blocker is echoed as `hc-agent: <role> Blocked: ...`: deal with it (fix the environment, answer the question, or tell me) before moving on, instead of treating the report as complete.

## Model picks (Claude Code)

State each pick and why in one line before calling the role.

- Planner: GPT-6.3 Astra via `role-agent planner` (no Claude pick; then Gemini 4 Neon, then Kimi K3.1 Pro). Level `high`. Fable only when I ask for it.
- Reviewer: GPT-6.3 Astra through `role-agent` (no Claude pick). Level `high` when the diff is high risk, `medium` otherwise. High risk = auth or security, payments or money, migrations or schema, contract or API changes, concurrency, cross-service or cross-repo, data loss, or a large diff (over 400 changed lines). Re-reviews keep the level. `/council-review` keeps its own seats (Opus at `high`, Astra, Kimi).
- Pi: no pick. `role-agent` chooses the backend; the effort becomes `--level`.

## Commands

Antigravity uses the Pi column for every role: the same models, `role-agent` chains, panes and fallback (its skills mirror the Pi prompts, see `antigravity/`).

Codex (the `cr` and `implement` skills in `codex/skills/`) uses the Pi column too, with one change: the reviewer is `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level ...]`, so GPT-6.3 Astra reviews (read-only sandbox, final message is the report) and Gemini 4 Neon then DeepSeek V4 Pro are the fallback. The planner is already Astra first in `role-agent`. Scout and worker stay DeepSeek via Pi.

| Role | Claude Code | Pi |
|---|---|---|
| scout | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash-1214 --thinking high --tools read,grep,find,ls,bash --append-system-prompt ~/.agents/roles/scout.md` | same |
| planner | `role-agent planner` (GPT-6.3 Astra high on Codex, read-only, final message is the report; then Gemini 4 Neon, then Kimi K3.1 Pro). Only when I ask for Fable: `claude --model fable --permission-mode auto --tools Read,Grep,Glob,Write --append-system-prompt-file ~/.agents/roles/planner.md` | `role-agent planner` (GPT-6.3 Astra high; then Gemini 4 Neon, then Kimi K3.1 Pro) |
| worker | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash-1214:nitro --thinking high` | same |
| worker-flash (capacity retry) | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash-1214 --thinking high` (no `:nitro`, so any provider can serve it) | same |
| worker-gemini (tier 2) | `role-agent worker` (Gemini 4 Neon high on the Antigravity CLI, edits with permission prompts off and CC Safety Net on; then Gemini 4 Neon on the Cursor CLI, then DeepSeek V4 Pro in pi) | same |
| worker-sonnet (tier 3) | `claude --model sonnet --permission-mode auto --append-system-prompt-file ~/.agents/roles/worker.md` | not used |
| worker-opus (tier 4) | `claude --model opus --permission-mode auto --append-system-prompt-file ~/.agents/roles/worker.md` | not used |
| worker-pro (tier 3, Pi) | not used | `pi --provider openrouter --model deepseek/deepseek-v4-pro-0813 --thinking high` |
| reviewer | `env ROLE_AGENT_BACKEND="codex agy cursor pi" role-agent reviewer [--level low\|medium\|high\|xhigh]` (GPT-6.3 Astra, read-only sandbox, final message is the report; then Gemini 4 Neon, then DeepSeek V4 Pro) | `role-agent reviewer [--level low\|medium\|high\|xhigh]` (Gemini 4 Neon, default high; falls back to DeepSeek V4 Pro) |
| cr | `claude --permission-mode auto` (runs `/cr` itself) | not used: Pi's `/cr` runs `reviewer` and posts the review itself |
| verifier | `pi --provider openrouter --model deepseek/deepseek-v4.1-flash-1214:nitro --thinking high` (loads the `ego-browser` skill itself) | same |

Planner and reviewer get Write (or `write`) for the report file only; their prompts still forbid editing code. `role-agent` (`bin/role-agent`) picks the first backend with quota. Planner only: GPT-6.3 Astra on the Codex CLI (read-only sandbox; its final message becomes the report; under `hc-agent` it is relabeled `<role>-done` after the report and ends, so it is never sent another task and the next call starts a new one; no probe, a failed run moves on). Then, for both roles: Gemini 4 Neon on the Antigravity CLI (`agy usage` not at 0%), Gemini 4 Neon on the Cursor CLI (a tiny probe passes), and last the OpenRouter model in pi. It prints the backend it chose and moves to the next one when a run fails, under `hc-agent` too for Codex. One-shot form: `role-agent <role> -p "<task>"`. To set the chain for an `hc-agent` role, put it in the command: `env ROLE_AGENT_BACKEND="codex pi" role-agent ...` (roles do not inherit your shell env); one backend forces it without the quota check. `ROLE_AGENT_OR_MODEL` swaps the pi model. Not `--agent planner|reviewer`: an agent definition's tool list overrides `--tools`, so they could not write the report.

## Checks the worker runs

Every worker tier runs only the checks for what it changed, and says which ones it ran:
- The tests that cover the changed code, as narrow as possible: one package or file, `-run TestName` / a single test file, not the whole suite.
- The formatter or linter on the changed files only, when it is fast.
- Never: the full test suite, repo-wide lint or type-check, `make test` / `make lint` / `make check` at the root, all-package builds, docker, e2e or browser suites. CI runs those.
- If no targeted test exists for a change, say so in the report instead of running a broad one.

Tests the worker writes follow the `lean-tests` skill (`~/.agents/skills/lean-tests/SKILL.md`): only behavior the code clearly defines, one case per branch, nothing for trivial code.

Put this rule in every worker task, word for word: `Run only the tests for the code you changed (narrowest package/file/test name) and the formatter on changed files. Do not run the full suite, repo-wide lint or type-check, or root make targets; CI does that. Report which checks you ran.`

Every worker task also gets the Role result rule; the main session appends its `learned` field with `agent-state learn`. A reviewer's `learned` on a BLOCK is appended too: that is where most repo lessons come from.

## Checks preflight

The plan's Checks are commands the planner wrote without running them, and a wrong `-C` dir, a missing target or a tool not on PATH looks like a failing change later. Before the worker starts, run `agent-state precheck <dir> -- <cmd>` for each command in the plan's Checks section (it runs nothing: it checks the program is on PATH and, for make, that `make -n` accepts the dir and target; results in `<dir>/precheck.txt`). A broken one: fix the command in the plan file yourself when the fix is clear from the repo (the right dir, a target from the Makefile, `grep` for a missing `rg`) and log it in `decisions.md`; otherwise send the planner one line naming the broken commands. Never start the worker with a broken check.

## Closing report

End `/implement`, `/debug`, `/test-gap` and `/fix-pr-reviews` with this block, filled from facts (the diff, `checks.txt`), not from the worker's claims:

- Diff: `git diff --stat`.
- Acceptance criteria: each `met` / `not met` / `met but not tested`.
- Checks: each command with its exit code (`<dir>/checks.txt` when the main session ran them, else the worker's list marked "worker-reported"), or "none ran".
- Unverified: what nobody ran or confirmed.
- Timings: each `<role>_secs` from `state.md` (written by `hc-agent`, summed over rounds), slowest first, in minutes. Name the slowest step.
- Decisions: every choice made without asking me (from `<dir>/decisions.md`): what was chosen, why, and the other options with why not. Retries after tooling failures go here too. `none` if there were none.
- Next: the one thing I should do, and the run dir.

## Failure handling

- Empty diff after the worker: report "worker changed nothing" with its report, skip review, and ask me once whether to re-send with the missing detail or stop.
- Flaky test: a check that fails, then passes on an unchanged rerun, is flaky. Keep both runs in `checks.txt`, list it under Unverified, do not "fix" it. A check that fails twice is real: the Escalation ladder.
- Scout finds nothing relevant: say so; the planner works from the request alone and the plan lists what it could not confirm. Never invent files.
- Provider capacity: a worker, scout or verifier that ends on an OpenRouter 429, `fleet_capacity_exhausted` or a provider timeout (exit 4 with that error on its screen, `hc read <t>`) is not a tier failure. Retry it once `--fresh` with the same command without `:nitro` (role `<role>-flash`; worker: the `worker-flash` row) and use that command for the rest of the run. Still failing: the worker goes to the next tier; a scout or verifier is a tooling failure.
- Replan: the same BLOCK finding or the same `not met` criterion in two reviews in a row means the plan is wrong, not the code. Run `planner` again (`--fresh`, role `planner-r2`) with the plan path, both review out files and `checks.txt`: "Revise the plan for what the reviews block on; keep what is already met. Write the full revised plan with Acceptance Criteria and Checks." Preflight its Checks, record `plan=<new path> replan=1`, send it to the current worker tier, then checks and review again. One replan per run.
- The same blocker after the replan, or the same exit 4 question or failing check twice: stop and ask me one concrete question (the blocker, what each attempt tried, your recommended answer); `status=blocked`. No further attempt.

## Lanes (Claude Code)

The main Claude Code session (Opus) orchestrates and stays in charge of every run: it reads every report, runs the checks and decides. A lane sets only where the work goes first. Pick one per task, once the plan (or the planner's ranked causes, or the gap list) shows which files change, and print one line before the first worker call: `Lane: <lane> - <reason>`. Record it with `agent-state set <dir> lane=<lane> tier=<start tier>`. First match wins:

1. `claude`: the change is high risk by the Reviewer risk list above (auth or security, payments or money, migrations or schema, contract or API changes, concurrency, cross-service or cross-repo, data loss), or the plan changes more than 400 lines. Start at tier 3 (`worker-sonnet`).
2. `agy`: most changed files are UI (`*.tsx`, `*.jsx`, `*.vue`, `*.css`, `*.scss`, `*.html`, templates, `webapps/`). Start at tier 2 (`worker-gemini`, Gemini 4 Neon via agy).
3. `pi`: everything else. Start at tier 1 (`worker`, DeepSeek via Pi).

The `inline` lane is the Default flow's `Route: inline` (AGENTS.md): no workflow, the main session edits. GPT-6.3 Astra is never a worker lane: it plans and reviews, so the reviewer stays a different model from the worker. A lane changes no other role: scout, planner, reviewer, verifier and councils keep their rows above. `lane=<lane>` in my arguments overrides the pick (say so in the Lane line). Escalation starts from the lane's tier and only goes up; on `resume`, keep the recorded lane and `tier`.

## Escalation ladder (worker)

Trigger: the worker's result is `blocked` or `error` (not a capacity error: Failure handling), the checks fail twice, or the review still BLOCKs on a new finding after the fix round in the same role (the same finding again: Replan). Then the next tier above the current one (the run starts at its lane's tier, Lanes above) gets the task automatically, `--fresh`, in the same run dir: the plan path, `<dir>/checks.txt`, the last worker report and review out files, and "The previous worker's changes are in the working tree; fix what failed or the review found, keep what is right." plus the checks and Role result rules. Then rerun the checks and the review.

| Tier | Claude Code | Pi and Antigravity |
|---|---|---|
| 1 | `worker` (DeepSeek V4.1 Flash Nitro) | `worker` |
| 2 | `worker-gemini` (Gemini 4 Neon via agy) | `worker-gemini` (Gemini 4 Neon via agy) |
| 3 | `worker-sonnet` (Sonnet) | `worker-pro` (DeepSeek V4 Pro) |
| 4 | `worker-opus` (Opus) | none |

One attempt per tier; record it with `agent-state set <dir> tier=<n>` before calling it. The top tier failing too: stop and report (Closing report, `status=blocked`); never a second attempt on a tier.

## Ship (default; `noship` skips it)

Every `/implement`, `/debug` and `/test-gap` run ships at the end unless the arguments include `noship` (then nothing is committed). `ship` in the arguments is accepted and changes nothing. Ship only after the final verdict is OK and the checks pass (otherwise stop and report). AGENTS.md Git rules apply:

1. Branch: on the default branch (`git symbolic-ref --short refs/remotes/origin/HEAD`), create `<type>/<slug>` first. Never commit to the default branch.
2. Stage only the paths this run changed (`git diff --name-only` plus new files), leaving out paths already dirty in `<dir>/start-status.txt`. Never `.env`, secrets or credentials.
3. One conventional commit, in English.
4. Run `agent-state ship <dir> push <branch> "$(git rev-parse HEAD)"` from the feature checkout. Never push the default branch or force a push.
5. Write `<dir>/pr-body.md` with Summary / Why / Test plan / Risks from the Closing report. Run `agent-state ship <dir> pr <branch> <base> "<title>" <dir>/pr-body.md` with a conventional title under 70 chars. This opens a ready PR, records `pr=` and returns JSON with `url`. Put the URL in the report. On resume use the same commands and run directory. On exit 4 stop as blocked and report the error. Never bypass the receipt with a direct push or PR creation.
6. Never merge or approve the PR, and never comment on it from the main session.
7. Unless the arguments include `nosteward`, start the PR steward from the run's checkout: `pr-steward start <dir>` (it reads `pr=` from `state.md`). In Herdr it is a `pr-steward` helper of the run's main session, like every role (no pane); elsewhere it runs in the background. Every 5 minutes it asks `gh` for the PR's checks and unresolved review threads and spends no tokens until a finished head commit has failed checks or a thread has a new comment that is not mine. Then it hands the failed logs and threads to the steward worker (DeepSeek V4.1 Flash via Pi, a `steward` helper of the same session), which fixes, runs narrow checks and commits; a round that fixed review threads gets a GPT-6.3 Astra review (`--level medium`) before the script pushes, replies and resolves. At most 3 rounds; a thread that needs a design change or my decision stops it with `steward=blocked` (the board lists it under Needs you): run `/fix-pr-reviews`. It stops by itself when the PR is merged or closed, never merges, approves or force-pushes, and waits while the checkout is dirty or on another branch. `pr-steward stop <dir>` ends it. Report `Steward: watching <pr>` in the Closing report.

## Council (parallel roles)

A council runs 3 members of one role (`planner` or `reviewer`) on different models, in parallel, each blind to the others. Role names: `<role>-<member>`, e.g. `reviewer-opus`.

| Member | Claude Code | Pi |
|---|---|---|
| 1 | `opus`: planner `claude --model fable --permission-mode auto --tools Read,Grep,Glob,Write --append-system-prompt-file ~/.agents/roles/planner.md`; reviewer `claude --model opus --effort high --permission-mode auto --tools Read,Grep,Glob,Bash,Write --append-system-prompt-file ~/.agents/roles/reviewer.md` | reviewer: `glm`: `pi --provider openrouter --model z-ai/glm-5.4 --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt ~/.agents/roles/<role>.md`. planner: `astra`: `env ROLE_AGENT_BACKEND="codex pi" ROLE_AGENT_OR_MODEL=deepseek/deepseek-v4-pro-0813 role-agent planner` |
| 2 | `astra`: `env ROLE_AGENT_BACKEND="codex pi" ROLE_AGENT_OR_MODEL=deepseek/deepseek-v4-pro-0813 role-agent <role>` | reviewer: `astra`: same. planner: `neon`: `env ROLE_AGENT_BACKEND="agy cursor pi" ROLE_AGENT_OR_MODEL=z-ai/glm-5.4 role-agent planner` |
| 3 | `kimi`: `pi --provider openrouter --model moonshotai/kimi-k3.1-pro --thinking high --tools read,grep,find,ls,bash,write --append-system-prompt ~/.agents/roles/<role>.md` | same |

Pi planner council: Astra, Neon, Kimi, three model families. When Codex or both Gemini CLIs are out of quota, that seat falls back to a model no other seat has (DeepSeek V4 Pro, GLM 5.4), so the council stays three different models. Reviewer councils (both columns) seat Astra the same way: Codex first, DeepSeek V4 Pro when Codex is out of quota, so Pi's is GLM, Astra, Kimi and Claude Code's is Opus, Astra, Kimi. `role-agent` runs Astra in `codex exec` (read-only, final message saved as the report), so that role shows a log, not the Codex TUI.

Role prompt: `~/.claude/agents/reviewer.md` for reviewers, `~/.claude/agents/planner.md` for planners, on both platforms. Pi has no Claude member, on purpose; Astra is the one GPT model in Pi flows: the planner and a council seat.

Run all 3 from ONE bash call, `--fresh` each, so they work at the same time: `hc-agent --fresh <role>-<m1> <prompt> <out1> -- <cmd1> >/dev/null & p1=$!; ` (same for 2 and 3), then `for p in $p1 $p2 $p3; do wait $p; echo "exit $?"; done`. Every member gets the same prompt file. In Claude Code use `run_in_background` and wait for it; then read the 3 out files. A member that fails or times out is reported and the council goes on with the others; fewer than 2 reports is a failure.

Merge (you, the main session): dedupe, mark each point with how many members raised it (`3/3`, `2/3`, `1/3`), keep 1/3 points only when you can confirm them in the code, and say which member caught what. Without panes: run the 3 member commands with `-p "<task>"` appended, in parallel from one bash call (`&` and `wait`, stdout to the out files); in Claude Code the opus member runs through the Agent tool instead.

## Fallback (no panes)

In a workflow run, guard every launch with `agent-state budget <dir> <kind> && <command>`. Use `review` for reviewers, `worker` for workers including fix and escalation rounds, and `check` otherwise. A budget refusal (exit 4) stops the workflow as blocked.

Roles run one at a time in the foreground, each a fresh process with a fresh context:

- Claude Code: planner as `role-agent planner -p "<task>"`; reviewer as `role-agent reviewer ... -p "<task>"` with the backend env of its command above; scout, worker and verifier as their command above with `-p "<task>"` appended; cr through the Skill tool, as `/cr` describes.
- Pi and Antigravity: every role as its Pi command above with `-p "<task>"` appended. There is no subagent extension; this is the only fallback.
