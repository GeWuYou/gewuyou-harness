@AGENTS.md

## Claude Code mapping

The rules above are vendor-neutral and authoritative. This section only maps them
to Claude Code; see [agent adapters](docs/agent-adapters.md).

- Skills: invoke `$gewuyou-…` from the docs as `/gewuyou-…`. `.claude/skills/`
  holds generated pointers to `.agents/skills/`; edit the canonical skill, then
  run `python3 scripts/agent_adapters.py sync`.
- Native subagents are the Agent tool; continue one with SendMessage. Supply
  their harness-selected task checkout and follow the shared task lifecycle.
- Session start: after `python3 scripts/agent_adapters.py setup --vendor claude`,
  the SessionStart hook injects workspace context, the session id and the harness
  interpreter on startup, resume, clear and compaction. Without it, run
  `workspace context` yourself as AGENTS.md requires.
- When `python3` is unusable here, use the interpreter reported by the hook or by
  `workspace doctor` (`HARNESS_PYTHON`).
- Manager mode (`/gewuyou-team-lead`): dispatch with the Agent tool,
  `subagent_type: gewuyou-worker` (or `gewuyou-reviewer`) and
  `run_in_background: true`, using the skill's dispatch fields with absolute
  `brief:` and `checkout:` paths. Lead from a stable checkout.
- Task isolation comes from the harness worktree pool. Do not use the Agent
  `isolation: "worktree"` option or EnterWorktree for harness or product tasks:
  they create worktrees of the session's repository outside harness leases.
