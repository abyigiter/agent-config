---
name: factory-lite
description: >-
  Solo-operator project conventions adapted from pkieltyka/factory (MIT): a local
  FACTORY.md brief, TODO.md tracker, notes loop, and review rules. State lives in
  ~/.agents/repos/<key>/ (agent-state), never in the repos. Use when a project has factory
  state, when setting one up, or when curating learned: lines into notes.
---

# Factory-lite

Four conventions, adopted per project through local state, not repo files. Nothing is committed to the project. The state dir for a repo is `~/.agents/repos/<key>/` (`agent-state root` prints it; the key is owner-repo from `origin`, shared by every worktree). It already holds the repo's `memory.md` and `runs/`, so FACTORY.md, TODO.md and notes sit beside them and nothing needs to live in a repo that cannot hold files. An older `~/.agents/factory/<slug>/` keeps working: use it when it exists and the new dir has no FACTORY.md. Workflows do not need FACTORY.md: `memory.md` is the default. On first use, seed the dir from the templates and fill in the Project section. The main session is the operator: it assigns, curates and integrates; subagents (scout, planner, worker, reviewer) do the work.

```text
~/.agents/repos/<key>/
  memory.md       durable repo lessons (agent-state)
  runs/           workflow runs (agent-state)
  FACTORY.md      brief, seeded from templates/FACTORY.md
  TODO.md         task tracker, seeded from templates/TODO.md
  notes/activity/ working notes
```

## 1. Project brief

`FACTORY.md` in the state dir, seeded from [templates/FACTORY.md](templates/FACTORY.md). It names the tracker, the workflow and the notes policy, so any session picks the same rules up. Keep it short; it is a contract, not a wiki.

## 2. Task tracker

`TODO.md` next to the brief, seeded from [templates/TODO.md](templates/TODO.md). The format is the point:

- Items are numbered once and never renumbered: `- [ ] (N) Title`. `(N)` refers to TODO items; reserve `#N` for GitHub issues and PRs.
- `## Ready` is the assignment gate: only the owner puts items there. Agents never self-assign ready work.
- Each item carries `owner`, `criteria`, `verdict`, `next` bullets as they become known. `criteria` before work starts, `verdict` after review.
- Done items keep their commit; prune `## Done` back to ~20 entries.

## 3. Notes loop

When the brief enables notes ([references/notes.md](references/notes.md) has the full rules):

- Every implement or fix report may end with exactly one `learned: <what a later task would otherwise get wrong>` line. Non-obvious, verified, durable, or nothing: most reports have none.
- Every workflow also appends the one-line `learned:` to `memory.md` with `agent-state learn`; notes keep the longer `decision` and `learning` notes and observations.
- Only the operator writes note files. After a run, promote qualifying `learned:` lines into `<state dir>/notes/activity/` as `learning` or `decision` notes; leave observations as files with `status: provisional`.
- Before non-trivial work, read the notes the task links and search the state dir's `notes/` once for the task's terms. A verified learning binds until superseded; everything else is a hint to check against the code.
- Supersede stale notes, never rewrite them.

## 4. Review rules

For any review of team work:

- The verdict names what was reviewed: the exact commit (`git rev-parse HEAD`), or the changed paths for uncommitted work.
- Per acceptance criterion: `met`, `not met`, or `met but not tested`. Untested criteria are findings, not passes.
- Escalation: after two fix/review rounds on one item, the operator decides (ship, defer or drop) instead of looping again.
- Work that could lose data or touch security gets two independent reviews of the same exact commit before integration.
- Reviewers report, never edit.
