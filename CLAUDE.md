@AGENTS.md

## Claude Code mapping

The rules above are vendor-neutral and authoritative. This section only maps them
to Claude Code; see [agent adapters](docs/agent-adapters.md).

- Skills: invoke `$gewuyou-…` from the docs as `/gewuyou-…`. `.claude/skills/`
  holds generated pointers to `.agents/skills/`; edit the canonical skill, then
  run `python3 scripts/agent_adapters.py sync`.
- Native subagents are the Agent tool; continue one with SendMessage. Product
  member work uses harness task worktrees, never the Agent tool's
  `isolation: worktree`, which only isolates this harness repository.
- Session start: after `python3 scripts/agent_adapters.py setup --vendor claude`,
  the SessionStart hook injects workspace context, the session id and the harness
  interpreter on startup, resume, clear and compaction. Without it, run
  `workspace context` yourself as AGENTS.md requires.
- When `python3` is unusable here, use the interpreter reported by the hook or by
  `workspace doctor` (`HARNESS_PYTHON`).
- Manager mode (`/gewuyou-team-lead`): dispatch workers with agent
  `gewuyou-worker` and reviews with `gewuyou-reviewer`, in the background. Lead
  from the harness primary checkout; an EnterWorktree session confines subagent
  shells to its worktree.
