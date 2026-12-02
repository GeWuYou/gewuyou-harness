# Worker handoff

Use this procedure when the lead decides a fresh context can improve the current
task. A normal bounded task can continue with its current worker. The lead owns
the decision, task record, acceptance and delivery throughout the transfer.

## Prepare a checkpoint

Ask the current worker to finish its immediate safe step, stop launching work,
and write a concise checkpoint under the board's `checkpoints/` directory in the
canonical harness's ignored `.local/boards/<board>/`. Provide that exact path to
the worker. Include the following information with
links to authoritative files and saved evidence.

- Objective, acceptance, constraints, owned/forbidden scope and unresolved decisions.
- Startup receipt, baseline and current SHA, checkout, branch and lease identity.
- Commits, staged/unstaged/untracked changes and the intent of unfinished edits.
- Key implementation decisions, attempted approaches and their observed outcomes.
- Validation commands, results, applicable input SHA and remaining verification.
- The worker's `usage` field under the [reporting contract](worker-brief.md#usage-reports),
  retaining its identity, source, observation time, metric semantics and uncertainty.
- Running commands, process/session handles, output locations and whether they can
  write. Identify any child processes or remote work that can outlive the worker.
- Exact next step and any dependency the successor must inspect first.

Preserve incomplete work as it stands when a coherent commit cannot be prepared.
Commit preparation continues to follow the owning repository's rules. Describe
uncertain state explicitly. If the worker cannot respond, reconstruct this record
from the actual checkout, command handles and saved evidence.

## Transfer the exclusive write scope

1. Obtain the worker's handoff acknowledgement and inspect its native status.
   Confirm its write-capable commands and children have completed or been stopped
   through their own handles. An interrupted agent can leave a shell command
   running. Keep the task with its existing owner while this evidence is missing.
2. Inspect branch/HEAD, staged and unstaged diff, untracked paths and lease identity.
   Retain the original task checkout. Record the verified stop evidence and the
   checkpoint path with `board.py update <board> <task> --json ...` in
   `worker.handoff`, alongside the current `worker.agent_id`. Include `reason`,
   `checkpoint`, `stopped_evidence` and `successor_agent_id: null`.
3. Check native runtime capacity and the board's concurrency limit. When capacity
   is unavailable, keep the checkpoint, set `next_action`, and use the board's
   existing blocked/recovery transitions. Resume the original worker when useful,
   or retry successor creation when capacity becomes available. A failed spawn
   preserves the predecessor record and pending handoff.
4. Start one successor in a fresh context with the same task scope and checkout,
   using the [client's transfer mapping](../../../../docs/agent-adapters.md#action-mapping).
   Supply the checkpoint, worker brief, startup identity, constraints, acceptance
   and next step. Keep the current model/reasoning defaults unless existing
   instructions select another. Ask it to inspect the checkpoint and checkout
   first and wait for the lead's ownership acknowledgement before writing.
   Preserve predecessor usage with the predecessor identity; the successor
   reports its own usage at its next reporting milestone.
5. Update the board atomically using its existing `update` command. Set
   `worker.agent_id` to the actual successor, retain available native thread ID and
   canonical agent path, and append the former worker plus its handoff to
   `worker.history`. Preserve earlier history and task fields. Record the successor
   ID in that handoff. After the update succeeds, acknowledge ownership to the
   successor and permit the agreed work. If recording fails, keep the successor
   waiting and reconcile its native identity before retrying.

Only one worker writes the scope at a time. The lead verifies existing changes
and dependency commits after every transfer. Correction transfers use the same
procedure within the existing correction budget. Queue ownership and conversation
rebinding follow their own authorization and lifecycle rules.

## Observe the result

Keep the checkpoint outside recycled worktrees. Record handoff time, repeated
reads, usage observations and acceptance evidence when evaluating efficiency.
Use the workflow evaluation's matched before/after runs to support a speed claim.
Recent token use is an estimate of prior request size and can lag live work.
Review the successor's actual progress and output before judging the transfer.
