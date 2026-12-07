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
| `pi/settings.json` | Pi via OpenRouter. GLM 5.4 at high thinking by default. The model cycle also has GLM 5.3 / 5.3 Flash / 5.3 Flash Nitro, DeepSeek V4 Pro / V4.1 Flash, Kimi K3, Grok 4.7, GPT-6.1 Sol / 6 Luna / 6 Astra, and Claude Fable / Sonnet / Opus / Haiku. Gemini, Muse Spark, and Qwen are out: our OpenRouter ZDR policy rejects them (Qwen has no ZDR endpoint). MCPs stay in a machine-local `~/.pi/agent/mcp.json`, not in the repo. |
| `pi/models.json` | Custom OpenRouter model defs Pi doesn't ship yet (Claude Haiku 5.5, GLM 5.4, GLM 5.3 Flash Nitro, DeepSeek V4.1 Flash Nitro). |
| `bin/hc-agent` | Runs an agent role as a live pane in the current [Herdr](https://herdr.dev) tab and returns its report. Used by `/implement`. See [Herdr panes](#herdr-panes). |
| `.claude/agents/`, `.claude/commands/` | Claude Code subagents `scout` (Haiku 5.5), `planner` (Fable 5.2 default, `/implement` picks Fable or Opus per task), `reviewer` (Opus 5.5, high effort), `worker` + `pr-fixer` (Sonnet 5.5), and the chain commands. `/implement` runs scout on DeepSeek V4.1 Flash and worker on GLM 5.4, both via Pi. See [Claude subagents](#claude-subagents). |
| `pi/agents/`, `pi/prompts/` | Subagents via the [`pi-subagents`](https://github.com/nicobailon/pi-subagents) package. Builtin `scout` / `reviewer` / `worker` get model overrides in `pi/settings.json` (`subagents.agentOverrides`); custom `planner` (Kimi K3, high) and `pr-fixer` (GLM 5.4, high) live in `pi/agents/`. No Claude or GPT in Pi agents, on purpose. Chains: `/implement`, `/scout-and-plan`, `/implement-and-review`, `/fix-pr`, `/fix-pr-reviews`, `/debug`, `/test-gap`, `/rollout-check`, `/code-review` (shells out to `claude`, always `--comment`). |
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

The parent session drives every chain: it runs one subagent per stage, waits for it to finish, and passes its output into the next stage's task. `scout`, `planner`, and `reviewer` are read-only recon and review; `worker` and `pr-fixer` are the only roles that edit files and run the checks.

### `/implement`

```mermaid
flowchart LR
    R([request]) --> S["scout"]
    S -- "context + original task" --> P["planner"]
    P -- "plan + original task" --> W["worker"]
    W --> V["reviewer<br/>(Claude Code only)"]
    V --> O(["worker report + verdict"])
```

Before the planner, the session classifies the task. Clear goal, scope, and done-criteria: it prints `Classifier: ready` and moves on. Thin: it runs the `grilling` skill on the open decisions only. The planner always writes acceptance criteria, and the reviewer sees only the task and those criteria, never the worker's output.

Claude Code differs: the session picks the `planner` model per task (Fable for large or ambiguous work, Opus for small or scoped work). `scout` (DeepSeek V4.1 Flash) and `worker` (GLM 5.4) run through Pi, since the Agent tool only runs Claude models; Pi's `/implement` pins GLM 5.4 on the worker too. A final fast review runs: `reviewer` (Opus 5.5, medium) reads the diff and reports. It does not apply fixes.

Inside Herdr, every role runs as a live pane instead of a hidden subagent. See [Herdr panes](#herdr-panes).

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

### `/implement-and-review`

The fix stage differs by platform. Claude Code only runs the fix worker when the reviewer flags Bugs or Design issues. Pi always runs it and tells it to change nothing when the verdict is OK with no findings. The reviewer is blind: it gets the task and the diff, never the worker's report. A BLOCK verdict triggers a fix then a re-review, capped at 2 fix/review cycles, then it stops and asks you.

```mermaid
flowchart TB
    subgraph CC["Claude Code"]
        direction LR
        A([request]) --> B["worker"]
        B -- "original task + worker report" --> C["reviewer"]
        C -. "inspects" .-> D[("current diff")]
        C --> E{"Bugs or Design issues?"}
        E -- "yes" --> F["fix worker<br/>review + original task"]
        E -- "no" --> G(["final worker report<br/>+ reviewer verdict"])
        F --> G
    end
    subgraph PP["Pi"]
        direction LR
        H([request]) --> I["worker"]
        I -- "original task + worker report" --> J["reviewer"]
        J -. "inspects" .-> K[("current diff")]
        J --> L["fix worker<br/>no changes when verdict is OK with no findings"]
        L --> M(["final worker report<br/>+ reviewer verdict"])
    end
```

Sources: [Claude Code](.claude/commands/implement-and-review.md) · [Pi](pi/prompts/implement-and-review.md)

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

### `/fix-pr`

You describe a fix for your own PR; `pr-fixer` (Sonnet 5.5 in Claude Code, GLM 5.4 in Pi) makes it on the checked-out PR head. The main session then makes a new follow-up commit (never an amend). It pushes only if you pass `push`. Review comments are not read: that is `/fix-pr-reviews`.

```mermaid
flowchart LR
    U(["PR + your fix request"]) --> F["pr-fixer<br/>edit + scoped checks"]
    F --> C(["main session: follow-up commit, push only on push"])
```

Sources: [Claude Code](.claude/commands/fix-pr.md) · [Pi](pi/prompts/fix-pr.md)

### `/debug`, `/test-gap`, `/rollout-check`

Both platforms. The Pi versions use the same stages with the Pi model overrides.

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

Inside the [Herdr](https://herdr.dev) desktop app (`HC_TERMINAL_ID` is set), `/implement` runs each role as a live pane in the current tab through `bin/hc-agent`, instead of as a hidden subagent. You can watch every role work and type into its pane to steer it. Outside Herdr, it falls back to the subagents above.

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
- Panes stay open. Calling the same role again sends the new task into its pane, keeping its context, so the main session can say "tell worker to also fix X". `--fresh` replaces the pane. `/implement` uses `--fresh` on each role's first call per run and always for the reviewer, so the review stays blind.
- Panes close only when you close them or ask for `hc-agent close`.
- If an agent goes idle without writing its report, it gets one reminder, then `hc-agent` exits 1 with the agent's last screen. Exit 3 means "not in Herdr" (callers fall back). `HC_AGENT_TIMEOUT` (default 3600s) caps the wait.
- Panes are not children of the main session: if it dies mid-run, they stay until closed.

## Pi subagents

After `./install.sh`, run `/reload` in pi (or start a new session).

Chain diagrams: [Subagent workflows](#subagent-workflows).

| Agent | Model | Defined in |
|---|---|---|
| `scout` | DeepSeek V4.1 Flash (max thinking) | `pi-subagents` builtin, model override in `pi/settings.json` |
| `planner` | Kimi K3 (high) | `pi/agents/planner.md` (read-only tools) |
| `reviewer` | DeepSeek V4 Pro (high) | builtin + override |
| `worker` | GLM 5.4 (high) | builtin + override |
| `pr-fixer` | GLM 5.4 (high) | `pi/agents/pr-fixer.md` (edit tools, used by `/fix-pr`) |

Other builtins (`researcher`, `oracle`, `delegate`, `evidence-auditor`, ...) inherit the session model.

Chains:

```
/implement add input validation to the signup handler      # scout -> planner -> worker (Herdr panes when inside Herdr)
/scout-and-plan migrate auth to OAuth                       # scout -> planner, no edits
/implement-and-review add retry to the webhook client      # worker -> reviewer -> worker
/code-review high 42                                       # Claude built-in review via claude CLI; always posts inline comments
/fix-pr-reviews 42 push                                    # scout -> planner -> worker -> main session approves -> commit, push, reply, resolve
/fix-pr 42 handle nil wallet in transfer push              # pr-fixer edits, main session commits; push only if asked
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

The same five roles and chains as Pi, for Claude Code. Chain diagrams: [Subagent workflows](#subagent-workflows).

| Agent | Model | Tools |
|---|---|---|
| `scout` | Haiku 5.5 (`/implement` runs DeepSeek V4.1 Flash via Pi instead) | Read, Grep, Glob, Bash (read-only) |
| `planner` | Fable 5.2, `effort: medium` (`/implement` overrides with Fable or Opus per task) | Read, Grep, Glob |
| `reviewer` | Opus 5.5, `effort: high` | Read, Grep, Glob, Bash (read-only) |
| `worker` | Sonnet 5.5 (`/implement` runs GLM 5.4 via Pi instead) | all |
| `pr-fixer` | Sonnet 5.5 | Read, Edit, Write, Grep, Glob, Bash |

```
/scout-and-plan migrate auth to OAuth                     # scout -> planner, no edits
/implement add input validation to the signup handler    # scout -> planner -> worker -> reviewer (Herdr panes when inside Herdr)
/implement-and-review add retry to the webhook client    # worker -> reviewer -> worker (fix pass only if needed)
/cr high 42                                               # built-in /code-review + --comment (named cr to avoid shadowing it)
/fix-pr-reviews 42 push                                  # scout -> planner -> worker -> main session approves -> commit, push, reply, resolve
/fix-pr 42 handle nil wallet in transfer push            # pr-fixer edits, main session commits; push only if asked
/debug 502 on POST /transfers after deploy             # scout -> planner (ranked hypotheses) -> worker (check, then fix)
/test-gap                                                # reviewer finds untested changes -> worker writes tests only
/rollout-check apps/omsx                                 # scout -> reviewer, read-only dev/stg drift and rollout risk
```

- The `polygon-core` plugin's `guard-agent-model-pin` hook blocks Agent calls that don't pass `model`. That parameter only takes aliases and overrides the frontmatter, so the commands pass `haiku` / `opus` / `sonnet` explicitly. The frontmatter full IDs still apply when you call an agent directly without the hook.
- `haiku` resolves to Haiku 4.5 by default. To get 5.5, set `"env": { "ANTHROPIC_DEFAULT_HAIKU_MODEL": "claude-haiku-5-5" }` in the machine-local `~/.claude/settings.json` (not in the repo).

## Not in this repo

Secrets, tokens, session history, SQLite, caches, and the `local/` overlay.

If it can get you fired or phished, it does not belong here.
