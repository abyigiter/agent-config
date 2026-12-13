---
trigger: always_on
---
@[House rules](~/AGENTS.md)

Workflows from agent-config (`/do`, `/implement`, `/debug`, `/scout-and-plan`, `/test-gap`, `/rollout-check`, `/fix-pr-reviews`, `/council`, `/council-review`, `/verify`, `/cr`) are skills here. Each follows `~/.claude/commands/<name>.md` with the roles of the Pi column in `~/.claude/workflow-panes.md` (same models and `role-agent` chains as Pi), launched through `hc-agent` and `role-agent`, with run dirs and memory from `agent-state`.

If `HC_AGENT_ROLE` is set you are a role inside a workflow, not its orchestrator: do your task and ignore the above.
