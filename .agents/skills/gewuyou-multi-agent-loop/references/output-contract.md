# Multi-Agent Loop Output Contract

Read this reference when validating worker evidence, recording recovery, or emitting an outer-controller closeout.

## Worker evidence

Read [the worker contract](../../gewuyou-multi-agent-batch/references/worker-contract.md) before validating evidence.
It is the authority for worker dispatch, closeout fields, forbidden controller output, checkpoints, and retry context.
Routing metadata belongs to the controller's dispatch record and is never worker output.

## Controller closeout

Only the outer controller records loop state, budget, recovery, acceptance, and terminal status:

```json
{
  "closeout_status": "completed | handoff | recovery_handoff | blocked | cancelled | unsafe",
  "continue": false,
  "loop_mode": "topic-completion-loop | checkpoint-loop",
  "controller_state": "COMPLETE | BLOCKED | DISPATCH_NEXT | RECOVERY_REQUIRED",
  "current_batch": "string or null",
  "completed_batches": ["string"],
  "pending_batches": ["string"],
  "next_batch": "string or null",
  "next_batch_prompt": "string or null",
  "resume_prompt": "string or null",
  "stop_reason": "string or null",
  "acceptance": {"status": "passed | failed | not_run", "commands": [], "note": null},
  "commit": {"created": false, "sha": null, "title": null},
  "consumed_budget": {"rounds": 0, "files_changed": 0, "commits": 0, "runtime_minutes": 0},
  "remaining_budget": {"rounds": 0, "files_changed": 0, "commits": 0, "runtime_minutes": 0},
  "scope_expanded": false,
  "risk_level": "low | medium | high",
  "recovery": {
    "status": "none | required | context_restored | complete",
    "resume_target": "RESUME_CURRENT_BATCH | null",
    "current_batch_preserved": true,
    "pending_batches_preserved": true,
    "failed_batch_settled": true,
    "retry_exhausted": false,
    "repair_authority": "string or null",
    "repair_eligible": false,
    "required_context": {"failed_round": {}, "evidence": {}}
  },
  "topology": {
    "topology_mode": "hybrid-dag",
    "topology_revision": 1,
    "nodes": [
      {
        "id": "slice-a",
        "objective": "string",
        "depends_on": [],
        "owned_scope": ["path"],
        "forbidden_scope": ["path"],
        "validation": ["command"],
        "status": "pending | ready | dispatched | accepted | blocked"
      }
    ],
    "ready_nodes": ["slice-a"],
    "graph_blocked": false
  }
}
```

`controller_state: COMPLETE` requires empty `pending_batches` and passed final acceptance. Required recovery keeps the
failed batch unsettled, preserves current and pending batches, and resumes through `RESUME_CURRENT_BATCH`. The
topology object is outer-controller-only: `topology_revision` changes only when the graph is amended at a settle or
acceptance boundary, and `ready_nodes` is recalculated only from accepted hard dependencies. A node with an unsatisfied
dependency must remain pending; a failed or retry-exhausted node remains unsettled until the controller explicitly marks
it `blocked` with failure evidence. If unfinished nodes exist with no ready node, set `graph_blocked: true` and do not
dispatch a worker. `retry_exhausted` is recovery evidence, never a closeout status by itself. For a flat DAG every node
has `depends_on: []`, so the topology fields preserve the existing simple-batch behavior.

## Dispatch metadata (outer-controller only)

Every worker dispatch records the graph identity without asking the worker to return controller state:

```json
{
  "dispatch_metadata": {
    "node_id": "slice-a",
    "topology_revision": 1
  }
}
```

The controller correlates evidence with its recorded dispatch envelope, rejecting stale `topology_revision` or a
`node_id` outside the dispatched ready set. This check is performed during `VERIFY`; it does not grant the worker
authority to advance, settle, replan, or terminate the loop.
