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

| Abstract action | Codex | Claude Code | Antigravity |
| --- | --- | --- | --- |
| Instruction entry | Reads `AGENTS.md` | `CLAUDE.md` imports `@AGENTS.md` | Reads workspace `AGENTS.md` and active rule files |
| Skill discovery | Reads `.agents/skills` | Generated pointers in `.claude/skills/<name>/SKILL.md` | Discovers workspace `.agents/skills` packages directly |
| Explicit-only skill | `openai.yaml` `policy.allow_implicit_invocation: false` | `disable-model-invocation: true` | None in host discovery; enforce explicit-only policy from the skill body |
| Invoke a skill | `$gewuyou-…` | `/gewuyou-…` | Read the canonical `<skill>/SKILL.md` before executing |
| Start a native subagent | Native subagent tools | Agent tool (background) | `invoke_subagent` (with `define_subagent` for custom roles) |
| Manager-mode worker / reviewer role | Include `references/worker-brief.md` or `reviewer-brief.md` in the prompt | Agent `gewuyou-worker` / `gewuyou-reviewer` (generated) | Define/invoke subagents from `references/worker-brief.md` and `references/reviewer-brief.md` |
| Glance at manager progress | Ask the lead; `board.py show` / `list` | Same, plus the status line from `board.py statusline` | Ask the lead; `board.py show` / `list` |
| Continue a subagent | Native subagent tools | SendMessage | `send_message` using the subagent `conversationId` |
| Receive worker completion | Native completion notification or native wait | Background Agent completion notification | Reactive completion notification delivered automatically on subagent message |
| Monitor a remote task | Background command with a wake transport to its owning session | Monitor tool when available, or a background command | Background `run_command` (`WaitMsBeforeAsync: 500`, `IsDaemon: false`) executing a bounded read-only watcher script, or `schedule` |
| Wake the owning session on a saved event | `codex queue --thread <uuid> --message <event-reference> --resume` on a server owning that session | Monitor output event or native background-task completion | Native background-task completion when the watcher command exits (or `schedule` prompt trigger) |
| Report own worker usage | Worker forwards runtime-delivered usage or samples itself with `scripts/agent_context.py`, as described below | Runtime delivers usage to the lead only: the worker reports `source: runtime-to-lead`; the lead records the completion notification's totals, as described under Claude Code below | None locally sampled; report observed execution scope, edited files and checkpoints |
| Fresh-context worker transfer | `spawn_agent` with `fork_turns="none"`, an unused task name and a checkpoint | New Agent invocation with a checkpoint | New `invoke_subagent` invocation with a checkpoint |
| Conversation identity | Thread id | `session_id` from hook or status-line input | `Conversation ID` from session user metadata |
| Scheduled wake-up | App heartbeat automation | Client scheduling tools | `schedule` (`DurationSeconds` or `CronExpression`) |
| Refresh harness for a new chat | Run `harness.py session start --client codex --session <native-chat-id>` | SessionStart hook calls the same helper with `session_id` | Run `harness.py session start --client antigravity --session <Conversation ID>` |
| Start a new product task | Run `harness.py workspace start` for its explicit target | Same command before analysis | Same command before analysis |
| Query context at session start/resume | Run `harness.py workspace context` | Fresh context subprocess after the chat refresh result | Run `harness.py workspace context` |
| Browser acceptance | Built-in browser | Built-in browser pane or Chrome extension | Built-in `browser` subagent |
| Allocate and recycle task worktrees | Harness workflow and selected member entrypoint | Same harness workflow and member entrypoint | Same harness workflow (`worktree_manager.py`) and member entrypoint |
| Behavior trace for `evaluate_workflows.py grade` | `codex exec --json` | `claude -p --output-format stream-json --verbose` | None (trace grading currently supports Codex and Claude Code CLIs) |

Task isolation follows the selected member's supported worktree entrypoint under
the [task lifecycle's rule order](task-lifecycle.md).
Codex, Claude Code and Antigravity pass the complete name for the current task to
`acquire` under the shared [branch naming rules](../.agents/skills/gewuyou-worktree-manager/SKILL.md#new-task-branch-names).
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

## Completion and wake-up

Shared ownership and event handling follow
[event-driven waiting](task-lifecycle.md#event-driven-waiting). The running client
owns tool availability, scheduling and session continuation. These mappings supply
entrypoints for its native mechanisms. Keep delivery, result consumption and task
completion distinct in the task record.

### Codex

Use native subagent completion notifications for worker results and `wait_agent`
for native waiting. Let the client manage continuation through these tools while
retaining worker identities and the pending board action. Review a delivered result
under its assigned scope and acceptance.

For an external command-backed sentinel, the CLI provides
`codex queue --thread <uuid> --message <event-reference> --resume`.
Use the receiving owner's native UUID and its server/store. Select `--remote`
when the host exposes that connection, and use `--resume` to request resumption.
Follow the command's outcome and the client's session lifecycle, then reconcile
the received event before continuing task actions. Collect and resume workers
through the parent-native subagent tools. Resolve the runnable CLI executable or
launcher for the host when constructing notification argv.
[CLI command reference](https://learn.chatgpt.com/docs/cli/reference#codex-queue)

An asynchronous command hook can deliver context at the next safe point of an
active turn. When the conversation is idle, its output waits for a later user
turn. Use the explicit wake transport for idle continuation.
[Hook delivery](https://learn.chatgpt.com/docs/hooks#how-background-hooks-run)

### Claude Code

The `Monitor` tool runs a command and sends each output line back as an event.
It also supports WebSocket sources. Use it for a task-specific PR/CI watch where
available. Emit material transitions and retain the event/evidence reference.
Monitor expiry produces a notice so the owner can reconcile and rearm a still
needed watch under the runtime's current limits.
[Monitor tool reference](https://code.claude.com/docs/en/tools-reference#monitor-tool)

Background Agent results arrive through a completion notification in a later
turn. A background command started by the main conversation can survive its final
response. Use the native task identity and retained output file for reconciliation,
and account for the client's background-task lifecycle and configured limits.
[Background subagents](https://code.claude.com/docs/en/sub-agents#tools-permissions-and-results-of-background-subagents)
[Background commands](https://code.claude.com/docs/en/tools-reference#background-commands)

### Antigravity

Subagent messages (`invoke_subagent` / `send_message`), background
`run_command` completion (`IsDaemon: false`), and `schedule` notifications
deliver reactive wake-ups automatically when a turn ends.

Remote CI and external systems do not push events into an idle Antigravity
session on their own. Before yielding to wait for remote CI, start a bounded
read-only watcher via `run_command` (`WaitMsBeforeAsync: 500`, `IsDaemon: false`)—or
register a `schedule` check—that probes the exact target PR/head and exits
immediately when any required check fails, all checks succeed, the PR/head is
superseded or closed, or a bounded timeout expires. Exiting triggers native
background-task completion and wakes the owning session without model calls on
unchanged polls. Never end a turn expecting remote CI continuation unless an
active subagent, background watcher command, or `schedule` is already armed.

## Worker context observations

For Codex, a worker first uses any runtime-delivered usage snapshot. At a reporting
milestone that needs a self-sample, the worker runs the read-only helper from the
harness checkout. The lead supplies the worker's immediate native parent thread
ID and exact canonical path from native agent metadata in the dispatch or first
follow-up.

```bash
python3 scripts/agent_context.py --parent-thread <native-parent-id> --agent-path /root/worker
```

It searches metadata headers under `${CODEX_HOME:-~/.codex}/sessions`, then reads
the matching rollout up to its size at open time. `--codex-home <directory>` selects
another local store. If several rollouts match, use `--thread-id <native-worker-id>`
to disambiguate. Identity comes from session metadata, including the nested
`source.subagent.thread_spawn` representation. A failed match stays unknown.

The JSON response contains `last_request_usage`, `cumulative_usage`,
`model_context_window`, `observed_at`, `queried_at`, `age_seconds` and `source`.
`context_estimate.tokens` uses the last request's recorded total and is explicitly
approximate. Input, output, cached and reasoning breakdowns stay available to the
worker for its compact report. Cumulative usage covers repeated requests and
retained history, and can greatly exceed the context window. A compaction marker
invalidates the prior context estimate until another usage observation arrives. Missing fields are
`null`; malformed/partially appended records produce warnings. Status `observed`
means a recorded estimate is available. The timestamp and age describe how old
that sample is, including after a worker stops. Live progress and native status
are queried through the client's own tools.

Local Codex logs are a version-dependent client surface. This helper has synthetic
coverage and local-log observations; clients with remote-only or unavailable
rollouts return unknown. The App Server also exposes `thread/tokenUsage/updated`
with `last`, `total` and `modelContextWindow`, which a connected client can use.
The present adapter reads local logs.

Worker rotation is a supervisor decision with task-specific soft reference values.
The supervisor follows the team-lead's
[handoff procedure](../.agents/skills/gewuyou-team-lead/references/worker-handoff.md)
and records predecessor/successor references in the board's existing `worker`
object. The helper performs observation only.

## Claude Code

- Usage events reach the parent, not the subagent: native `task_progress.usage`
  and the background Agent completion notification carry `total_tokens`,
  `tool_uses` and `duration_ms` for the worker. A worker therefore reports
  `source: runtime-to-lead` with `metrics: null`, and the lead records the
  notification's totals with the worker identity and receipt time.
  [Agent SDK message reference](https://code.claude.com/docs/en/agent-sdk/typescript#sdktaskprogressmessage)
- `CLAUDE.md` contains `@AGENTS.md` and a short mapping section. It adds no rules.
- `python3 scripts/agent_adapters.py sync` renders `.claude/skills/<name>/SKILL.md`
  for every canonical skill. Each file carries `name`, `description` and, for
  explicit-only skills, `disable-model-invocation: true`; its body points to the
  canonical `SKILL.md`, whose links and scripts resolve from the canonical
  directory. Files are tracked, so fresh clones and task worktrees work without
  setup. Files without the generated marker are user-owned and left alone.
- Dispatch with `subagent_type: gewuyou-worker` or `gewuyou-reviewer` and
  `run_in_background: true`. A subagent starts in the lead's directory, so the
  dispatch gives absolute `brief:` and `checkout:` paths and the brief makes every
  command select the checkout. Confirm the checkout is inside the session's
  accessible directories before dispatching.
- Do not use the Agent `isolation: "worktree"` option or EnterWorktree. They create
  worktrees of the session's own repository under `.claude/worktrees/`, outside the
  harness pool, its leases and its cleanup; such leftovers remain external inventory.
- The same command renders `.claude/agents/gewuyou-worker.md` and
  `gewuyou-reviewer.md` around the team-lead briefs: the body reads the brief path
  given in the dispatch. Claude-only limits live there: workers cannot start
  agents and stop at `maxTurns` (the brief asks for a handoff before that); the
  reviewer cannot edit files.
- `python3 scripts/agent_adapters.py setup --vendor claude` merges harness-managed
  keys into the ignored `.claude/settings.local.json`:
  - a SessionStart hook (`startup|resume|clear|compact|fork`) that calls the shared
    harness refresh with the native `session_id`, then starts a fresh context-query
    subprocess. The helper stores the first attempt per client/chat, including
    skipped updates, so later hook events reuse it. The hook timeout is derived
    from the 30-second refresh deadline, the 25-second context query and a startup
    margin (`hook_timeout()`), so it changes with them. A new chat
    identity gets its own attempt. Missing identity produces a visible local-only
    result. The hook skips refresh only when the payload carries plan
    permission mode or delegated-agent identity; Claude Code 2.1.334's observed
    SessionStart input carries neither, so a plan-mode session still runs the
    refresh, which only fast-forwards a clean primary on its default branch.
    Plan-only and explicit read-only limits then govern the agent's later
    actions; the hook runs before those prompts are available.
    The hook requests `reloadSkills` so updated discovery files are re-scanned,
    and tells the agent to read current `AGENTS.md` and loaded canonical skills.
    For a session bound to a manager board, context uses that board's product
    workspace; a `harness` board skips the product query because the refresh
    above is its baseline; other sessions get the local default;
  - `permissions.additionalDirectories` for existing adapter and member checkouts
    from `.local/targets.toml`. `setup` adds any missing active workspace
    directories while preserving user-added entries; `harness.py workspace remove --apply`
    automatically prunes directories owned exclusively by the removed workspace;
  - a `statusLine` running `board.py statusline` (model, folder and, for a session
    bound to a manager board, `board@product` and running/review/blocked/decision/done counts), unless
    another status line is already configured. It reads Git metadata files instead
    of starting Git and shows `主管[?]` when board state is unreadable. The hook also
    appends the bound board's summary, so a lead re-grounds itself after compaction.
    `/clear` issues a new `session_id`; an unbound chat after `/clear` gets the open
    Claude-led boards and the `bind --takeover` step instead.
  Other keys and hooks are preserved, and rerunning replaces only the managed hook.
  Use `--dry-run` to preview. Run it from the checkout where sessions start.
- Harness updates do not rewrite this ignored file, so it can fall behind the code.
  `agent_adapters.py check --local`, `workspace doctor` (`CLAUDE_SETUP_STALE`) and
  the SessionStart context report a managed hook or status line that differs from
  current setup, missing active workspace directories in `permissions.additionalDirectories`,
  or a hook interpreter that no longer exists. Rerun setup to repair.
  Injected refresh, context and board text is bounded without leaving cut JSON;
  truncated parts name the command that prints them in full.

## Session refresh identity

Codex supplies its native thread identity through session context or
`CODEX_THREAD_ID` / `CODEX_SESSION_ID`; use that value in the shared session
command. Claude supplies `session_id` in the hook payload. Antigravity supplies
its `Conversation ID` in session user metadata. The durable receipt
records the check time, actual before/after SHA, outcome and reason. Operational
refresh failures preserve local state and allow work to continue. Explicit
`session start --retry` requests another attempt. Harness self-maintenance uses
this receipt; each new product task retains its separate `workspace start`
requirement. Plan-only/read-only agent actions query context and report pending
refresh. Workers inherit their owning chat's receipt.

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
