# agent-config

Portable brain for Claude, Codex, Cursor, OpenCode, and Pi.

This is the stuff I install on a new machine so the agent stops:

- writing like a LinkedIn ghost
- inventing a helper "for later"
- saying "Hope this helps"
- using an em dash like it pays rent

It is allowed to write less code than it wanted to. That is the whole product.

## New machine

```bash
git clone https://github.com/abyigiter/agent-config.git ~/agent-config
~/agent-config/setup.sh
```

`setup.sh` installs what's missing and skips what's there, so re-running is safe:

1. Xcode command line tools, Homebrew, `gh`, `node`, `jq`.
2. Claude Code, Pi, and the Herdr app (which brings `hc`), each with its official installer.
3. `~/.local/bin` on your PATH, then `install.sh` to link this repo's config.
4. Asks for your OpenRouter key (hidden input, or `OPENROUTER_API_KEY=... ./setup.sh`) and saves it to `~/.pi/agent/auth.json`, mode 600. Pi and every agent pane use it.
5. Runs `claude auth login` and `gh auth login` if you're not logged in, then checks that Pi answers through OpenRouter.
6. Checks the Codex CLI (`codex`), the Antigravity CLI (`agy`) and the Cursor CLI (`cursor-agent`). It installs none of them: install them and log in yourself. Pi's planner runs GPT-6.3 Astra on Codex first; then planner and reviewer run Gemini 4 Neon on agy, then on Cursor when agy is out of quota, then on OpenRouter. All three are outside OpenRouter's ZDR policy.

Left by hand: [ego lite](https://lite.ego.app/) for `/verify` and every other browser check (its onboarding adds `ego-browser`), and machine-local MCP config. `./setup.sh --check` prints what's installed and logged in, changing nothing.

Already set up? `./install.sh` alone re-links the config. Symlinks. Not a framework. If you want a platform, you are already lost.

## What lives here

| Path | Job |
|---|---|
| `AGENTS.md` | House rules. One file. No vibes doc. |
| `SOUL.md` | Always-on voice (ADHD). Linked into Claude and Codex. |
| `grok-bot/` | Generic Grok Bot instructions, one per bot. Real ones in `local/grok-bot/`. Not installed, just kept. |
| `skills/` | How to code, review, debug, and draft Slack |
| `cursor/rules/` | Cursor rules. ADHD is always on. Wiki schema is globbed to `wiki/**` and `raw/**`. |
| `opencode/opencode.json` | OpenCode via OpenRouter. GLM 5.3 default, Fable planner, DeepSeek implementer. All OpenRouter models in the picker. ClickHouse, Bruin, Lightdash, Allium, Figma (desktop), Google Drive MCPs. Slack off. |
| `pi/settings.json` | Pi via OpenRouter. GLM 5.4 at high thinking by default. The model cycle also has GLM 5.3 / 5.3 Flash / 5.3 Flash Nitro, DeepSeek V4 Pro / V4.1 Flash, Kimi K3.1 Pro, Grok 4.7, GPT-6.1 Sol / 6 Luna / 6 Astra, and Claude Fable / Sonnet / Opus / Haiku. Gemini, Muse Spark, and Qwen are out of the OpenRouter list: our ZDR policy rejects them (Qwen has no ZDR endpoint). MCPs stay in a machine-local `~/.pi/agent/mcp.json`, not in the repo. |
| `pi/models.json` | Custom OpenRouter model defs Pi doesn't ship yet (Claude Haiku 5.5, GLM 5.4, GLM 5.3 Flash Nitro, DeepSeek V4.1 Flash Nitro). |
| `bin/agent-state` | Per-repo workflow state and memory outside the repo, in `~/.agents/repos/<key>/`. See [Run state](#run-state-and-repo-memory). |
| `bin/hc-agent` | Runs an agent role as a live Herdr helper of the current [Herdr](https://herdr.dev) session (no pane; open it from the agents list) and returns its report. Every workflow uses it. See [Herdr panes](#herdr-panes). |
| `bin/pr-steward` | After Ship, watches the run's PR with `gh` every 5 minutes and wakes a DeepSeek role only on a failed check or a new review comment; fixes, pushes, replies and resolves, max 3 rounds. Rules: Ship in [`.claude/workflow-panes.md`](.claude/workflow-panes.md). |
| `herdr/mods/` | Herdr panels, copied into `~/.config/herdr-app/mods/` by the installer. Open them from the command palette (cmd-shift-p), or put them in a copy of the layout (`herdr-app do layout.clone '{"name":"main","as":"mine"}'`, then add a block with `{"mod":"review-queue"}` or `{"mod":"ai-spend"}`). **Review requests**: Team (PRs that ask you for a review) and Me, with author, checks and resolved/total review threads, refreshed every 5 minutes; bot authors are hidden unless you toggle them. A row opens the PR dialog with its **Jobs** (every review or fix you started, with live status and a button to jump to its tab). **Review** asks for optional focus, then a harness and model: Claude Code (council, Opus, Sonnet), Pi council, Antigravity council, Codex (GPT-6.3 Astra, read-only) or Grok (plan mode), plus effort. It checks the PR head out in `<clone>/.worktree/pr-<n>` (`bin/pr-worktree`) and opens a tab there. Nothing is posted to the PR. **Fix** (own open PRs with unresolved threads) checks the PR branch out in `<clone>/.worktree/fix-<n>` and runs `/fix-pr-reviews` in a new tab; it pushes, replies and resolves unless "Push when done" is turned off. Local settings in `~/.agents/review-queue.json`: `excludeOwners`, `excludeAuthors` (hide orgs or authors), `teamRepos`. **AI spend**: today's total; click for spend per model and the month so far, from [codeburn](https://github.com/getagentseal/codeburn) (`npm i -g codeburn`); a ↺ Sessions button next to the total opens Sessions. **Sessions**: every old session from Claude Code, Codex, Grok and Antigravity in one list (`bin/sessions-index`), newest first, with search and a harness filter. Click one to resume it in a new tab in its folder. Workflow and test sessions are hidden until you press Auto. A Live tab lists running agents by status (needs you, working, finished, idle); click one to jump to its tab. **Agent usage** (cmd-shift-u, vendored from [herdr-powertools](https://github.com/stefanoginella/herdr-powertools), pinned in its `SOURCE.md`): subscription limits, pace and forecast, and cost per project, model and session for Claude Code, Codex, Antigravity and Pi, from local session files; set DeepSeek and Kimi prices under Settings, Other models; online quota checks stay off. **Pane menu** (same source): the right-click menu of the main layout, with rename, split, zoom, equalize panes and close. |
| `herdr/auto-title/` | `config.env` for [Auto Title](https://github.com/kryptamine/herdr-auto-title), which names unnamed tabs and panes from the branch, process or agent session topic (queue tabs included). The installer builds it from a pinned commit with Go and runs it as a login service; a tab you rename stays yours. |
| `.claude/agents/`, `.claude/commands/`, `.claude/workflow-panes.md` | Claude Code role prompts (`scout`, `planner`, `reviewer`, `worker`) and the chain commands. Every chain runs scout on DeepSeek V4.1 Flash and worker on DeepSeek V4.1 Flash Nitro via Pi; planner and reviewer are GPT-6.3 Astra via `role-agent`. `workflow-panes.md` holds the shared pane rules and commands. See [Roles and models](#roles-and-models). |
| `pi/prompts/` | Pi slash commands. Each workflow is a thin wrapper that runs the matching `.claude/commands/<name>.md` with the Pi column of `workflow-panes.md` (no Claude; the only GPT is GPT-6.3 Astra on Codex: the planner and a council seat). Only `/cr` is its own file: a Pi `reviewer` (Gemini 4 Neon) reviews the PR, and the Pi session posts one review in the same format as Claude Code's `/cr`. No subagent extension: roles run as Herdr panes, or one at a time as `pi -p` outside Herdr. |
| `pi/themes/` | Soft Catppuccin-Macchiato palette for the Pi TUI (`macchiato`, active by default). |
| `codex/skills/` | Every workflow for Codex, run as `$cr <PR url>`, `$implement <task>` and so on (Codex has no `/cr`: skills use `$name`, or pick one from `/skills`) (`cr`, `implement`, `debug`, `fix-pr-reviews`, `test-gap`, `scout-and-plan`, `do`, `council`, `council-review`, `verify`, `rollout-check`), linked into `~/.codex/skills`. Same workflows as Pi with Codex-column roles: scout and worker DeepSeek via Pi, planner and reviewer GPT-6.3 Astra (`role-agent`, Gemini 4 Neon then DeepSeek V4 Pro as fallback). `cr` reviews with Astra and posts one review. |
| `bin/trim-test-output` | Claude Code PreToolUse hook (added by `install.sh`): a test command run alone (`go test`, `make test*`, `pnpm test`, `vitest`, `pytest`, `cargo test`, ...) runs as `set -o pipefail; <cmd> 2>&1 \| tail -n 80`, so failures still exit non-zero and stay in view but a long passing log never enters the context. `TRIM_TEST_OUTPUT=0` turns it off. |
| `bin/route-hint` | Claude Code UserPromptSubmit hook (added by `install.sh`): in Herdr, a plain-words request for code work (fix, implement, debug, PR comments...) gets one line telling the session to route it like `/do`, so roles run as Herdr helpers by default (AGENTS.md, Default flow). Slash commands, short replies and questions get nothing. `ROUTE_HINT=0` turns it off. |
| Codex full access | `install.sh` sets `approval_policy = "never"` and `sandbox_mode = "danger-full-access"` in `~/.codex/config.toml` once, so Codex never asks to approve a command. cc-safety-net still blocks destructive ones. An existing value is kept. |
| Auto-compact | `install.sh` sets `"autoCompactWindow": 200000` in `~/.claude/settings.json` once, so every model compacts at 200K instead of `auto` (~400K on 1M models). Smaller context per turn, lower bill. An existing value is kept; `/autocompact <size>` per model still overrides. |

`CLAUDE.md` says `@SOUL.md`. Project `AGENTS.md` still wins in a repo.

## Personality, in skills

**Always on**

| Skill | Use |
|---|---|
| `adhd-output` | First line is the next action. Lists cap at 5. No closer. |

**Write code**

| Skill | Use |
|---|---|
| `less-code` | Climb the ladder. YAGNI. Reuse. Then the smallest diff. |
| `lean-tests` | Fewest tests that catch a break. Only behavior the code clearly defines, one case per branch, nothing for getters or framework code. |
| `development` | One story, one PR. No "follow-up". Make, not vibes. |
| `go` | `err`, `new(value)`, one `TestX`. Project skills still win. |
| `react` | No `any`. Existing UI. Typecheck is not the screen working. |

**Think first**

| Skill | Use |
|---|---|
| `implement-feature` | Plan mode (scout subagents gather context first), then the full slice. |
| `writing-design-proposals` | An RFC a human can actually follow. |
| `grilling` | Interview loop that stress-tests a plan. `/implement` classifies the task first and runs it only when the task is thin. From mattpocock/skills. |
| `compact-chat` | Compact this chat for the next agent. You have to ask. |

**Talk to humans**

| Skill | Use |
|---|---|
| `message` | Slack is chat. `yeah` not `Yes`. One markdown fence. |
| `fix-pr-comments` | Author mode. Every bot nit. No "later". |

**Stolen, on purpose**

| Skill | Use |
|---|---|
| `vercel-react-best-practices` | Vercel React/Next performance |
| `web-design-guidelines` | UI/a11y review |
| `performance` | Core Web Vitals |

## Local overlay

Work stuff that must not hit GitHub lives in `local/` (gitignored).

```text
local/AGENTS.append.md      glued onto ~/AGENTS.md
local/skills/<name>/        extra skills, same symlink treatment
local/grok-bot/<bot>.md     real Grok Bot instructions (generic ones in grok-bot/)
```

No `local/` folder? Clone stays generic. That is the point.

## What the installer links

```text
~/AGENTS.md
~/CLAUDE.md
~/.claude/CLAUDE.md
~/.claude/AGENTS.md
~/.claude/SOUL.md
~/.codex/AGENTS.md
~/.codex/SOUL.md
~/.agents/skills/<skill>
~/.claude/skills/<skill>
~/.local/bin/hc-agent
~/.local/bin/agent-state
~/.local/bin/agent-run
~/.local/bin/agent-queue
~/.local/bin/pr-steward
~/.local/bin/agent-stats
~/.local/bin/factory-board
~/.local/bin/role-result
~/.local/bin/agy-title
~/.local/bin/agent-trust
~/.pi/agent/extensions/*.ts
~/.agents/repos/               (created empty; per-repo state and memory)
~/.agents/roles/*.md           (generated: role prompts without frontmatter)
~/.claude/agents/*.md
~/.claude/commands/*.md
~/.claude/workflow-panes.md
~/.codex/skills/<skill>
~/.cursor/rules/*.mdc
~/wiki/AGENTS.md              (if ~/wiki exists; wiki schema, not always-on)
~/.config/opencode/opencode.json
~/.config/opencode/AGENTS.md
~/.pi/agent/settings.json
~/.pi/agent/models.json
~/.pi/agent/prompts/*.md
~/.gemini/config/rules/agent-config.md        (if ~/.gemini exists; Antigravity)
~/.gemini/config/skills/<workflow>            (if ~/.gemini exists; Antigravity)
```

The installer also removes links into this repo whose file was deleted (a dropped workflow, agent or skill).

OpenCode picks up skills from `~/.agents/skills` natively, so no extra links. Bruin, Lightdash, and Allium MCPs read tokens from `~/.config/opencode/{bruin,lightdash,allium}.token` (not in the repo). The Lightdash server URL is tenant-specific, so it is read from `~/.config/opencode/lightdash.url` (not in the repo). ClickHouse and Google Drive use OAuth: `opencode mcp auth <name>`. Figma uses the Figma desktop app's local MCP server (remote Figma MCP only allowlists other clients). Slack is disabled: its MCP needs a pre-registered Slack app.

Pi reads skills from `~/.agents/skills` natively too. Its MCPs mirror the OpenCode set from the machine-local `~/.pi/agent/mcp.json` (not in the repo) and read the same token files. OAuth servers sign in with `pi mcp login <name>`.

## Workflows

One definition per workflow, in `.claude/commands/`; Pi runs the same file with its own models. The main session drives every chain: it runs one role per stage (a Herdr pane, or a fresh process outside Herdr), waits for its report, and passes it into the next stage's task. `scout`, `planner`, and `reviewer` are read-only recon and review; `worker` is the only role that edits files and run the checks.

### `/do`

`/do <task>` picks the workflow for you: a symptom goes to `/debug`, tests for existing code to `/test-gap`, a manifest or rollout check to `/rollout-check`, a plan with no change to `/scout-and-plan`, any other change (or `plan=`) to `/implement`. It prints `Route: <workflow> - <reason>`, then runs it with the same arguments, so `ship`, `plan=` and `resume` pass through; models come from that workflow's own picks. Sources: [Claude Code](.claude/commands/do.md) · [Pi](pi/prompts/do.md)

### `/implement`

```mermaid
flowchart LR
    R([request]) --> S["scout"]
    S -- "context + original task" --> P["planner"]
    P -- "plan + original task" --> W["worker"]
    W --> C["main session<br/>runs the plan's checks"]
    C --> V["reviewer<br/>blind"]
    V -- "BLOCK (max 2x)" --> W
    V -- OK --> O(["worker report + verdict"])
```

Before the planner, the session classifies the task. Clear goal, scope, and done-criteria: it prints `Classifier: ready` and moves on. Thin: it runs the `grilling` skill on the open decisions only. The planner always writes acceptance criteria, and the reviewer sees only the task and those criteria, never the worker's output.

On BLOCK (bugs, design issues, or an unmet criterion) the worker fixes in the same session and a fresh reviewer looks again; if it still blocks, the escalation ladder takes over: one fresh attempt per stronger tier (Claude Code: Sonnet, then Opus; Pi and Antigravity: GLM 5.4, then DeepSeek V4 Pro), recorded as `tier` in `state.md`. A blocked or errored worker and checks that fail twice climb the same ladder. After the top tier it stops and asks you. This replaced `/implement-and-review`.

After the worker, the reviewer starts and the main session runs the plan's checks at the same time (`agent-state check` writes the commands and exit codes to `checks.txt` in the run dir); the reviewer reads that file before its verdict. Code-changing runs get their own worktree from `agent-state worktree <dir> <branch>`. `hc-agent` records each role's time in `state.md` (`<role>_secs`, shown under Timings in the closing report) and asks a role once to add a missing result block. Runs untouched for 24h are marked abandoned. `agent-state prune` lists `.worktree/*` checkouts that are clean, unused and whose exact head is merged (also squash-merged PRs via `gh`); `--remove` removes them with `git worktree remove`, never `--force`, and keeps the branches. Worktree prune, standing orders, the decisions log and the `/verify` QA checks are adapted from [pkieltyka/factory](https://github.com/pkieltyka/factory) (MIT). A standing order ("don't ask me") is saved as `standing_order` in `state.md`, so it survives compaction and resume; it never widens what the run may push, merge or delete. Every edit workflow ends with the same closing report: diff stat, acceptance criteria, checks with exit codes, unverified, next action.

Flags:
- `plan=<path>`: use that plan (a bot handoff, or the output of `/scout-and-plan`) and skip scout and planner; the classifier runs on the plan alone.
- `resume`: continue the newest unfinished run of the same task from its last finished step. Without it, an unfinished run is only mentioned.
- Ship is the default: after an OK verdict and passing checks, branch if on the default branch, commit, push the feature branch and open a PR from the closing report, then start `pr-steward` on it. Never the default branch, never merges. `noship` commits nothing; `nosteward` ships without the watcher.
- `pr-steward`: a script polls the PR with `gh` every 5 minutes (every minute while checks run, with one log line per change) and spends no tokens until a check fails or a review thread gets a new comment. Then a DeepSeek V4.1 Flash role (a `steward` helper of the run's main session in Herdr, like the `pr-steward` watcher) fixes and commits; the script pushes, replies and resolves. Review-thread fixes get a GPT-6.3 Astra review first; a BLOCK goes back to the DeepSeek role with the review and is reviewed again, up to 2 times, then it pushes on OK. Max 3 rounds; a thread that needs a design change stops it as blocked on the Factory board (run `/fix-pr-reviews`). Stops when the PR is merged or closed. `pr-steward stop <run-dir>` ends it.
- Factory checks the watcher's local lock and last successful poll. Offline, unverified (older watchers) and overdue runs appear under Attention. An active fix can take longer than a poll interval. For an offline or unverified watcher, **Check PR** (`pr-steward reconcile <run-dir>`) refreshes the last observed head and records a confirmed merge or closure. It leaves monitoring off and launches no worker. To resume monitoring after confirming the watcher is gone, run `pr-steward start <run-dir>` from its checkout.
- In Herdr, open **Factory → Run details** for the last PR head, checks, review and unresolved thread count. Pending checks can finish on their own. For failures, inspect the failed jobs. Resolve conflicts on the branch and address requested changes before merging. **Ready** means the last check found a clean, approved, non-draft PR with passing checks and no unresolved threads. Missing evidence can show as **unknown**. Verify the current head on GitHub before merging manually. A newer push invalidates the old round’s reruns and replies. The watcher checks the new head with the remaining budget.
- `council`: the plan step runs [`/council`](#council) (three planners in parallel, merged by the main session). Without the flag, the session asks one yes/no question when it rates the task large, ambiguous or architectural. Small tasks keep one planner.
- UI diffs (`*.tsx`, `*.css`, `webapps/` ...): after review, `/verify` runs with the plan's acceptance criteria; failures go back to the worker once. `noverify` skips it and ends with a `/verify` hint.
- Self-healing: the plan's Checks are prechecked (`agent-state precheck`: program on PATH, `make -n` accepts the dir and target) before the worker starts; a Nitro 429 retries once on plain DeepSeek Flash; the same BLOCK twice re-plans once (Astra) instead of another fix round; BLOCK reviews' `learned` lines go to `memory.md`.

Models: scout DeepSeek V4.1 Flash, worker DeepSeek V4.1 Flash Nitro (high thinking) on both platforms; escalation tiers are in the ladder above. In Claude Code the main session (Opus) picks a lane per task before the first worker call (`Lane: <lane> - <reason>`): `pi` starts at the DeepSeek worker, `agy` (mostly UI files) at Gemini 4 Neon, `claude` (high-risk or over 400 lines) at Sonnet; escalation goes up from there, and `lane=` overrides. Astra never works, it plans and reviews. Planner in Pi: GPT-6.3 Astra on Codex through `bin/role-agent`, then Gemini 4 Neon (agy, then Cursor), then Kimi K3.1 Pro on OpenRouter; in Claude Code the session picks Fable for high-level architecture work and Opus for everything else. Reviewer in Pi: the Gemini 4 Neon chain without Astra, ending at DeepSeek V4 Pro; in Claude Code Sonnet 5.6 medium, or Opus 5.6 medium when the diff is high risk (auth or security, money, migrations or schema, contract or API changes, concurrency, cross-service, data loss, over 400 changed lines).

Sources: [Claude Code](.claude/commands/implement.md) · [Pi](pi/prompts/implement.md)

### `/scout-and-plan`

```mermaid
flowchart LR
    R([request]) --> S["scout"]
    S -- "context + original task" --> P["planner"]
    P --> O(["returned plan"])
```

No edits: both stages are read-only, and no worker runs. The plan is written to the run dir and its path printed, so `/implement plan=<path>` can take it.

Sources: [Claude Code](.claude/commands/scout-and-plan.md) · [Pi](pi/prompts/scout-and-plan.md)

### `/council`

Three blind planners on different models answer the same plan or decision question at the same time, each its own Herdr helper: Fable, GPT-6.3 Astra and Kimi K3.1 Pro in Claude Code; GPT-6.3 Astra, Gemini 4 Neon and Kimi K3.1 Pro in Pi (a seat out of quota falls back to DeepSeek V4 Pro or GLM 5.4, so the three models stay different). They all start from one shared scout context. The main session acts as supervisor, not a vote counter: it states what all three agree on, names each disagreement and picks a side with the reason, and keeps a point only one member raised only after confirming it. Standalone, it returns a decision memo (recommendation, why, plan, risks, rejected options, who said what). Called from `/implement ... council`, it returns one implementation plan with acceptance criteria. Trivial or settled questions get answered directly, without a council.

Sources: [Claude Code](.claude/commands/council.md) · [Pi](pi/prompts/council.md)

### `/council-review`

Three blind reviewers on different models review a PR or the current diff at the same time, each its own Herdr helper: Opus, GPT-6.3 Astra and Kimi K3.1 Pro in Claude Code; GLM 5.4, GPT-6.3 Astra and Kimi K3.1 Pro in Pi (no Claude). The Astra seat runs on Codex and falls back to DeepSeek V4 Pro when Codex is out of quota. The main session merges their findings, dedupes them, ranks them by severity and agreement (`3/3`, `2/3`, `1/3`), and keeps a `1/3` finding only after confirming it in the code. With `comment`, it posts one review to the PR in the `/cr` format. Use it on risky PRs; `/cr` stays the default.

```mermaid
flowchart LR
    T(["PR or diff"]) --> A["reviewer-opus / glm"]
    T --> B["reviewer-astra"]
    T --> C["reviewer-kimi"]
    A & B & C --> M{"main session<br/>merge, dedupe, rank"}
    M --> O(["findings + verdict<br/>(comment: one PR review)"])
```

Sources: [Claude Code](.claude/commands/council-review.md) · [Pi](pi/prompts/council-review.md)

### `/verify`

A `verifier` role (DeepSeek V4.1 Flash Nitro) checks the change in the real browser with `ego-browser` (ego lite), not agent-browser. The main session builds up to 8 checks from your request, the plan's acceptance criteria and the UI files in the diff. The verifier reuses a running dev server or starts one in the `app-<repo>` terminal, a helper of the main session (`hc-agent term`; open it from the agents list, stop it with `hc kill app-<repo>`). It takes a screenshot per check and reads console errors, then reports each check as PASS / FAIL / BLOCKED. It never edits code. `/implement ... verify` runs it automatically.

Sources: [Claude Code](.claude/commands/verify.md) · [Pi](pi/prompts/verify.md)

### `/fix-pr-reviews`

Both platforms. Scout collects every review comment and thread, planner triages each into fix / add-test / stale / answer / disagree / ask with a draft reply, worker (DeepSeek Flash Nitro) makes the fixes. In Herdr all three run as Herdr helpers. The main session then reads the full diff and approves each item, sending the worker back (same role) at most twice. Only approved changes are committed. It pushes by default; add `nopush` to stop after the commit. After the push: fixed and stale threads get a `Fixed in <sha>` reply and are resolved; answer and disagree threads get a reply and stay open for the reviewer.

```mermaid
flowchart LR
    S["scout<br/>comments + thread ids"] --> P["planner<br/>checklist + draft replies"]
    P --> A{"ask items?"}
    A -- "you decide" --> W
    A -- none --> W["worker<br/>fixes, targeted tests"]
    W --> G{"main session<br/>approves diff"}
    G -- "item wrong (max 2x)" --> W
    G -- approved --> C["follow-up commit"]
    C --> U(["push, reply, resolve"])
```

Sources: [Claude Code](.claude/commands/fix-pr-reviews.md) · [Pi](pi/prompts/fix-pr-reviews.md)

### `/debug`, `/test-gap`, `/rollout-check`

Both platforms, same roles and models as `/implement`.

```mermaid
flowchart LR
    subgraph D["/debug"]
        direction LR
        D1(["symptom"]) --> D2["scout<br/>trace code path"]
        D2 --> D3["planner<br/>ranked hypotheses + checks"]
        D3 --> D4["worker<br/>run checks, fix confirmed cause"]
    end
    subgraph T["/test-gap"]
        direction LR
        T1(["current diff"]) --> T2["reviewer<br/>untested behavior"]
        T2 --> T3["worker<br/>tests only"]
    end
    subgraph R["/rollout-check"]
        direction LR
        R1(["manifest diff"]) --> R2["scout<br/>manifests per env"]
        R2 --> R3["reviewer<br/>drift + rollout risk"]
    end
```

`/debug` edits nothing if no hypothesis is confirmed; otherwise the worker writes a failing regression test first, then the fix, and the main session reruns the test (it ships by default too). `/test-gap` never edits production code. `/rollout-check` is read-only end to end.

Sources: debug ([Claude Code](.claude/commands/debug.md) · [Pi](pi/prompts/debug.md)) · test-gap ([Claude Code](.claude/commands/test-gap.md) · [Pi](pi/prompts/test-gap.md)) · rollout-check ([Claude Code](.claude/commands/rollout-check.md) · [Pi](pi/prompts/rollout-check.md))

## Run state and repo memory

Nothing a workflow writes goes into the repo (company repos often cannot hold your files). `agent-state` keeps it in `~/.agents/repos/<key>/`, where `<key>` is `owner-repo` from `git remote get-url origin` (any clone or worktree of a repo shares it), else the main worktree's directory name:

```text
~/.agents/repos/<key>/
  memory.md                                   durable repo lessons, one dated line each, read before scout and planner
  runs/<workflow>-<task-slug>-<timestamp>/    role prompt and out files, state.md (step reached, plan, reviewer pick, branch), checks.txt
```

Every role ends its report with a fenced json result (`status` ok, blocked or error, `files`, `ac`, `blocker`, `learned`, and `verdict` for reviewers). `bin/role-result <out-file> [field]` validates it and prints a field; the main session branches on those fields instead of parsing prose.

Claude Code and Pi use the same paths and file names. `agent-state` refuses to write inside a git work tree, so state never lands in a repo. `/tmp` or scratchpad files from earlier runs are not picked up.

## Herdr panes

Inside the [Herdr](https://herdr.dev) desktop app (`HC_TERMINAL_ID` is set), every workflow (including `/cr`) runs each role as a live Herdr helper of the current session through `bin/hc-agent`, instead of as a hidden subagent. Roles get no pane: they sit under your session in Herdr's agents list. Open one from there (Herdr shows it in its floating window) to watch it or type into it; `keep` in that window gives it a pane if you want one. Outside Herdr, it falls back to subagents (Claude Code) or plain `pi -p` runs (Pi), one role at a time. The rules and per-platform commands live in one file, [`.claude/workflow-panes.md`](.claude/workflow-panes.md), which every workflow reads. Outside a workflow, asking for panes ("fix these 10 bugs in panes") loads the [`panes`](skills/panes/SKILL.md) skill: it groups the tasks by the files they touch, runs up to 4 workers at once, then one reviewer on the whole diff.

```bash
hc-agent [--fresh] [--keep] <role> <prompt-file> <out-file> -- <agent cmd...>
hc-agent close <role>... | --all
hc-agent term <name> -- <cmd...>    # dev server, watcher or log tail as a helper of the main session, reused by name
hc-agent --no-wait ... ; hc-agent wait <handle>...   # parallel roles, e.g. one scout per repo
```

- The agent writes its report to `<out-file>`; `hc-agent` prints it and returns.
- `hc-agent` adds `--name <role>` to the agent command (pi and claude both take it), so the Herdr agents list shows the role as `π - worker - <dir>` or `✳ reviewer` instead of the session title.
- Roles close after a completed report. For a planned follow-up the main agent can pass `--keep`, then call the same role again to reuse its context. Omit `--keep` on the last call. One-shot agents exit on their own. Workflows pass `--fresh` on the first call per role and every reviewer call to start with a clean context.
- Blocked, incomplete and still-working helpers stay available. Set `HC_AGENT_CLOSE_DONE` to a space-separated list to restrict automatic cleanup to those roles and their `<role>-*` variants. Long-running `hc-agent term` helpers have a separate lifecycle.
- If an agent goes idle without writing its report, it gets one reminder, then `hc-agent` exits 1 with the agent's last screen. If it is blocked on a question or permission prompt (or errored), `hc-agent` prints the screen and exits 4 without sending anything: open the role from the agents list, answer it, then call again. Exit 3 means "not in Herdr" or "called from inside a role" (`HC_AGENT_ROLE` is set in every role, so a role's own workflows don't start nested roles); callers fall back. `HC_AGENT_TIMEOUT` (default 3600s) caps the wait.
- `--no-wait` starts a role in the background and prints a handle; `hc-agent wait <h>...` prints every report and exits 4 if any role is blocked, else with the first failure. Workflows use it for parallel scouts (one per area, only when a task spans repos; one scout stays the default).
- Parallel calls (a council) are fine and add no panes: each role is its own helper, found again by its `hc-agent.role` label and parent session.
- Main sessions get a task name in the sidebar too, as Claude Code's do. Pi: `pi/extensions/session-title.ts` names an unnamed interactive session after its first prompt, so `π - go-libs` becomes `π - <task> - go-libs`. Antigravity sets no terminal title, so the row says `Antigravity`: `shell/agents.zsh` (sourced from `~/.zshrc` by `install.sh`) runs agy through `agy-title`, and `bin/agy-title` writes agy's own conversation title (from `conversation_summaries.db`, for the conversation agy has open) to the terminal every 10s. `agy -p` runs skip it.
- No "do you trust this folder?" prompts. Claude and Pi trust once for all of `$HOME` (`install.sh` sets `~/.claude.json` and `defaultProjectTrust: always`). Antigravity and the Cursor CLI trust exact folders only, so `shell/agents.zsh` runs `bin/agent-trust` before `agy`, `cursor-agent` and `agent`, and `role-agent` runs it before agy. Codex does not ask.
- Interactive `agy` runs with `--dangerously-skip-permissions` (`shell/agents.zsh`): its auto-run safety check timed out on long workflow commands and stopped every run for approval. AGENTS.md still makes it ask before prod, destructive or secret actions; roles keep their read-only allow list. `command agy` runs it with prompts.
- Destructive commands are hard-blocked in Pi, Antigravity, Codex and Cursor by [CC Safety Net](https://www.npmjs.com/package/cc-safety-net) (installed with Pi; `install.sh` wires the other agents). Built-in rules cover force-push, reset --hard, rm -rf, secrets; `safety-net/agent-config/rulebook.json` adds push to main/master, `gh pr merge`, and kubectl/helm/terraform/pulumi/gcloud/argocd writes. The agent is told to ask you instead. It blocks even under `--dangerously-skip-permissions`.
- Each role is a helper (sub-agent) of the main session: `hc-agent` starts it with `hc run --bg --parent $HC_TERMINAL_ID --no-notify --outlive-parent --label hc-agent.role=<role>`. Herdr's agents list shows it under the main session, so with **Settings > Look > Helpers > Folded** the sidebar lists only the main session until you expand it. `--no-notify`: `hc-agent` reads the report itself, so Herdr does not type notes into the main session. `--outlive-parent`: if the main session ends mid-run, the roles stay until closed.
- Helpers do not ring: Herdr skips the sound and system notification for a sub-agent's blocked or done state. A blocked role still makes `hc-agent` exit 4, which the main session reports.
- Long agent runs started by hand or by another bot (`pi -p ...`, `claude -p ...`) are worth starting inside a Herdr pane too: Herdr tracks each agent as working, blocked, done, or idle, and the app plays a sound and notifies when one finishes or needs input (Settings > Alerts: in-app toasts or system notifications; `sounds` and `notifications` in `~/.config/herdr-app/settings.json`).

## Roles and models

Commands and rules: [`.claude/workflow-panes.md`](.claude/workflow-panes.md). Role prompts live in `.claude/agents/` and are appended to whichever model runs the role.

| Role | Claude Code | Pi | Edits code |
|---|---|---|---|
| `scout` | DeepSeek V4.1 Flash (via `pi`) | same | no |
| `planner` | GPT-6.3 Astra high via `role-agent` (then Gemini 4 Neon, then Kimi K3.1 Pro); Fable 5.2 only when asked | GPT-6.3 Astra high on Codex, then Gemini 4 Neon (agy, then Cursor), then Kimi K3.1 Pro | no |
| `worker` | DeepSeek V4.1 Flash Nitro, high thinking (via `pi`). Runs only targeted tests for what it changed; CI runs the rest. | same | yes |
| `worker-flash` | DeepSeek V4.1 Flash without `:nitro`: one retry when the Nitro providers return 429 `fleet_capacity_exhausted` | same | yes |
| `worker-gemini` | Escalation tier 2: Gemini 4 Neon via agy (`role-agent worker`, edits; then Cursor, then DeepSeek V4 Pro) | same | yes |
| `worker-sonnet`, `worker-opus` | Escalation tiers 3 and 4: Sonnet, Opus | not used | yes |
| `worker-pro` | not used | Escalation tier 3: DeepSeek V4 Pro (via `pi`) | yes |
| `reviewer` | GPT-6.3 Astra via `role-agent` (Codex, read-only), high level for high-risk diffs (risk list in [`workflow-panes.md`](.claude/workflow-panes.md)), else medium; then Gemini 4 Neon, then DeepSeek V4 Pro | Gemini 4 Neon high: agy, then Cursor, then DeepSeek V4 Pro | no |
| `verifier` | DeepSeek V4.1 Flash Nitro (via `pi`) + ego-browser | same | no |
| council members | Opus/Fable, GPT-6.3 Astra, Kimi K3.1 Pro | planners: GPT-6.3 Astra, Gemini 4 Neon, Kimi K3.1 Pro; reviewers: GLM 5.4, GPT-6.3 Astra, Kimi K3.1 Pro | no |

Outside Herdr, Claude Code runs the planner and reviewer as `role-agent ... -p` and the rest as `pi -p`; Pi runs every role as `pi -p`, one at a time. Called directly as Claude Code subagents (e.g. "use scout to ..."), `scout` is Haiku 5.5, `worker` and `reviewer` are Sonnet 5.6 and `planner` is Opus 5.6.

`role-agent planner --explain -p` previews one-shot routing offline. Omit `-p` for interactive routing. The preview shows local quota skips and marks live checks as pending. Two consecutive capacity or availability failures within five minutes move that backend to the end of the role's default chain for five minutes. It remains a fallback. `ROLE_AGENT_BACKEND` preserves the specified order and a single backend still forces selection.

`~/.agents/repos/.role-agent` (under `AGENT_STATE_DIR` when set) holds the last 64 outcomes at most. Each entry contains a timestamp, role, backend and outcome code. Forced runs, custom models and interactive sessions that replace the launcher leave no history.

After `./install.sh`, run `/reload` in Pi (or start a new session).

## Commands

Same names and arguments on both platforms.

```
/scout-and-plan migrate auth to OAuth                     # scout -> planner, no edits
/implement add input validation to the signup handler    # scout -> planner -> worker -> checks -> reviewer, fix loop (Herdr helpers when inside Herdr)
/implement plan=<path> add input validation [noship] [resume] # existing plan, skip commit+push+PR, continue an unfinished run
/council should webhooks retry in the worker or the queue? # 3 planners in parallel, merged into one decision memo
/council-review 42 comment                               # 3 blind reviewers in parallel, merged into one PR review
/verify signup form shows the new error state           # verifier checks it in ego-browser, screenshots + PASS/FAIL
/cr high 42                                               # Claude Code: built-in /code-review + --comment; Pi: Gemini 4 Neon reviewer. Both post ONE review
/fix-pr-reviews 42                                       # scout -> planner -> worker -> main session approves -> commit, push, reply, resolve
/do the signup form accepts empty emails                 # picks the workflow (here /debug), prints Route: ..., runs it
/debug 502 on POST /transfers after deploy             # scout -> planner (ranked hypotheses) -> worker (check, then fix)
/test-gap                                                # reviewer finds untested changes -> worker writes tests only
/rollout-check apps/api                                  # scout -> reviewer, read-only dev/stg drift and rollout risk
```

- A local plugin's `guard-agent-model-pin` hook (if installed; employer-specific plugins stay in `local/`) blocks Agent calls that don't pass `model`. That parameter only takes aliases and overrides the frontmatter, so the commands pass `opus` / `fable` explicitly. The frontmatter full IDs still apply when you call an agent directly without the hook.
- `haiku` resolves to Haiku 4.5 by default. To get 5.5, set `"env": { "ANTHROPIC_DEFAULT_HAIKU_MODEL": "claude-haiku-5-5" }` in the machine-local `~/.claude/settings.json` (not in the repo).

## Headless runs

`agent-run [--pi] <workflow> "<task>" [args]` runs a whole workflow without a chat: it creates the run dir, prints it, runs the main session as `claude -p` (or `pi -p`), writes `main.log` and `report.md` there, and exits 0 when the run ends done, 4 when it is blocked (the question is in `report.md`; headless runs never wait for an answer), 1 otherwise. Start it from a Herdr terminal and its roles still run as live Herdr helpers. Verified on a real Mac: a headless `/implement` fixed a bug, added its test and passed the Astra review in about 4 minutes.

**Feature sessions.** Keep one Herdr chat per feature. Start a workflow such as `Implement #101` in the repo. Factory registers the first clear task in a verified main chat and attaches later runs in the same chat, including stacked worktrees. Helpers and headless jobs stay independent. For a one-off run set `FACTORY_AUTO_BIND=0` on `agent-state run`.

To give the feature a shorter name, use `agent-queue feature rename "Implement #101" Payments`. Inspect `agent-queue feature show Payments` for suggested older runs. Confirm a match with `agent-queue feature link Payments run <run-dir>`. Correct a mistaken link with `agent-queue feature unlink Payments run <run-dir>` without deleting the original run. Manual binding is still available with `$factory bind "Payments" to epic #100` in Codex or `/factory` elsewhere.

From another chat, say `$factory send Payments in billing a follow-up to check invoice rounding`. Manager assignments matching an exact linked number or branch also go to that inbox. An inbox item never starts a new worker or types into your terminal. The owner checks at workflow boundaries or when you ask `$factory inbox`. It stays pending until the owner acknowledges completion.

For a replacement chat in the same repo, use `$factory recover Payments`. Review the saved decisions, outstanding work and PRs before taking over. Release a live owner with `agent-queue feature release Payments` in the original session. Recovery preserves the inbox and run history, not the entire conversation.

**Factory Manager.** Optionally use one Herdr chat for assignments across checkouts. Type `$factory` in Codex or `/factory` in Claude Code, Pi or Antigravity. With no arguments it shows status. For example, try this in Codex after replacing the paths with your own.

```text
$factory In ~/src/billing fix empty invoices. In ~/src/analytics add a date filter. Keep both local.
```

Each assignment gets a separate workflow in its target repo. Follow up in the same chat or open **Factory** to see progress, blockers and PRs. Use `agent-queue manager list` to find known repositories and job IDs. If a job stays pending, retry it with `agent-queue manager start <repo> <id>`. Use `agent-queue manager answer <repo> <id> "<answer>"` for a blocked job. The manager targets one job per repo at a time. If another dispatcher owns that repo, the manager rejects the assignment before adding it. Other repos can still run.

**Queue.** `agent-queue` stores jobs in `<agent-state root>/factory.sqlite3` and runs them through `agent-run do`, each in its own worktree.

- `agent-queue add "<task>" [args] [--provider codex|claude|pi]` stores the launcher with the job. The default is Claude. Use `--provider codex` for an individual Codex job. Existing jobs keep their provider. Runs ship by default, opening a PR watched by `pr-steward`. Use `noship` to skip shipping.
- `agent-queue issues [label]`: queue open GitHub issues labelled `agent` (or the label you give), once each.
- `agent-queue run [-j N]`: run pending items, 2 at a time by default. Exit codes file them as done, blocked or failed.
- `agent-queue list`: every item; blocked ones show their question.
- `agent-queue answer <id> "<answer>"`: write the answer to the run (`answer.md`) and queue it again with `resume`.

**Dependencies.** Save the ID printed by `add`. Repeat `--after <job-id>` before `--` to require every listed job in the same repo to finish successfully.

```sh
api=$(agent-queue add "Update the API")
ui=$(agent-queue add "Update the UI")
agent-queue add "Check the integration" --after "$api" --after "$ui"
```

`agent-queue list` and the Factory board show each unmet prerequisite by ID and state. A dependent stays pending without taking a slot while independent jobs run. Answer a blocked prerequisite with `agent-queue answer`. Its dependents become eligible only after the resumed job finishes and its helper exits. A failed or dropped prerequisite keeps dependents pending. Drop and re-add those dependents with the replacement ID. Use `agent-queue run` or the dispatcher to pick up eligible jobs.

The first successful add with `--after` upgrades that repo to Factory schema 3. Upgrade and restart older runners before using dependencies. Older readers reject the new schema. Existing queues stay on their current schema until a write requires an upgrade.

**Local dispatcher.** Opt in from the Git checkout where you want jobs to run. One dispatcher owns this repo's queue across worktrees. It never starts other repos, installs a service or merges PRs.

1. `agent-queue dispatch start [-j N]` starts a local background process (default 2 workers). It polls for later arrivals and retries deferred work, backing off from 1 to 15 seconds. The usual provider quotas, budgets, declared paths and repo/global limits still apply.
2. `agent-queue dispatch status` reports running, stopping or stopped. See `$(agent-state root)/queue/dispatch.log` for launches and deferrals.
3. `agent-queue pause` stops new admissions. `agent-queue resume` lets the dispatcher continue. Running jobs finish in either case.
4. `agent-queue dispatch stop` requests shutdown after active jobs finish. After a crash, start again. Recovery requeues expired pre-launch claims and flags uncertain orphaned launches for inspection.
5. `agent-queue dispatch once [-j N]` processes one pending snapshot in the foreground and exits. It **executes eligible jobs**. Factory's Run action uses `agent-queue dispatch drain` for an on-demand background drain that exits when no more work can start.

In Herdr, workers stream progress in auto-closing helpers under `HC_AGENT_MAIN` or `HC_TERMINAL_ID`. The board can also use a live main in the same checkout. Without a parent, workers run headless. Both paths write `main.log` in the run directory. Codex jobs use persistent `codex exec` sessions with the CLI's sandbox defaults and no provider fallback.

**Scorecard.** Open Factory → Stats for the last seven days or a run → Metrics. `agent-stats [days] [--repo <key>]` groups outcomes and first recorded reviews by workflow. `agent-stats --run <dir>` shows one run. Add `--json` for structured output. Execution counts running intervals, excluding blocked time and PR monitoring. Imported runs without event history have unknown timing.

**Workflow hints.** Run `agent-stats --repo "$(agent-state key)" --hints implement` for up to three suggestions from the last seven days. Each pattern needs at least two distinct runs and 50% of runs with evidence for that signal. Only done, failed or blocked runs with creation history count. `--json` includes sample counts even below threshold. Capacity uses recorded fallback roles among measured attempts. Report text never contributes to hints. Hints are local and advisory.

**Load spend** (CLI `--spend`) reads CodeBurn totals and local Claude and Pi session logs on demand. Only sessions linked to one run and helper role count. Main sessions, ambiguous matches and other providers are excluded. The result is partial and cannot enforce a dollar budget.

**After the PR.** `pr-steward` handles failed checks and small review comments on its own (max 3 rounds). For merge conflicts or a long review, type `/steward` in a Claude session on its branch; Claude can't start `/steward` itself.

## Antigravity

[Antigravity](https://antigravity.google/docs) can be the orchestrator too. Its roles are the Pi column of [`workflow-panes.md`](.claude/workflow-panes.md): the same models, `role-agent` chains (planner Astra, then Neon, then Kimi; reviewer the Neon chain ending at DeepSeek V4 Pro), scout and worker models, escalation ladder and risk rules, launched with `hc-agent` or the Pi fallback. `install.sh` links, when `~/.gemini` exists:

- `antigravity/rules/agent-config.md` to `~/.gemini/config/rules/`: an always-on global rule that inlines `~/AGENTS.md` and points at the workflows.
- `antigravity/skills/<workflow>/SKILL.md` to `~/.gemini/config/skills/`: one skill per Pi prompt, the same thin wrapper (`/implement`, `/do`, ...). Skills replace Antigravity's deprecated workflows; `check.sh` fails if a Pi prompt has no twin.

It never replaces a real file or folder there. Machine-local, by hand: Antigravity runs terminal commands in a sandbox without network or access outside the workspace, so allow the workflow commands (Settings > Permissions in the app, or `permissions.allow` in `~/.gemini/antigravity-cli/settings.json` for the CLI), e.g. `command(hc-agent)`, `command(agent-state)`, `command(agent-run)`, `command(role-result)`, `command(role-agent)`, `command(pi)`. Commands with `$(...)` (the scout command) need an exact match, so expect a prompt for those. Unverified: none of this has run in Antigravity yet; Antigravity's terminal is not a Herdr pane, so roles use the Pi fallback unless it was started from Herdr.

## Not in this repo

Secrets, tokens, session history, SQLite, caches, and the `local/` overlay.

If it can get you fired or phished, it does not belong here.
