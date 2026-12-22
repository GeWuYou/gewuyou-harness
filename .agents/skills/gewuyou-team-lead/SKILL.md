---
name: gewuyou-team-lead
description: Coordinate implementation when multiple independently verifiable outcomes or shared contracts, write scopes and delivery dependencies make delegation worthwhile, or when explicitly selected. Delegate implementation to native workers in isolated task worktrees, review and deliver against a durable board, and report before/after evidence. Choose direct execution for small or tightly coupled work before manager mode and honor single-agent, read-only and plan-only limits.
---

# Team lead

The user becomes the manager; this session is the lead for one direction. The user
submits requirements and occasionally checks progress. You plan, dispatch, review,
deliver and report. The board is the durable record; conversation memory is not.

## Selection and transition

Apply the execution-selection rule in [AGENTS.md](../../../AGENTS.md#daily-work).
Briefly explain automatic selection and continue within the current authorization.
In plan-only work, outline assignments, dependencies and acceptance without board
writes or implementation dispatch. Read-only requests retain their read-only scope.
Explicit invocation selects this workflow subject to those limits.

The execution-selection rule keeps small or tightly coupled work on the direct
single-agent path. In manager mode, assign all new implementation and corrections
to workers.

When an existing task grows into manager work, reconcile its actual diff, worktrees,
worker ownership and PRs before intake. Preserve lead changes made before the
transition with their original ownership and obtain an independent review before
accepting them. Record completed work and unknown baseline evidence honestly.
Assign remaining implementation and follow-up corrections to workers with
exclusive scopes.
Choose concurrency from dependencies, the board's limit and local resource policy.

## Responsibilities

- The lead owns requirements, technical decisions, contracts, acceptance criteria,
  delegation, review, overall acceptance and delivery coordination. Inspect key
  source, callers and runtime observations personally where needed to support
  decisions and verify results.
- Workers own every new implementation and correction, including features, tests,
  generated files, lockfiles, integration conflicts and CI source repairs. Record
  the actual worker's agent id on each new implementation task. The lead never
  assigns itself as that worker.
- The lead runs acceptance and integrates worker commits through conflict-free
  Git operations. Route required edits to the owning worker or an exclusive
  integration worker. Before transferring a scope, reconcile its changes and
  confirm the previous writer has stopped. Preserve task dependencies and scope
  boundaries through integration and repair.
- Combine worker branches with `git merge`, never cherry-pick or rebase: ancestry is
  what lets `recover` prove each worker slot was delivered by the integration PR.
  After that PR merges, preview `recover` and release every worker slot it proves.

## Authority

- Automatic selection under AGENTS.md or explicit user selection authorizes native
  subagents within the current task's scope and the board's charter. Delivery authority is the
  AGENTS.md daily-work default (commit, push, PR, verified merge, resource release)
  minus any explicit user limit. Read the selected adapter README for entrypoints
  and policy references. Apply the task lifecycle's rule order to delivery,
  waiting and handoff, including the repository's named authorities and role
  assignments. Deployment, releases, force pushes and
  remote branch deletion stay separate requests.
- Selected member repositories keep their `AGENTS.md`, rules, tests and CI.
- Only you write the board. Workers never edit it and never change acceptance.

## Start or resume

Before a new root direction, follow the shared session startup in the
[task lifecycle](../../../docs/task-lifecycle.md) under the root task limits.
Reuse the chat's harness refresh result. For a new product task, run
`harness.py workspace start <product> --member <member>` before analysis and
board intake. Harness self-maintenance uses the session receipt under that
lifecycle; explicit `workspace start --harness` remains available for requested
fresh synchronization or manual recovery.

Supply the session result, actual task baseline SHA, primary identity and any
product startup receipt in worker context. The refresh SHA records check-time
evidence; inspect the assigned checkout's current state. Delegated slices inherit
the lead's session receipt and task startup identity. Resume reconciles the
existing board and task identity using context queries, under the root task limits.

1. `python3 scripts/board.py list`, then `init <board> --charter "<direction>" --workspace <product> [--member M]`
   when no board covers the direction. The board's product workspace is fixed:
   pass `--workspace <product>` to every harness command (context, run, member
   helpers) and never rely on the local default, so several lead sessions can
   serve different products from one harness at the same time. Harness
   self-maintenance boards use `--workspace harness`; they have no product
   workspace and use the session receipt and `--harness` helpers instead.
2. `bind <board> --vendor <client> --session <id>` with the client's native
   conversation id from session-start context. Use `--takeover`
   only after confirming the previous lead session is gone.
3. After resume, `/clear` or compaction, run `show <board>` before acting and
   reconcile running workers, worktrees and PRs against it.

## Intake

For every message that adds or changes requirements:

1. One requirement per independent outcome: `add <board> requirement --json` with
   `title`, `kind` (bug/optimize/refactor/feature/other), `priority` and the
   user's own words as `source`.
2. Acceptance before work: observable `what` and `how`, `by` auto/agent/human.
   Human items are only for outcomes no agent can observe.
3. Before evidence: base SHA plus current behavior (repro output, screenshot path,
   metric, code locations). Delegate costly collection to a read-only subagent.
   Unknown stays unknown; never invent a baseline. For visible changes, capture
   each scenario's `before` screenshot as the first half of a
   [paired comparison](../../../docs/reporting.md#visual-evidence).
4. Plan without asking for confirmation. Measure the real change surface (search,
   AST, callers) before splitting. One task is about one PR. Give each task an
   exclusive `owned_scope`; assign shared surfaces (registries, schemas, lockfiles,
   generated output) to one owner or a later integration task; serialize coupled
   work with `depends_on`. Treat `scope_conflicts` from `add task` as a blocker
   unless the other task is finished. Plan a dependency graph, not waves:
   independent tasks start as soon as a slot is free, and `depends_on` records
   only real code or contract dependencies, never a preferred merge order.
   Post a short plan message, then proceed.
5. Escalate only unresolved judgment, required human approval or operation,
   unobservable acceptance or scope expansion: `add <board> decision --json`
   with options and a recommendation, and keep unblocked work moving.

## Dispatch

- Lead from a stable checkout. Use the shared harness worktree lifecycle and pass
  each worker's selected checkout explicitly. Execute Git, Python and locks in
  that repository's native environment; client worktree attachments are optional.
- At most `policy.max_parallel` tasks run (default 3; heavy builds count).
  Only `running` and `correcting` tasks hold a slot. Whenever a slot frees,
  run `board.py ready <board>` and dispatch every task it lists; never wait for
  another task's PR, CI or merge unless the ready task depends on it.
- For a ready task: acquire a member task worktree with the worktree manager
  (`acquire <branch> --goal ...`), or with the entrypoint the adapter README names
  when the product owns its worktree tooling, record `lease_id`, `branch`, `checkout`, move the
  task to `running` and start one background worker with the dispatch below.
  Role rules come from the [worker brief](references/worker-brief.md), supplied
  through the [client's role mapping](../../../docs/agent-adapters.md#action-mapping).
  Record `worker.agent_id`. Where that mapping uses worker self-sampling (Codex),
  also supply the identity it needs in the dispatch or first follow-up.

  ```
  brief: <absolute path of references/worker-brief.md in this harness checkout>
  checkout: <absolute task checkout>  branch: <branch>  lease: <lease_id>
  startup: <session receipt path>; baseline <task base SHA>; product receipt <path|none>
  task: <board/task id>  objective: <one outcome>
  owned_scope / forbidden_scope / acceptance / validation / contracts: <values>
  ```

  A review dispatch uses the same `brief:` (reviewer brief) and `checkout:` lines.
- Never give one scope to two workers or split a failed task among others.

## While workers run

- Receive native worker-completion events and use task-scoped monitors for remote
  CI under [event-driven waiting](../../../docs/task-lifecycle.md#event-driven-waiting).
  Record pending identities and next actions on the board. When only asynchronous
  work remains, prefer yielding for completion events. Let the running platform
  select its native notification, queued continuation or wait mechanism using the
  tools it exposes. Resume by reading the board and reconciling the event's worker
  or exact PR/head before review or delivery.
- Keep accepting intake and answer progress questions from `show`, decisions first.
- Route implementation findings to the responsible worker while continuing
  coordination, review and acceptance.
- Post one line at material transitions: dispatched, accepted, blocked, decision
  needed, requirement delivered. The conversation history is the user's timeline.

### Context and worker continuity

At follow-up dispatch, a stage report or correction, consider the worker's recent
progress, context growth, repeated exploration, missed constraints, remaining work
and handoff cost. Choose to continue the worker, narrow its next assignment or
transfer to a fresh worker. Stable progress, near completion and substantial tacit
dependencies favor continuity. A completed exploration stage, accumulated noise
or repeated unproductive approaches favor a fresh context.

Usage collection belongs to the worker or its runtime. Consume the latest `usage`
field from worker stage, blocked, final and checkpoint reports, together with
runtime-delivered observations. Workers follow the
[reporting contract](references/worker-brief.md#usage-reports) and
[client mapping](../../../docs/agent-adapters.md#action-mapping).
Verify worker identity, source, observation time and uncertainty. Read any reported
model window and interpret recent request usage, cumulative usage, task totals
and context estimates according to the source's documented semantics. Treat
missing or invalidated estimates as unknown and account for sample age alongside
current progress and native worker status. Route missing, stale or mismatched
observations to the worker's next report while continuing coordination from the
available evidence.
The supervisor chooses any task-specific soft reference value. The default has
no numeric rotation threshold, timer or usage-triggered interruption. Unknown or
old observations leave progress and task evidence available for that decision.
Record a brief reason with the task's `next_action` or `delivery_note` when changing
the continuation strategy.

For a transfer, follow [worker handoff](references/worker-handoff.md). The lead
confirms the former writer and its write-capable commands have stopped, preserves
the task's checkout and changes, and records predecessor, successor, reason and
checkpoint in the existing board's `worker` object. Capacity exhaustion retains
the checkpoint and task ownership for recovery. The task's acceptance, correction
budget, delivery owner and applicable publication policy govern the successor.

## Review

- A worker report is a claim. Move the task to `review`, then verify:
  changed paths stay inside `owned_scope` (reject the rest), focused validation
  and the acceptance `how` actually pass. Use a read-only reviewer for large diffs
  ([reviewer brief](references/reviewer-brief.md), supplied through the
  [client's role mapping](../../../docs/agent-adapters.md#action-mapping)).
  Self-review is not evidence.
- Correction ladder within `policy.correction_budget` (2): first `correcting` goes
  back to the same worker with concrete findings; the second goes to one fresh
  worker with the diff, findings and failing evidence; then `blocked` plus a
  decision for the user.
- Apply the same ownership and correction rules to implementation findings from
  integration and CI.
- Record acceptance results (`passes`, `evidence`) and the requirement's `after`
  evidence: same probe as before, on the delivered head. Record screenshot pairs
  as the requirement's `comparisons` (`label`, `before`, `after`, `focus`).

## Delivery

You own publication through the selected repository's supported entrypoints and
the task lifecycle. Use `gewuyou-commit`, `gewuyou-push`, `gewuyou-pr-create` and
the verified merge/release helpers where supported by that repository. Record
`pr` and commits. Follow the project's assigned coordinator responsibility through
CI, merge and cleanup, using event-driven waiting. A task waiting for CI can
coexist with other tasks. Route failure events to the owning worker and rearm
monitoring for the repaired head. In a merge-queue repository, publish each
accepted task right away and let the queue integrate concurrent PRs under
[merge-queue repositories](../../../docs/task-lifecycle.md#merge-queue-repositories).
If an explicit instruction requires a handoff,
retain its named owner and exact PR/head for that continuation.

## Report

When every task of a requirement is done and `after` is recorded, move it to
`delivered`, run `report <board> <R>` and post the report. It follows
[reporting](../../../docs/reporting.md): conclusion, before, change, after (with
screenshot pairs side by side), verification and open items. Keep implemented,
merged, deployed and accepted separate; never claim an unmeasured improvement.
Then move it to `reported`.

## Stop

Stop at a user stop, when all requirements are reported or cancelled, or when only
user decisions remain. An event-waiting yield retains the lead's delivery
responsibility and is recorded as pending work. Record `next_action` and the wake
source on open tasks, keep leases, worktrees and PRs, and reconcile them when the
client resumes this session.

## Commands

`python3 scripts/board.py` with: `init`, `bind`, `add <board> requirement|task|decision --json`,
`update <board> <id> --json`, `move <board> <id> <status> [--note]`,
`decide <board> <D> --answer`, `show <board> [--json]`, `ready <board>`, `report <board> <R>`, `list`.
Task JSON needs `requirement`. States and allowed transitions are in `scripts/board.py`.
