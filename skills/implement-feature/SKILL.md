---
name: implement-feature
description: >-
  Plans, then implements, a new or large full-stack feature. Use when the user
  asks to implement a feature, build a new flow, ship an epic, or make a
  cross-cutting change that touches API, schema, and UI. Not for one-line
  fixes, PR review, or comment posting.
---

# Implement feature

Plan first. Then ship the full vertical slice.

While coding, also follow `development` (`~/.agents/skills/development/SKILL.md`). This skill only adds plan mode and the cross-repo inventory.

## Anti-triggers

- One-file or obvious bugfix: follow `development`. Do not switch to plan mode.
- PR review / leave comments: `/code-review`.
- "Skip the plan" / "just implement": stay in agent mode. Still follow the other rules.

## Defaults (do not ask)

Everything in `development`'s Defaults table applies (full-stack, one PR per repo, no deferral, scoped checks, browser off unless asked, no CI polling). Plus:

| Choice | Default |
|---|---|
| Plan | Plan first. Write the plan. Wait for go-ahead. |
| Repos | Inventory sibling repos the feature needs. Implement every piece. |

## 1. Plan mode first

Plan before writing code (use the harness's plan mode if it has one).

Do not start implementation until he says go (or "implement", "ship it", "do it").

While planning:

- Always run `scout` subagents first (parallel, one per area: this repo, each sibling repo, schema/contracts). Plan from their compressed context, not from your own wide reads. Then hand the scout output to `planner` if available.
- Trace the user journey (entry, data, permissions, empty/error/success).
- Check meeting notes if this sounds like a named decision.
- Read the nearest existing owner in code. Do not invent a parallel path.

### Plan location

If the project documents a `docs/` (or similar) layout, put the plan there and follow that layout.

Otherwise keep the plan in plan-mode chat. Do not invent a docs convention.

Plan shape:

```markdown
<2-4 plain sentences: what this does and why. No jargon. Human summary.>

## Cross-repo
- <this repo>: …
- <sibling>: … (or none, with a one-line why)

## Execution detail
1. <bounded step> — verify: <fast check>
```

The human summary is for him. Execution detail is for the agent. No speculative alternatives you will not take.

## 2. Cross-repo inventory

Search sibling checkouts next to this repo when the feature cannot ship from one repo alone.

A piece is in scope if the feature cannot work in production without it: contract, persistence, RPC, UI, adapter, env, secret, image, cron, deploy.

Write every such piece in **Cross-repo**. Then implement it. Do not leave required sibling work as a comment on this PR.

One PR per repo when the change spans repos. Link them. Ship them together. That is not "splitting too much."

## 3. Implement

After go-ahead, implement. Follow `development`.

Follow the plan's execution steps in order. Each step has a verify. Run that verify before the next step.
