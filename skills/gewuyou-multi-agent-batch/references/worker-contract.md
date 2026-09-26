# Batch Worker Contract

Read this reference when dispatching a write worker, checking a checkpoint or closeout, or preparing the single retry.

## Dispatch

Provide:

- `governance_source`: root `AGENTS.md` and any applicable local instruction file
- `objective`: one bounded outcome
- `owned_scope` and `forbidden_scope`: explicit, non-overlapping paths
- `validation`: commands or observable checks for the slice
- `expected_output`: required closeout fields
- `commit_authority`: false by default
- `independent_task_worktree`: whether the worker is isolated from the main worktree
- `remaining_budget`: caller-provided limits for this round
- `dispatch_metadata: {node_id, topology_revision}`: immutable controller routing context

`commit_authority: true` is valid only when the dispatch also records explicit authorization and
`independent_task_worktree: true`. It does not authorize push, PR creation, force operations, or unrelated staging.
The controller validates node readiness and revision before dispatch; workers do not infer dependencies, change the
graph, or echo routing metadata in their closeout. The main agent retains integration and final acceptance.

## Final closeout

Require these fields:

```json
{
  "round_status": "completed | blocked | retry_needed",
  "implementation_result": "summary",
  "changed_scope": ["path"],
  "commit": {"created": false, "sha": null, "title": null},
  "validation_evidence": {"status": "passed | failed | not_run", "commands": []},
  "risks": [],
  "blockers": [],
  "required_context": {},
  "suggested_follow_up": {}
}
```

`required_context` is required when retry or recovery needs prior facts. `suggested_follow_up` is optional advisory
metadata. After the single retry fails, `round_status: retry_exhausted` is also valid evidence with `required_context`;
it is never a topic terminal decision.

A worker must not emit outer-controller fields, including `closeout_status`, `loop_mode`, `controller_state`,
`current_batch`, `completed_batches`, `pending_batches`, `next_batch`, `next_batch_prompt`, `acceptance`, `resume_prompt`,
`stop_reason`, `consumed_budget`, `remaining_budget`, `scope_expanded`, `risk_level`, `recovery`, `continue`, `topology`,
`topology_mode`, `topology_revision`, `dispatch_metadata`, `node_id`, `status`, `node_status`, `current_node`, `nodes`,
`ready_nodes`, `graph_blocked`, or terminal-control flags such as `complete`, `stop_loop`, `suspend_topic`, and
`wait_for_user`. Only the controller produces these after verification and settlement. Workers cannot settle batches,
resume recovery, choose the next batch, revise the graph, unlock successors, or decide topic completion.

Implementation facts may describe outcomes but cannot declare controller transitions. Validation success does not
excuse scope drift, missing evidence, unauthorized commits, or forbidden controller fields.

## Checkpoint and wait

A checkpoint starts with `Checkpoint status:` and contains `current_phase`, `changed_files`, `last_validation`,
`next_action`, `can_continue`, `estimated_remaining_minutes`, `eta_confidence`, and `risks_or_blockers`.

Use the collaboration tool's native bounded wait, normally no longer than about 60 seconds per poll. Give the user a
brief progress update around that cadence while work continues. A checkpoint is a health report, not a closeout,
handoff, or takeover instruction. Continue the same worker when `can_continue: true`. Ownership remains with the
worker until final closeout, an explicit blocker, `can_continue: false`, scope conflict, unsafe worktree, or exhausted
retry; neither silence nor a routine checkpoint permits takeover.

For malformed or failed evidence, request one bounded correction from the same worker when safe; otherwise retry
the slice once with a fresh worker. These are alternatives within the single retry allowance, not cumulative retries.
Pass the failed closeout, partial owned-scope diff, validation evidence, and safe retry inputs. A second failure
returns `retry_exhausted` plus `required_context` to the caller, preserving the failed round and evidence. The caller
keeps the node unsettled until it explicitly settles failure or restores recovery context.
