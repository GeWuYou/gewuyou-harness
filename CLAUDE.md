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
- Manager mode (`/gewuyou-team-lead`): dispatch workers with agent
  `gewuyou-worker` and reviews with `gewuyou-reviewer`, in the background. Lead
  from a stable checkout and pass each worker's task directory explicitly.
