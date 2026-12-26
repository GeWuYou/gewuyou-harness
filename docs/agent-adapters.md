# Agent client adapters

> Runtime client mapping — load on demand for client tool names, wake-up transports and worker usage reporting.
>
> Tasks need only [Action mapping](#action-mapping) and your client's part of
> [Completion and wake-up](#completion-and-wake-up). The other sections cover adapter
> design, setup and Codex usage sampling.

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
| Start a native subagent | Native subagent tools | Agent tool (background) | `invoke_subagent` (with `define_subagent` for custom roles); opt-in `swarm` backend for `gewuyou-team-lead` after user confirmation (see [Antigravity Swarm execution backend](#opt-in-swarm-execution-backend-gewuyou-team-lead)) |
| Manager-mode worker / reviewer role | Include `references/worker-brief.md` or `reviewer-brief.md` in the prompt | Agent `gewuyou-worker` / `gewuyou-reviewer` (generated) | Default: define/invoke subagents from `references/worker-brief.md` and `references/reviewer-brief.md`; Swarm backend: `swarm(action="add", workspace="inherit")` named workers and `@verifier` with self-contained briefs |
| Glance at manager progress | Ask the lead; `board.py show` / `list` | Same, plus the status line from `board.py statusline` | Ask the lead; `board.py show` / `list` (plus Swarm UI pane or CLI `/swarm board` / `Alt+S` when Swarm backend is active) |
| Continue a subagent | Native subagent tools | SendMessage | `send_message` using the subagent `conversationId` (or `@<roster>` mention on the Swarm board when Swarm backend is active) |
| Receive worker completion | Native completion notification or native wait | Background Agent completion notification | Reactive completion notification delivered automatically on subagent message |
| Monitor a remote task | Background command with a wake transport to its owning session | Monitor tool when available, or a background command | Background `run_command` (`WaitMsBeforeAsync: 500`, `IsDaemon: false`) executing a bounded read-only watcher script, or `schedule` |
| Wake the owning session on a saved event | `codex queue --thread <uuid> --message <event-reference> --resume` on a server owning that session | Monitor output event or native background-task completion | Native background-task completion when the watcher command exits (or `schedule` prompt trigger) |
| Report own worker usage | Worker forwards runtime-delivered usage or samples itself with `scripts/agent_context.py`, as described below | Runtime delivers usage to the lead only: the worker reports `source: runtime-to-lead`; the lead records the completion notification's totals, as described under Claude Code below | None locally sampled; report observed execution scope, edited files and checkpoints |
| Fresh-context worker transfer | `spawn_agent` with `fork_turns="none"`, an unused task name and a checkpoint | New Agent invocation with a checkpoint | New `invoke_subagent` invocation with a checkpoint (or `swarm(action="add", workspace="inherit")` successor with a checkpoint after confirming predecessor stop, then `swarm(action="kill")` predecessor) |
| Conversation identity | Thread id | `session_id` from hook or status-line input | `Conversation ID` from session user metadata |
| Scheduled wake-up | App heartbeat automation | Client scheduling tools | `schedule` (`DurationSeconds` or `CronExpression`) |
| Refresh harness for a new chat | Run `harness.py session start --client codex --session <native-chat-id>` | SessionStart hook calls the same helper with `session_id` | Run `harness.py session start --client antigravity --session <Conversation ID>` |
| Start a new product task | Run `harness.py workspace start` for its explicit target | Same command before analysis | Same command before analysis |
| Query context at session start/resume | Run `harness.py workspace context` | Fresh context subprocess after the chat refresh result | Run `harness.py workspace context` |
| Browser acceptance | Built-in browser | Built-in browser pane or Chrome extension | Built-in `browser` subagent |
| Allocate and recycle task worktrees | Harness workflow and selected member entrypoint | Same harness workflow and member entrypoint | Same harness workflow (`worktree_manager.py`) and member entrypoint |
| Write default delivery report file | Write `<task-or-session>/evidence/report.md` and link it in the final reply (skip when `reporting.enabled` is `false` or user opts out) | Write `<task-or-session>/evidence/report.md` and link it in the final reply (skip when `reporting.enabled` is `false` or user opts out) | Single-sink native artifact in `<Artifact Directory>` following `docs/reporting.md` (`walkthrough.md` for the task; `walkthrough-<topic>.md` for a subsequent independent task in the same chat) without duplicating `evidence/report.md`; copy embedded paired screenshots from `evidence/` into `<Artifact Directory>`; fall back to `evidence/report.md` only if no artifact directory is available (skip on light path, user opt-out, or `reporting.enabled = false`) |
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

#### Native delivery report artifact

Antigravity presents user-facing Markdown artifacts natively in its Artifacts
side panel, mobile viewer and CLI. To avoid double-writing and report drift:

1. **Single-sink & content standard**: For substantive completed tasks outside
   the light path when `reporting.enabled` is `true` and the user has not opted
   out, write only a user-facing native artifact (`UserFacing: true`,
   `RequestFeedback: false`) following [reporting](reporting.md) (`结论`, `之前`,
   `改动`, `之后`, `验证`, `遗留`, strict status-word separation, same-probe
   baseline comparisons and paired screenshot tables). Do **not** also write
   `<task-or-session>/evidence/report.md`.
2. **Naming & same-conversation multi-task safety**: Write
   `<Artifact Directory>/walkthrough.md` for the task and update it in place on
   follow-ups or revisions to that same task. When the same conversation
   delivers another independent task, write
   `<Artifact Directory>/walkthrough-<topic>.md` (short kebab-case topic) so
   earlier task reports are not silently overwritten.
3. **Raw evidence separation & image embedding**: Keep raw captures, original
   before/after PNGs, benchmark JSONs, logs and `uploads.json` in
   `<task-or-session>/evidence/` (preserving worktree-release retention, worker
   sharing and `scripts/evidence.py` PR uploads). Copy only the final paired
   images embedded in the report into `<Artifact Directory>/` and embed them
   using their absolute path inside `<Artifact Directory>`, as required by
   Antigravity's artifact viewer.
4. **Chat reply deduplication**: After writing or updating the report artifact,
   do not repeat the full report in the chat reply; provide a one-line
   conclusion/status, link the artifact, and highlight only open questions,
   risks or decisions requiring user input.
5. **Manager-mode boards (`board.py report`)**: Keep running
   `board.py report <board> <R>` so `.local/boards/<board>/reports/<R>.md` and
   `board.json` remain deterministic and cross-client resumable; present the
   rendered report to the user via a native artifact (`walkthrough.md` or
   `walkthrough-<R>.md` for multi-requirement boards, copying paired comparison
   images to `<Artifact Directory>/` with absolute paths) without creating a
   third `evidence/report.md`.
6. **Skip conditions & fallback**: Light-path tasks, pure
   questions/read-only/plan-only turns, explicit user opt-out and adapter
   `[reporting] enabled = false` skip automatic delivery report artifacts
   (explicit user report requests or `/plan` workflows still apply). Fall back
   to `<task-or-session>/evidence/report.md` only when no `<Artifact Directory>`
   is available in the runtime.

#### Opt-in Swarm execution backend (gewuyou-team-lead)

Antigravity's `/swarm` (`swarm` tool) is an **optional execution and communication
transport** under `gewuyou-team-lead`, not a replacement for the harness control
plane. `scripts/board.py`, `worktree_manager.py`, member `AGENTS.md` rules, and
the harness commit/push/PR/merge/release/end-check helpers remain the sole
authority. Antigravity's `/teamwork` (paid-only, Phase 1 scoping interview,
dedicated `~/teamwork_projects/{PROJECT_NAME}` directory) is not an adapter target
for multi-repo harness worktree delivery.

##### Eligibility and user confirmation gate

- **Hard redline**: Never call `swarm` (`add`, `title`, `status`, `models`,
  `model`, `kill`) before explicit user confirmation, unless the user already
  invoked `/swarm`, explicitly requested Swarm mode, or this conversation already
  has an active swarm.
- **Eligibility**: Propose Swarm once only when all of the following hold:
  1. Running on Antigravity and the `swarm` tool is available in this session.
  2. The task has entered `gewuyou-team-lead` manager mode (never on the light path).
  3. The planned task graph has `>= 2` independent parallel tasks, or `>= 1`
     implementation task plus independent `@verifier` / cross-model review where
     shared-board visibility or per-role model pinning adds real value.
  4. No single-agent, no-delegation, read-only, plan-only or quota-conservative
     limit applies.
  5. `board.py` does not already record a `lead.backend` decision for this board.
- **Confirmation contract**: Ask the user once (using `ask_question` or clear
  plain-text options) contrasting:
  - **Opt-in Swarm backend (`antigravity-swarm`)**: live Swarm UI (Board / Members
    / Graph and CLI `/swarm board` / `Alt+S`), shared `@mention` board, zero-token
    `waiting` sleep, per-role model pinning and `swarm(action="model")`
    hot-switching; tradeoffs: Preview feature, faster quota burn (each worker is a
    full agent), and bare workers lack auto-mounted MCP/rules (compensated via the
    self-contained brief below).
  - **Default native subagent fallback (`subagent`)**: `invoke_subagent` +
    `send_message`; stable, lower quota burn, inherits parent session config,
    rules and MCP tools.
- **Authorization and fallback**:
  - **Approved (or existing `/swarm` session)**: Run
    `python3 scripts/board.py bind <board> --vendor antigravity --session <Conversation ID> --backend antigravity-swarm`.
    Reached from `.agents/skills/gewuyou-team-lead/SKILL.md`, this adapter section
    explicitly instructs the coordinator to use the `swarm` tool (`title`, `add`,
    `status`, `model`, `kill`) under the six invariants below.
  - **Declined or unavailable**: Run
    `python3 scripts/board.py bind <board> --vendor antigravity --session <Conversation ID> --backend subagent`
    and continue seamlessly with `invoke_subagent` + `send_message` without
    calling `swarm`.

##### Six hard adapter invariants

1. **Workspace isolation (`workspace: "inherit"` only)**: Always pass
   `workspace: "inherit"` in `swarm(action="add")`. Never pass
   `workspace: "share"` or `workspace: "branch"`: they clone or share the
   Antigravity conversation's own workspace (typically `gewuyou-harness`) outside
   `worktree_manager.py` leases and `PREVIEW_TASK_ID` teardown, and
   `swarm(action="kill")` deletes them permanently. Acquire numbered member or
   `--harness` slots through `worktree_manager.py` as usual and supply each
   worker's absolute `checkout`, `branch`, `lease` and `local_space` paths in its
   brief.
2. **Dual-board authority**: `board.py` (`.local/boards/<id>/board.json`) is the
   sole durable source of truth (requirements, acceptance, `owned_scope` /
   `scope_conflicts`, `depends_on`, `max_parallel`, `correction_budget`, leases,
   PRs and before/after reports). The Swarm message board is the live runtime
   communication and UI bus only. Only `@coordinator` writes `board.py`, syncing
   every material transition (`running`, `review`, `correcting`, `blocked`,
   `accepted`, `publishing`, `done`). Store task `worker` metadata as
   `{"agent_id": "swarm:<roster>", "backend": "antigravity-swarm", "roster": "<roster>", "model": "<model>"}`.
3. **Self-contained bare-worker brief**: Antigravity does not mount MCP servers,
   workspace rules or `SessionStart` hooks into Swarm workers. Every
   `swarm(action="add")` brief must supply all authoritative paths and fallbacks
   inline using the template below.
4. **No worker sub-delegation**: Briefs must explicitly forbid workers and
   verifiers from calling `swarm(action="add"|"kill"|"model")` so
   `policy.max_parallel`, exclusive `owned_scope` and worktree lease ownership
   stay strictly under `@coordinator`.
5. **Coordinator-gated `@verifier` and `correction_budget`**: `@verifier`
   (read-only, `workspace: "inherit"`, optionally pinned to an independent model)
   reviews against `owned_scope` and acceptance `how`, then posts its fixed-format
   verdict mentioning `@coordinator` (never initiating uncounted worker-to-verifier
   fix loops). `@coordinator` advances `board.py move <board> <task> correcting`
   (enforcing `policy.correction_budget = 2`) before waking the same `@worker`
   (correction #1), spawning a fresh `@worker-r2` via
   [worker handoff](../.agents/skills/gewuyou-team-lead/references/worker-handoff.md)
   (correction #2), or moving the task to `blocked` with a user decision.
6. **Lifecycle, quota hot-switch, `@monitor` and remote CI**:
   - Leave finished, clean-checkout workers `waiting` (0 tokens) while their PR/CI
     is still active so CI failures can wake the same worker via `@<roster>`. Call
     `swarm(action="kill")` only after `release` (or after verifying predecessor
     stop and checkpoint handoff during replacement).
   - If a worker pauses on quota exhaustion, switch its model in place with
     `swarm(action="model")` to a user-approved alternative retaining context, or
     follow `worker-handoff.md` to fall back to `invoke_subagent` without losing
     checkout progress.
   - Follow Antigravity's `swarm_pane` skill only after Swarm is active so the
     Swarm UI stays synchronized. If `@monitor` (`swarm_monitor`) is used during
     active parallel implementation, `kill` it before `@coordinator` yields to
     remote-CI waiting (`merge_pr.py --wait-merge-queue` / `task_watch.py`) so it
     does not fire falsely on remote waits.

##### Self-contained Swarm brief templates

Use this template for `swarm(action="add", workspace="inherit", name="<roster>", brief=...)`
for implementation workers (and adapt `role` / `brief` to `gewuyou-reviewer` and
`reviewer-brief.md` for read-only `@verifier` agents):

```text
role: gewuyou-worker | gewuyou-reviewer
brief: <abs path to worker-brief.md or reviewer-brief.md> (MUST read first)
repo_rules: <abs path to member AGENTS.md and relevant nested rules> (MUST read before editing)
harness_root: <abs path>  harness_python: <python3 or HARNESS_PYTHON>  workspace: <product|harness>
checkout: <abs task worktree path>  branch: <branch>  lease: <lease_id>  preview_task_id: <lease_id>
local_space: evidence=<abs evidence dir>  scratch=<abs scratch dir>
startup: <session receipt path>; baseline <task base SHA>; product receipt <path|none>
task: <board/task id>  objective: <one outcome>
owned_scope: <paths>  forbidden_scope: <paths>
acceptance: <items>  validation: <commands>  contracts: <values>
swarm_guardrails:
  - Do NOT call swarm(add|kill|model); do not spawn sub-helpers.
  - Do NOT edit board.json, push branches, open PRs, merge or release worktrees.
  - MCP servers, workspace rules and SessionStart hooks are not auto-mounted here;
    use parallel read_file and shell commands with explicit absolute paths (or
    `agy-fast-mcp --cli` if available on PATH).
  - On completion, blocker, scope need or handoff, post the fixed 15-line worker
    (or reviewer) report on the board mentioning @coordinator only.
```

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

## Harness Python on Windows

`python3` in harness commands means the harness Python. When `python3` cannot run
Python 3 (for example the Windows Store placeholder), `workspace doctor` reports
`HARNESS_PYTHON` with the working interpreter to substitute. Harness entry scripts
run in UTF-8 mode and write repository files using UTF-8 with LF line endings.
