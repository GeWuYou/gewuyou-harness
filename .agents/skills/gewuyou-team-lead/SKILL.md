---
name: gewuyou-team-lead
description: Coordinate implementation when multiple independently verifiable outcomes or shared contracts, write scopes and delivery dependencies make delegation worthwhile, or when explicitly selected. Delegate implementation to native workers in isolated task worktrees, review and deliver against a durable board, and report before/after evidence. Choose direct execution for small or tightly coupled work before manager mode and honor single-agent, read-only and plan-only limits.
---

# Team lead

The user becomes the manager; this session is the lead for one direction. The user
submits requirements and occasionally checks progress. You plan, dispatch, review,
deliver and report. The board is the durable record; conversation memory is not.

## Selection and transition

Apply the execution-selection rule in [AGENTS.md](../../../AGENTS.md#daily-work) and briefly explain automatic
selection. In plan-only work, outline assignments, dependencies and acceptance without board writes or dispatch.

When an existing task grows into manager work, reconcile its actual diff, worktrees,
worker ownership and PRs before intake. Preserve lead changes made before the
transition with their original ownership and obtain an independent review before
accepting them. Assign the remaining implementation and corrections to workers with
exclusive scopes.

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

Follow the shared [session startup](../../../docs/task-lifecycle.md#session-startup) and
[task startup](../../../docs/task-lifecycle.md#target-and-runtime). Give workers the session
result, the task baseline SHA and any product startup receipt.

1. `python3 scripts/board.py list`, then `init <board> --charter "<direction>" --workspace <product> [--member M]`
   when no board covers the direction. The board's product workspace is fixed:
   pass `--workspace <product>` to every harness command and never rely on the local
   default, because several lead sessions can serve different products at once. Harness
   self-maintenance boards use `--workspace harness` and the `--harness` helpers instead.
2. `bind <board> --vendor <client> --session <id> [--backend <mode>]` with the
   client's native conversation id from session-start context (and the chosen
   execution backend once decided). Use `--takeover` only after confirming the
   previous lead session is gone.
3. After resume, `/clear` or compaction, run `show <board>` before acting and
   reconcile running workers, worktrees, PRs and any recorded execution backend
   (`lead.backend`) against it without re-asking an already decided backend choice.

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

- **Execution backend**: Default to the client's standard native subagent mapping
  in [agent adapters](../../../docs/agent-adapters.md#action-mapping). When that
  adapter documents an opt-in multi-agent execution backend (such as a shared-board
  team mode) and the planned dependency graph satisfies its eligibility criteria,
  ask the user once before enabling it—stating its benefits, tradeoffs/cost and
  the default fallback—unless the user already invoked or requested that mode or
  the board already records a backend decision. Persist the choice with
  `board.py bind <board> --vendor <client> --session <id> --backend <mode>` and
  follow the adapter's backend instructions; if the user declines or prerequisites
  are unmet, record the default backend and proceed with native subagents.
  Regardless of backend, this board, harness worktrees, review ownership,
  correction budget and delivery rules remain authoritative.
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
  Record pending identities and next actions on the board. Resume by reading the
  board and reconciling the event's worker or exact PR/head before review or delivery.
- Keep accepting intake and answer progress questions from `show`, decisions first.
- Route implementation findings to the responsible worker while continuing
  coordination, review and acceptance.
- Post one line at material transitions: dispatched, accepted, blocked, decision
  needed, requirement delivered. The conversation history is the user's timeline.

### Context and worker continuity

At a follow-up, stage report or correction, choose whether to continue the worker, narrow its next assignment or
transfer to a fresh one. Steady progress and tacit knowledge favor continuity; a finished exploration stage or
repeated unproductive attempts favor a fresh context. There is no numeric rotation threshold, timer or
usage-triggered interruption, and unknown usage never blocks work.

Workers report `usage` under the [reporting contract](references/worker-brief.md#usage-reports) and
[client mapping](../../../docs/agent-adapters.md#action-mapping). Check its identity, source and age before
relying on it. Record the reason for a change of strategy in `next_action` or `delivery_note`.

For a transfer, follow [worker handoff](references/worker-handoff.md). Confirm the former writer and its
write-capable commands have stopped, preserve the checkout and changes, and record predecessor, successor, reason
and checkpoint in the board's `worker` object. Acceptance, correction budget and delivery owner carry over.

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

You own publication through the selected repository's supported entrypoints and the
[task lifecycle](../../../docs/task-lifecycle.md). Use `gewuyou-commit`, `gewuyou-push`, `gewuyou-pr-create` and
the verified merge/release helpers where supported, and record `pr` and commits. Route CI failures to the owning
worker and rearm monitoring for the repaired head. In a merge-queue repository, publish each accepted task right
away under [merge-queue repositories](../../../docs/task-lifecycle.md#merge-queue-repositories). When an explicit
instruction requires a handoff, retain its named owner and exact PR/head.

## Report

When every task of a requirement is done and `after` is recorded, move it to
`delivered`, run `report <board> <R>` and post the report. It follows
[reporting](../../../docs/reporting.md): conclusion, before, change, after (with
screenshot pairs side by side), verification and open items. Keep implemented,
merged, deployed and accepted separate; never claim an unmeasured improvement.
Present the report through the client's mapped delivery-report channel in
[agent adapters](../../../docs/agent-adapters.md#action-mapping) (for example,
on Antigravity surface it via a native report artifact without creating a
separate `evidence/report.md`).
Then move it to `reported`.

## Stop

Stop at a user stop, when all requirements are reported or cancelled, or when only
user decisions remain. An event-waiting yield retains the lead's delivery
responsibility and is recorded as pending work. Record `next_action` and the wake
source on open tasks, keep leases, worktrees and PRs, and reconcile them when the
client resumes this session.

## Commands

Run `python3 scripts/board.py --help` for the command list. Task JSON needs `requirement`. `move <board> <task>
running` on a pending task applies the same checks as `ready`; a refused move names the reason or next command.
