# Factory

## Project

## Tasks

Tasks and bugs are tracked in `TODO.md` next to this brief (local state, `~/.agents/factory/<slug>/`; nothing of this is committed to the repo). Start each item with `- [ ] (N) Title`; N is the largest number in the file plus one, never changed, never reused. Refer to a TODO item as `(N)`; reserve `#N` for GitHub issues and pull requests. Record fields (`owner`, `criteria`, `work`, `verdict`, `next`) as four-space `*` bullets as they become known.

```markdown
- [ ] (2) Title
    * description
    * criteria: ...
    * next: ...

- [ ] (1) Fix the README typo
```

`## Ready` holds, in order, the items the operator may assign without asking the owner; only the owner puts an item there or reorders it. An assigned item moves to `## In progress` with its owner on the checkbox line. Integrated work moves to the top of `## Done` as `- [x]` with its commit. When `## Done` exceeds 20 items, drop the lowest numbers.

## Workflow

The team works through ready items on its own; the owner sets direction. The operator assigns each step with acceptance criteria and keeps the tracker updated.

| Step | Who | Output |
|---|---|---|
| 1. Direction | The owner | Goals and priorities. Only the owner marks an item ready. |
| 2. Plan | The planner agent, or the worker for small fixes | A plan with acceptance criteria. |
| 3. Build | The worker agent | Code and tests, following the plan. |
| 4. Review | The reviewer agent | A verdict on the exact diff or commit. |
| 5. Integrate | The operator | Confirms approval and checks, then integrates and updates the tracker. |

- Review rules: the verdict names the exact commit or changed paths, marks each criterion `met` / `not met` / `met but not tested`; after two fix/review rounds the operator decides; data-loss or security-touching work gets two independent reviews of the same commit.
- One item in progress at a time. Parallel work only with separate worktrees and ticket branches; the operator merges.
- Every agent reports to whoever assigned its work when it finishes, is blocked, or needs a decision.

## Notes

Enabled. Location: `notes/` in this state dir, folders: `activity/`. See the factory-lite skill's references/notes.md for the convention.
