# Harness architecture

> Harness-maintainer architecture map. Read only when modifying this harness repository itself; skip during product tasks.

The harness resolves identity and provides personal workflow tools. Adapters map
public member commands. Members own implementation, engineering rules, runtime
lifecycle and validation. Invocation flows from skill → harness bridge → member
entrypoint; members never call back into this harness.

| Boundary | Authority | Feedback |
| --- | --- | --- |
| Once-per-chat harness refresh | `scripts/session_start.py` | durable canonical-local receipt and exact check-time SHA |
| Task-scoped `.local/` space, soft disk warning and clean/reset tiers | `scripts/local_space.py` (`harness.py local`) | dry-run report; release keeps evidence and removes scratch; soft warning above threshold |
| Workspace identity, onboarding, defaults, bootstrap, removal and global cockpit | `scripts/workspace.py`, `scripts/targets_toml.py`, `scripts/task_start.py`, `scripts/workspace_onboarding.py`, `scripts/workspace_bootstrap.py`, `scripts/workspace_remove.py`, `scripts/harness_status.py`, `scripts/harness.py` | synchronized start receipt, context, dry-run removal/bootstrap plans, adapter status, global status and read-only doctor |
| Personal workflow decisions | repo-scoped `.agents/skills` | observed actions and scoped helper results |
| Agent client discovery and tool mapping | `scripts/agent_adapters.py`, [agent adapters](../agent-adapters.md) | adapter drift check |
| Composition and operational mappings | adapter `workspace.toml` | manifest validation |
| Product behavior, preview and test selection | member repository | member-owned commands and CI |

Capability effects describe commands; they are not authorization or a sandbox.
Product variation is a generic parameter or a member responsibility. Runtime
state belongs in ignored local directories; credentials never enter reports.
Adapters can live in the primary checkout's ignored `.harness-adapter/<workspace>/`
collection. Users choose one private collection repository, independent adapter
repositories or local directories under the same manifest contract. Explicit local
bindings also support adapters stored elsewhere. See [adapter storage](adapters.md#storage-and-maintenance).

## Platform adapter

[`scripts/platform_support.py`](../../scripts/platform_support.py) owns operating-system
differences: advisory file locks (POSIX `flock`, Windows `LockFileEx`), atomic
replacement while readers hold a file, UTF-8 text mode for entry scripts and the
`python3` availability probe. Other helpers import it instead of `fcntl` or
platform checks, so Linux, WSL, macOS and native Windows share one behavior.
Files a helper writes into a repository use UTF-8 and LF line endings.

- Locks: `file_lock(path, shared=False, blocking=True)`; contention without
  blocking raises `BlockingIOError`.
- Atomic writes: `replace_file` retries while a Windows reader holds the target.
- Text: entry scripts call `utf8_entry()`, which re-runs once with `-X utf8` when
  the locale is not UTF-8. Member command environments are not changed.
  Harness-owned Python children use `PYTHON` (`sys.executable -X utf8`).
- `python3_usable()` probes whether `python3` runs Python 3; when false (for example
  the Windows Store placeholder), `workspace doctor` reports `HARNESS_PYTHON`.

## Adding a client adapter

1. Map each row of the action table in [agent adapters](../agent-adapters.md) to the
   client's mechanism, or state that the client has none and which documented fallback applies.
2. If the client cannot read `.agents/skills`, add a renderer to `RENDERERS` in
   `scripts/agent_adapters.py` that writes discovery metadata and a pointer to the
   canonical body. Do not change canonical skills for one client.
3. Add machine-local setup only for paths and hooks that cannot be tracked.
4. Add a column in [agent adapters](../agent-adapters.md) and tests in `scripts/test_agent_adapters.py`.

## Repository hosting

[`scripts/hosting.py`](../../scripts/hosting.py) resolves hosting identity and exposes
Gitea/GitHub/GitLab operations to publication, merge, task lifecycle, queue and CI diagnosis.
Provider implementations own endpoint, pagination and payload differences; callers
own authorization, delivery policy and resource lifecycle. See [hosting](../hosting.md).
Worktree acquisition performs Git fetch and local allocation only.

To add a hosting provider, implement and register its adapter in `PROVIDERS` inside
`scripts/hosting.py`, declare its workflow directory and any supported repair strategy,
exercise the shared contract tests, and update [hosting](../hosting.md). Add a repair
strategy only when the new platform needs distinct local transformations.

## Delivery coordination

The harness worktree workflow owns task isolation, leases, integration proof,
resource cleanup and completion receipts across clients. Product commands use
their declared bridge; explicit self-maintenance uses the same numbered manager
with `--harness` and namespace `harness`. Both resolve the canonical primary root
from Git metadata and run in the repository's native environment. Client worktree
UI is optional presentation. Existing external worktrees retain their ownership.

[Event-driven waiting](../task-lifecycle.md#event-driven-waiting) retains the
owning session while native worker and remote CI events resume its work.
`scripts/task_watch.py` provides a bounded command-backed monitor with exact target
identity, durable terminal results and receiver acknowledgement. Repository and
client mappings supply observation and notification commands. Existing board,
lease, publication, merge and release authorities remain responsible for actions.

The optional [delivery queue](../delivery-queue.md) stores local opt-in state in
`.local`, with one coordinator heartbeat and original task ownership.
`scripts/delivery_queue.py` owns admission/CAS/action receipts, while existing
publication, merge and member lifecycle helpers remain authoritative. It performs
no remote writes, never imports product exceptions, and does not change adapter
or task schema defaults. Native messaging/automation tools remain agent actions.
An explicitly authorized missing-owner fallback delegates the admitted task to one
native worker while an existing conversation retains queue ownership. Worker
checkpoints stay local; the existing queue and member lifecycle proofs determine
admission and completion.

## Manager mode

The [team-lead skill](../../.agents/skills/gewuyou-team-lead/SKILL.md), selected under
AGENTS.md's execution rule or explicitly by the user, lets one session lead a
direction. [`scripts/board.py`](../../scripts/board.py) stores its board in
the shared `.local/boards/`: requirements with acceptance and before/after
evidence, tasks with exclusive scopes, dependencies and worker references, open
decisions and an event log. It validates state transitions, the parallel limit and
the correction budget, supports explicit closure and archival (`board.py close` / `archive`),
and renders the progress summary, report, status line and session brief. It references leases, branches and PRs; the worktree manager,
publication and merge helpers stay authoritative for them. Only the lead writes it.
Workers own every new source change, including integration and CI repairs.
The lead owns technical judgment, independent review, acceptance, conflict-free
Git integration, publication and lifecycle. Changes made before entering manager
mode retain their provenance and receive independent review.
Each board fixes one product workspace. Its lead passes that workspace explicitly
and the session-start context follows it, so one harness serves several products
concurrently without changing the local default. Client adapters in
[agent adapters](../agent-adapters.md) may also map an opt-in multi-agent
execution backend (such as Antigravity Swarm) behind explicit user confirmation
and automatic fallback to default native subagents; `board.py bind --backend`
optionally records the session's choice in `lead.backend` while preserving
schema 1 and harness control-plane authority.

[`scripts/agent_context.py`](../../scripts/agent_context.py) reads a Codex worker's local
rollout usage by native parent identity and canonical agent path. Observations
include source, sample age and an approximate prior-request context size. The
team-lead skill owns continuity decisions and safe checkpoint transfer between
exclusive writers; the existing board `worker` object retains handoff history.

## Maintenance map

- [Task lifecycle](../task-lifecycle.md): autonomous acceptance, delivery and resource release.
- [Adapter contract](adapters.md): binding and capability changes.
- [Reporting](../reporting.md): report order, default single-sink delivery reports (client native artifact or `evidence/report.md`) with adapter opt-out (`[reporting] enabled = false`), paired screenshots and evidence publication (`scripts/evidence.py`).
- [Agent client adapters](../agent-adapters.md): Codex/Claude Code/Antigravity discovery, action mapping and platform conventions.
- [Skill authoring](skill-authoring.md) & [skill sources](skill-sources.md): skill maintenance and upstream source drift.
- [Workflow evaluation](workflow-evaluation.md): representative cases, measurements and offline trace grading.
- [Evolution roadmap](roadmap.md): non-normative multi-stage direction for future maintenance.
- [Contributor instructions](../../AGENTS.md): phase, reading and publication boundaries.

Preserve schema 1, existing command defaults, marker namespaces and leases.
Prefer small independent changes over an orchestration framework. Add a rule
only for a demonstrated failure or explicit acceptance scenario.

## External design references

Non-normative background specs informing harness design (not runtime rules):

- [Agent Skills specification](https://agentskills.io/specification)
- [Claude Code skills](https://code.claude.com/docs/en/skills), [memory](https://code.claude.com/docs/en/memory) and [hooks](https://code.claude.com/docs/en/hooks)
- [OpenAI skill documentation](https://learn.chatgpt.com/docs/build-skills) and [Harness Engineering](https://openai.com/index/harness-engineering/)
- [GitHub merge queue admission](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue) and [AWS idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
