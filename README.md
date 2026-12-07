# agent-config

Portable brain for Claude, Codex, Cursor, OpenCode, and Pi.

This is the stuff I install on a new machine so the agent stops:

- writing like a LinkedIn ghost
- inventing a helper "for later"
- saying "Hope this helps"
- using an em dash like it pays rent

It is allowed to write less code than it wanted to. That is the whole product.

```bash
git clone git@github.com:abyigiter/agent-config.git ~/agent-config
~/agent-config/install.sh
```

Symlinks. Not a framework. If you want a platform, you are already lost.

## What lives here

| Path | Job |
|---|---|
| `AGENTS.md` | House rules. One file. No vibes doc. |
| `SOUL.md` | Always-on voice (ADHD). Linked into Claude and Codex. |
| `grok-bot/` | Generic Grok Bot instructions, one per bot. Real ones in `local/grok-bot/`. Not installed, just kept. |
| `skills/` | How to code, review, debug, and draft Slack |
| `cursor/rules/` | Cursor rules. ADHD is always on. Wiki schema is globbed to `wiki/**` and `raw/**`. |
| `opencode/opencode.json` | OpenCode via OpenRouter. GLM 5.3 default, Fable planner, DeepSeek implementer. All OpenRouter models in the picker. ClickHouse, Bruin, Lightdash, Allium, Figma (desktop), Google Drive MCPs. Slack off. |
| `pi/settings.json` | Pi via OpenRouter. GLM 5.4 at high thinking by default. The model cycle also has GLM 5.3 / 5.3 Flash / 5.3 Flash Nitro, DeepSeek V4 Pro / V4.1 Flash, Kimi K3.1 Pro, Grok 4.7, GPT-6.1 Sol / 6 Luna / 6 Astra, and Claude Fable / Sonnet / Opus / Haiku. Gemini, Muse Spark, and Qwen are out: our OpenRouter ZDR policy rejects them (Qwen has no ZDR endpoint). MCPs stay in a machine-local `~/.pi/agent/mcp.json`, not in the repo. |
| `pi/models.json` | Custom OpenRouter model defs Pi doesn't ship yet (Claude Haiku 5.5, GLM 5.4, GLM 5.3 Flash Nitro, DeepSeek V4.1 Flash Nitro). |
| `bin/hc-agent` | Runs an agent role as a live pane in the current [Herdr](https://herdr.dev) tab and returns its report. Every workflow uses it. See [Herdr panes](#herdr-panes). |
| `.claude/agents/`, `.claude/commands/`, `.claude/workflow-panes.md` | Claude Code role prompts (`scout`, `planner`, `reviewer`, `worker`) and the chain commands. Every chain runs scout on DeepSeek V4.1 Flash and worker on GLM 5.4 via Pi; planner (Fable or Opus) and reviewer (Opus) stay Claude. `workflow-panes.md` holds the shared pane rules and commands. See [Claude subagents](#claude-subagents). |
| `pi/agents/`, `pi/prompts/` | Subagents via the [`pi-subagents`](https://github.com/nicobailon/pi-subagents) package. Builtin `scout` / `reviewer` / `worker` get model overrides in `pi/settings.json` (`subagents.agentOverrides`); custom `planner` (Kimi K3.1 Pro, high) lives in `pi/agents/`. No Claude or GPT in Pi agents, on purpose. Chains: `/implement`, `/scout-and-plan`, `/council`, `/council-review`, `/verify`, `/fix-pr-reviews`, `/debug`, `/test-gap`, `/rollout-check`, `/cr` (shells out to `claude`, always `--comment`). |
| `pi/extensions/*.ts` | Small local Pi extensions, linked into `~/.pi/agent/extensions/`. `fleet-hotkey.ts`: `ctrl+shift+a` opens `/subagents-fleet`. |
| `pi/themes/` | Soft Catppuccin-Macchiato palette for the Pi TUI (`macchiato`, active by default). |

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
| `development` | One story, one PR. No "follow-up". Make, not vibes. |
| `go` | `err`, `new(value)`, one `TestX`. Project skills still win. |
| `react` | No `any`. Existing UI. Typecheck is not the screen working. |

**Think first**

| Skill | Use |
|---|---|
| `implement-feature` | Plan mode (scout subagents gather context first), then the full slice. |
| `writing-design-proposals` | An RFC a human can actually follow. |
| `grilling` | Interview loop that stress-tests a plan. `/implement` classifies the task first and runs it only when the task is thin. From mattpocock/skills. |
| `handoff` | Compact this chat for the next agent. You have to ask. |
| `factory-lite` | [pkieltyka/factory](https://github.com/pkieltyka/factory) conventions, minus rodeo: `FACTORY.md` brief, `TODO.md` tracker, `learned:` notes loop, review rules. State lives in `~/.agents/factory/<slug>/`, never in the repo. |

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
| `agent-browser` | Browser CLI. Prefer over Playwright |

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
~/.pi/agent/agents/*.md
~/.pi/agent/prompts/*.md
~/.pi/agent/extensions/*.ts
```

OpenCode picks up skills from `~/.agents/skills` natively, so no extra links. Bruin, Lightdash, and Allium MCPs read tokens from `~/.config/opencode/{bruin,lightdash,allium}.token` (not in the repo). ClickHouse and Google Drive use OAuth: `opencode mcp auth <name>`. Figma uses the Figma desktop app's local MCP server (remote Figma MCP only allowlists other clients). Slack is disabled: its MCP needs a pre-registered Slack app.

Pi reads skills from `~/.agents/skills` natively too. Its MCPs mirror the OpenCode set from the machine-local `~/.pi/agent/mcp.json` (not in the repo) and read the same token files. OAuth servers sign in with `pi mcp login <name>`.

## Subagent workflows

The parent session drives every chain: it runs one subagent per stage, waits for it to finish, and passes its output into the next stage's task. `scout`, `planner`, and `reviewer` are read-only recon and review; `worker` is the only role that edits files and run the checks.

### `/implement`

```mermaid
flowchart LR
    R([request]) --> S["scout"]
    S -- "context + original task" --> P["planner"]
    P -- "plan + original task" --> W["worker"]
    W --> V["reviewer<br/>blind"]
    V -- "BLOCK (max 2x)" --> W
    V -- OK --> O(["worker report + verdict"])
```

Before the planner, the session classifies the task. Clear goal, scope, and done-criteria: it prints `Classifier: ready` and moves on. Thin: it runs the `grilling` skill on the open decisions only. The planner always writes acceptance criteria, and the reviewer sees only the task and those criteria, never the worker's output.

On BLOCK (bugs, design issues, or an unmet criterion) the worker fixes in the same pane and a fresh reviewer looks again, at most 2 rounds, then it stops and asks you. This replaced `/implement-and-review`.

Flags:
- `council`: the plan step runs [`/council`](#council) (three planners in parallel panes, merged by the main session). Without the flag, the session asks one yes/no question when it rates the task large, ambiguous or architectural. Small tasks keep one planner.
- `verify`: after review, runs `/verify` with the plan's acceptance criteria; failures go back to the worker once. Without it, a UI diff ends with a `/verify` hint.

Models: scout DeepSeek V4.1 Flash, worker GLM 5.4 on both platforms. Planner: Kimi K3.1 Pro in Pi; in Claude Code the session picks Fable (large or ambiguous) or Opus (small or scoped). Reviewer: DeepSeek V4 Pro in Pi, Opus 5.5 medium in Claude Code.

Sources: [Claude Code](.claude/commands/implement.md) · [Pi](pi/prompts/implement.md)

### `/scout-and-plan`

```mermaid
flowchart LR
    R([request]) --> S["scout"]
    S -- "context + original task" --> P["planner"]
    P --> O(["returned plan"])
```

No edits: both stages are read-only, and no worker runs.

Sources: [Claude Code](.claude/commands/scout-and-plan.md) · [Pi](pi/prompts/scout-and-plan.md)

### `/council`

Three blind planners on different models answer the same plan or decision question at the same time, each in its own pane: Fable, DeepSeek V4 Pro and Kimi K3.1 Pro in Claude Code; GLM 5.4, DeepSeek V4 Pro and Kimi K3.1 Pro in Pi. They all start from one shared scout context. The main session acts as supervisor, not a vote counter: it states what all three agree on, names each disagreement and picks a side with the reason, and keeps a point only one member raised only after confirming it. Standalone, it returns a decision memo (recommendation, why, plan, risks, rejected options, who said what). Called from `/implement ... council`, it returns one implementation plan with acceptance criteria. Trivial or settled questions get answered directly, without a council.

In Pi this replaces the `/council` that `pi-subagents` ships; `pi/settings.json` hides that one with a package filter (`"prompts": ["-prompts/council.md"]`).

Sources: [Claude Code](.claude/commands/council.md) · [Pi](pi/prompts/council.md)

### `/council-review`

Three blind reviewers on different models review a PR or the current diff at the same time, each in its own pane: Opus, DeepSeek V4 Pro and Kimi K3.1 Pro in Claude Code; GLM 5.4, DeepSeek V4 Pro and Kimi K3.1 Pro in Pi (no Claude). The main session merges their findings, dedupes them, ranks them by severity and agreement (`3/3`, `2/3`, `1/3`), and keeps a `1/3` finding only after confirming it in the code. With `comment`, it posts one review to the PR in the `/cr` format. Use it on risky PRs; `/cr` stays the default.

```mermaid
flowchart LR
    T(["PR or diff"]) --> A["reviewer-opus / glm"]
    T --> B["reviewer-deepseek"]
    T --> C["reviewer-kimi"]
    A & B & C --> M{"main session<br/>merge, dedupe, rank"}
    M --> O(["findings + verdict<br/>(comment: one PR review)"])
```

Sources: [Claude Code](.claude/commands/council-review.md) · [Pi](pi/prompts/council-review.md)

### `/verify`

A `verifier` pane (GLM 5.4) checks the change in the real browser with `ego-browser` (ego lite), not agent-browser. The main session builds up to 8 checks from your request, the plan's acceptance criteria and the UI files in the diff. The verifier reuses a running dev server or starts one in the hidden `app-<repo>` terminal (stop it with `hc kill app-<repo>`). It takes a screenshot per check and reads console errors, then reports each check as PASS / FAIL / BLOCKED. It never edits code. `/implement ... verify` runs it automatically.

Sources: [Claude Code](.claude/commands/verify.md) · [Pi](pi/prompts/verify.md)

### `/fix-pr-reviews`

Both platforms. Scout collects every review comment and thread, planner triages each into fix / add-test / stale / answer / disagree / ask with a draft reply, worker (GLM 5.4) makes the fixes. In Herdr all three run as panes. The main session then reads the full diff and approves each item, sending the worker back (same pane) at most twice. Only approved changes are committed. Push happens with `push` in the arguments, otherwise after you say `push`. After the push: fixed and stale threads get a `Fixed in <sha>` reply and are resolved; answer and disagree threads get a reply and stay open for the reviewer.

```mermaid
flowchart LR
    S["scout<br/>comments + thread ids"] --> P["planner<br/>checklist + draft replies"]
    P --> A{"ask items?"}
    A -- "you decide" --> W
    A -- none --> W["worker<br/>fixes, scoped checks"]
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

`/debug` edits nothing if no hypothesis is confirmed. `/test-gap` never edits production code. `/rollout-check` is read-only end to end.

Sources: debug ([Claude Code](.claude/commands/debug.md) · [Pi](pi/prompts/debug.md)) · test-gap ([Claude Code](.claude/commands/test-gap.md) · [Pi](pi/prompts/test-gap.md)) · rollout-check ([Claude Code](.claude/commands/rollout-check.md) · [Pi](pi/prompts/rollout-check.md))

## Herdr panes

Inside the [Herdr](https://herdr.dev) desktop app (`HC_TERMINAL_ID` is set), every workflow (including `/cr`) runs each role as a live pane in the current tab through `bin/hc-agent`, instead of as a hidden subagent. You can watch every role work and type into its pane to steer it. Outside Herdr, it falls back to subagents. The rules and per-platform commands live in one file, [`.claude/workflow-panes.md`](.claude/workflow-panes.md), which every workflow reads.

```text
┌────────────┬────────────┐
│ you        │ 1st agent  │
├────────────┼────────────┤
│ 2nd agent  │ 3rd agent  │
└────────────┴────────────┘
```

```bash
hc-agent [--fresh] [--place right|down] [--of <terminal>] <role> <prompt-file> <out-file> -- <agent cmd...>
hc-agent close <role>... | --all
```

- The agent writes its report to `<out-file>`; `hc-agent` prints it and returns.
- `hc-agent` adds `--name <role>` to the agent command (pi and claude both take it), so the Herdr sidebar lists the pane as `π - worker - <dir>` or `✳ reviewer` instead of the session title.
- Panes stay open. Calling the same role again sends the new task into its pane, keeping its context, so the main session can say "tell worker to also fix X". `--fresh` replaces the pane. Workflows use `--fresh` on each role's first call per run and always for the reviewer, so the review stays blind.
- Panes close only when you close them or ask for `hc-agent close`.
- If an agent goes idle without writing its report, it gets one reminder, then `hc-agent` exits 1 with the agent's last screen. Exit 3 means "not in Herdr" or "called from inside an agent pane" (`HC_AGENT_ROLE` is set in every pane, so a pane's own workflows don't open nested panes); callers fall back. `HC_AGENT_TIMEOUT` (default 3600s) caps the wait.
- Parallel calls (a council) are fine: `hc-agent` takes a per-tab lock while it places and labels a pane, so three panes started at once still form the grid.
- Panes are not children of the main session: if it dies mid-run, they stay until closed.

## Pi subagents

After `./install.sh`, run `/reload` in pi (or start a new session).

Chain diagrams: [Subagent workflows](#subagent-workflows).

| Agent | Model | Defined in |
|---|---|---|
| `scout` | DeepSeek V4.1 Flash (max thinking) | `pi-subagents` builtin, model override in `pi/settings.json` |
| `planner` | Kimi K3.1 Pro (high) | `pi/agents/planner.md` (read-only tools) |
| `reviewer` | DeepSeek V4 Pro (high) | builtin + override |
| `worker` | GLM 5.4 (high) | builtin + override |

Other builtins (`researcher`, `oracle`, `delegate`, `evidence-auditor`, ...) inherit the session model.

Chains:

```
/implement add input validation to the signup handler      # scout -> planner -> worker -> reviewer, fix loop (Herdr panes when inside Herdr)
/scout-and-plan migrate auth to OAuth                       # scout -> planner, no edits
/council should webhooks retry in the worker or the queue? # 3 planners in parallel panes, merged into one decision memo
/council-review 42 comment                                 # 3 blind reviewers in parallel panes, merged into one PR review
/verify signup form shows the new error state            # verifier pane checks it in ego-browser, screenshots + PASS/FAIL
/cr high 42                                                # Claude built-in review via claude CLI; always posts inline comments
/fix-pr-reviews 42 push                                    # scout -> planner -> worker -> main session approves -> commit, push, reply, resolve
```

Single agent or parallel, in plain English:

```
use scout to find where session tokens are validated
use reviewer to review my uncommitted changes
run 3 scouts in parallel: one for the API routes, one for the DB layer, one for the tests
```

Watching runs:

- FleetView sits under the editor and lists active runs. `/subagents-fleet` (or `ctrl+shift+a`, from `pi/extensions/fleet-hotkey.ts`) opens the live inspector: browse children, read transcripts, steer, or stop.
- Chains usually run async. Ask "show active async runs" to check on them.
- `/subagents-doctor` checks the setup. `/subagents-guide [topic]` has the built-in docs.

Notes:

- Each subagent is a separate `pi` process with a fresh context. Write tasks for someone who hasn't read the conversation.
- `pi-subagents` loads a repo's `.pi/agents/` by default (`agentScope: "both"`), and project agents win name collisions. Only run it in repos you trust.
- To change a builtin's model, edit `subagents.agentOverrides` in `pi/settings.json`. Don't copy a builtin into `pi/agents/`, because a same-name file replaces the bundled definition wholesale.
- The chain prompts embed a `js workflow` script (the `pi-subagents` workflow API). The legacy `chain` parameter is no longer supported.

## Claude subagents

The same four roles and chains as Pi, for Claude Code. Panes in Herdr; outside it, planner and reviewer run through the Agent tool and scout and worker through `pi -p`. Chain diagrams: [Subagent workflows](#subagent-workflows).

| Agent | Model | Tools |
|---|---|---|
| `scout` | DeepSeek V4.1 Flash via Pi in every chain (the `scout.md` prompt is appended). Haiku 5.5 when called directly. | Read, Grep, Glob, Bash (read-only) |
| `planner` | Fable 5.2, `effort: medium` (chains pick Fable or Opus per task) | Read, Grep, Glob (+ Write for its report file in a pane) |
| `reviewer` | Opus 5.5, `effort: high` (`/implement` uses medium) | Read, Grep, Glob, Bash (read-only; + Write for its report file in a pane) |
| `worker` | GLM 5.4 via Pi in every chain. Sonnet 5.5 when called directly. | all |

```
/scout-and-plan migrate auth to OAuth                     # scout -> planner, no edits
/implement add input validation to the signup handler    # scout -> planner -> worker -> reviewer, fix loop (Herdr panes when inside Herdr)
/council should webhooks retry in the worker or the queue? # 3 planners in parallel panes, merged into one decision memo
/council-review 42 comment                               # 3 blind reviewers in parallel panes, merged into one PR review
/verify signup form shows the new error state           # verifier pane checks it in ego-browser, screenshots + PASS/FAIL
/cr high 42                                               # built-in /code-review + --comment (named cr to avoid shadowing it)
/fix-pr-reviews 42 push                                  # scout -> planner -> worker -> main session approves -> commit, push, reply, resolve
/debug 502 on POST /transfers after deploy             # scout -> planner (ranked hypotheses) -> worker (check, then fix)
/test-gap                                                # reviewer finds untested changes -> worker writes tests only
/rollout-check apps/omsx                                 # scout -> reviewer, read-only dev/stg drift and rollout risk
```

- The `polygon-core` plugin's `guard-agent-model-pin` hook blocks Agent calls that don't pass `model`. That parameter only takes aliases and overrides the frontmatter, so the commands pass `opus` / `fable` explicitly. The frontmatter full IDs still apply when you call an agent directly without the hook.
- `haiku` resolves to Haiku 4.5 by default. To get 5.5, set `"env": { "ANTHROPIC_DEFAULT_HAIKU_MODEL": "claude-haiku-5-5" }` in the machine-local `~/.claude/settings.json` (not in the repo).

## Not in this repo

Secrets, tokens, session history, SQLite, caches, and the `local/` overlay.

If it can get you fired or phished, it does not belong here.
