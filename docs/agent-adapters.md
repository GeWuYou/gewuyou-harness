# Agent client adapters

The harness keeps one vendor-neutral source of rules and skills. Each agent client
gets a thin adapter that makes those sources discoverable and maps abstract actions
to the client's own tools. Adapters never copy rules or skill bodies, and they do
not grant authority: AGENTS.md and the selected repository still decide what an
agent may do.

## Canonical sources

| Source | Content | Owner |
| --- | --- | --- |
| `AGENTS.md` | Contributor and agent rules | Harness maintainers |
| `.agents/skills/<name>/SKILL.md` | Open Agent Skills format: `name`, `description`, body, `references/`, `scripts/` | Each skill |
| `.agents/skills/<name>/agents/openai.yaml` | Menu text and invocation policy (`policy.allow_implicit_invocation`) | Each skill |
| `scripts/platform_support.py` | Operating-system differences | Harness maintainers |

Skill frontmatter stays within the keys skill-creator's `quick_validate.py` accepts.
Client-specific frontmatter belongs only in generated adapter output.

## Adapter contract

An adapter for a client supplies, where the client needs it:

1. **Instruction entry**: how the client loads `AGENTS.md`.
2. **Skill discovery**: where the client looks for skills, rendered from the
   canonical packages with discovery metadata only.
3. **Invocation policy**: the client field equivalent to
   `allow_implicit_invocation: false`.
4. **Runtime mapping**: the client's tools for the abstract actions below.
5. **Machine-local setup**: hooks or settings with machine paths, written only to
   ignored files.

Rendered, tracked output must be deterministic. `scripts/agent_adapters.py check`
(part of `scripts/check.py`) reports missing, stale and orphaned files with the fix
command, so adapter drift is caught mechanically instead of by review.

## Action mapping

| Abstract action | Codex | Claude Code |
| --- | --- | --- |
| Instruction entry | Reads `AGENTS.md` | `CLAUDE.md` imports `@AGENTS.md` |
| Skill discovery | Reads `.agents/skills` | Generated pointers in `.claude/skills/<name>/SKILL.md` |
| Explicit-only skill | `openai.yaml` `policy.allow_implicit_invocation: false` | `disable-model-invocation: true` |
| Invoke a skill | `$gewuyou-…` | `/gewuyou-…` |
| Start a native subagent | Native subagent tools | Agent tool (background) |
| Manager-mode worker / reviewer role | Include `references/worker-brief.md` or `reviewer-brief.md` in the prompt | Agent `gewuyou-worker` / `gewuyou-reviewer` (generated) |
| Glance at manager progress | Ask the lead; `board.py show` / `list` | Same, plus the status line from `board.py statusline` |
| Continue a subagent | Native subagent tools | SendMessage |
| Conversation identity | Thread id | `session_id` from hook or status-line input |
| Scheduled wake-up | App heartbeat automation | CronCreate or ScheduleWakeup (session-scoped; queue use unverified) |
| Start a new task | Run `harness.py workspace start` for its explicit target | Same command before analysis |
| Query context at session start/resume | Run `harness.py workspace context` | Read-only SessionStart hook |
| Browser acceptance | Built-in browser | Built-in browser pane or Chrome extension |
| Allocate and recycle task worktrees | Harness workflow and selected member entrypoint | Same harness workflow and member entrypoint |
| Behavior trace for `evaluate_workflows.py grade` | `codex exec --json` | `claude -p --output-format stream-json --verbose` |

Task isolation follows the selected member's supported worktree entrypoint under
the [task lifecycle's rule order](task-lifecycle.md).
Keep the session at a stable checkout and supply the selected task checkout to
commands and workers. Allocation, leases, cleanup and completion belong to the
harness workflow. Client worktree UI and attachments can display results. They
are optional to that lifecycle. A host that restricts commands or forces a
different worktree mechanism must report the conflicting host instruction and
the remaining capability needed to execute this workflow.

Run Git, Python and locks in the repository's native execution environment. A
Windows client operating on a WSL-owned repository invokes the harness through
that WSL distribution. A native Windows repository uses native commands. Avoid
mixing Windows drive paths and Linux Git registrations in one pool.

## Claude Code

- `CLAUDE.md` contains `@AGENTS.md` and a short mapping section. It adds no rules.
- `python3 scripts/agent_adapters.py sync` renders `.claude/skills/<name>/SKILL.md`
  for every canonical skill. Each file carries `name`, `description` and, for
  explicit-only skills, `disable-model-invocation: true`; its body points to the
  canonical `SKILL.md`, whose links and scripts resolve from the canonical
  directory. Files are tracked, so fresh clones and task worktrees work without
  setup. Files without the generated marker are user-owned and left alone.
- Supply the harness-selected checkout to each worker. Confirm that its command
  tools can access that directory before dispatching. Client isolation options
  must preserve the selected repository and the harness lifecycle.
- The same command renders `.claude/agents/gewuyou-worker.md` and
  `gewuyou-reviewer.md` around the team-lead briefs. Claude-only limits live
  there: workers cannot start agents and stop at `maxTurns`; the reviewer cannot
  edit files.
- `python3 scripts/agent_adapters.py setup --vendor claude` merges harness-managed
  keys into the ignored `.claude/settings.local.json`:
  - a SessionStart hook (`startup|resume|clear|compact`) that injects the session
    id, the harness interpreter and compact workspace context, so the documented
    task identity survives resumption and compaction. The hook reminds the agent
    to run `workspace start` at each new task; it performs a context query on all
    hook events. Planning/read-only limits require reporting pending synchronization.
    For a session bound
    to a manager board the context is that board's product workspace; other
    sessions get the local default;
  - `permissions.additionalDirectories` for existing adapter and member checkouts
    from `.local/targets.toml`. Entries are only added; remove stale ones by hand;
  - a `statusLine` running `board.py statusline` (model, folder and, for a session
    bound to a manager board, `board@product` and running/review/blocked/decision/done counts), unless
    another status line is already configured. The hook also appends the bound
    board's summary, so a lead re-grounds itself after compaction.
  Other keys and hooks are preserved, and rerunning replaces only the managed hook.
  Use `--dry-run` to preview. Run it from the checkout where sessions start.

## Adding a client

1. Map each row of the action table to the client's mechanism, or state that the
   client has none and which documented fallback applies.
2. If the client cannot read `.agents/skills`, add a renderer to `RENDERERS` in
   `scripts/agent_adapters.py` that writes discovery metadata and a pointer to the
   canonical body. Do not change canonical skills for one client.
3. Add machine-local setup only for paths and hooks that cannot be tracked.
4. Add a column above and tests in `scripts/test_agent_adapters.py`.

## Platform conventions

`scripts/platform_support.py` hides operating-system differences for Linux, WSL,
macOS and native Windows:

- Locks: `file_lock(path, shared=False, blocking=True)`; contention without
  blocking raises `BlockingIOError`.
- Atomic writes: `replace_file` retries while a Windows reader holds the target.
- Text: entry scripts call `utf8_entry()`, which re-runs once with `-X utf8` when
  the locale is not UTF-8. Member command environments are not changed.
  Harness-owned Python children use `PYTHON` (`sys.executable -X utf8`).
- Files written into a repository use UTF-8 and LF line endings.
- `python3` means the harness Python. When `python3_usable()` is false (for example
  the Windows Store placeholder), `workspace doctor` reports `HARNESS_PYTHON` with
  the working interpreter.

## References

- [Agent Skills specification](https://agentskills.io/specification): portable `SKILL.md` format and progressive disclosure.
- [Claude Code skills](https://code.claude.com/docs/en/skills): `.claude/skills` discovery and frontmatter such as `disable-model-invocation`.
- [Claude Code memory](https://code.claude.com/docs/en/memory): `CLAUDE.md` imports.
- [Claude Code hooks](https://code.claude.com/docs/en/hooks): SessionStart input and `additionalContext` output.
- [OpenAI skill documentation](https://learn.chatgpt.com/docs/build-skills): skill metadata and `agents/openai.yaml` interface configuration.
