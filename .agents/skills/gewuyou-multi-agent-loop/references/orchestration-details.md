# Loop Orchestration Details

Read this reference before the first dispatch and when setting budgets, verifying evidence, or recovering a round.

## Controller lifecycle

The outer main agent alone owns these transitions:

```text
INIT -> TOPOLOGY_PLAN -> DISPATCH -> WAIT -> VERIFY -> SETTLE
TOPOLOGY_PLAN -> DISPATCH | TOPOLOGY_BLOCKED
SETTLE -> ADVANCE -> DISPATCH_NEXT -> TOPOLOGY_PLAN -> DISPATCH
SETTLE -> ACCEPTANCE_CHECK -> COMPLETE | BLOCKED
VERIFY -> RECOVERY_REQUIRED -> RECOVERY_CONTEXT_RESTORED
  -> RECOVERY_COMPLETE -> RESUME_CURRENT_BATCH -> DISPATCH
```

Before dispatch, record acceptance criteria, loop mode, current batch/node, completed/pending batches, next batch,
limits, and the complete best-known graph. Graph shape, ready-set calculation, exclusive write sets, revision, and
settlement rules belong to [the topology contract](../../gewuyou-multi-agent-batch/references/topology-contract.md).
Start with revision 1 and dispatch only validated ready nodes through `$gewuyou-multi-agent-task`. A round can use
`$gewuyou-multi-agent-batch` only when further delegation is authorized and its write sets meet that skill's gate.

Every worker return enters `VERIFY`; verify owned paths, behavior, direct validation, commit authorization and evidence,
the controller's recorded node/revision routing, and any recovery context. Only then enter `SETTLE` once, mark accepted
nodes, and unlock successors. Replan only at settle or final acceptance boundaries, within the original scope, budget,
and authorization. Pending work must advance through the recalculated ready set. An empty pending set still requires
passed final acceptance; worker success and recovery evidence are non-terminal.

## Budget

Before dispatch, record limits for rounds, changed files, commits, runtime minutes, risk, allowed scope, and forbidden
scope. Check the remaining budget before every new dispatch. Reaching a limit stops new work and preserves controller
state for handoff; it is not completion.

## Wait and checkpoints

Use one active worker per serial round by default. Read
[the worker contract](../../gewuyou-multi-agent-batch/references/worker-contract.md) for bounded waits, checkpoint
fields, exclusive ownership, intervention conditions, and the single retry allowance.

## Verification, retry, and recovery

When the retry is exhausted, keep the failed batch unsettled. Record recovery evidence and transition through
`RECOVERY_REQUIRED`. A resumed controller restores governance, state, and repair authority before
`RECOVERY_CONTEXT_RESTORED -> RECOVERY_COMPLETE -> RESUME_CURRENT_BATCH -> DISPATCH`.
Preserve the current node, pending nodes, topology revision, and failure evidence. Recovery does not itself unlock
successors or create a new graph revision. Read [the output contract](output-contract.md) for recovery fields and
controller closeout; the worker never emits that state.

## Handoff

In `checkpoint-loop`, or when a budget or real blocker stops work, preserve current and pending batches, remaining
budget, validation evidence, and a bounded resume prompt. In the default mode, accepted ordinary rounds advance in the
same session without a handoff prompt.
