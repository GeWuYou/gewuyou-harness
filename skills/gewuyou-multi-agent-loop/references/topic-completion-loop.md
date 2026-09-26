# Topic Completion Loop

Read this example only when using the default `topic-completion-loop` mode.

## Initial state

```yaml
loop_mode: topic-completion-loop
topology_mode: hybrid-dag
topology_revision: 1
nodes:
  - id: backend-slice
    objective: Complete the backend slice
    depends_on: []
    owned_scope: [backend/]
    forbidden_scope: [frontend/]
    validation: [just check-backend]
    status: ready
  - id: frontend-slice
    objective: Complete the frontend slice after backend acceptance
    depends_on: [backend-slice]
    owned_scope: [frontend/]
    forbidden_scope: [backend/]
    validation: [just check-frontend]
    status: pending
ready_nodes: [backend-slice]
completed_batches: []
pending_batches: [backend-slice, frontend-slice]
current_batch: backend-slice
current_node: backend-slice
next_batch: null
```

`TOPOLOGY_PLAN` validates the graph, then dispatches every node in `ready_nodes` whose hard dependencies are accepted.
The example has one root, so it dispatches `backend-slice`; two independent roots would be dispatched in the same
wave when their owned scopes are pairwise disjoint. Each dispatch includes outer-only
`dispatch_metadata: {node_id, topology_revision}`.

After the backend worker returns, the outer controller verifies it and enters `SETTLE`. If accepted, it marks the
backend node `accepted`, recomputes readiness, unlocks `frontend-slice`, and transitions through
`ADVANCE -> DISPATCH_NEXT -> TOPOLOGY_PLAN -> DISPATCH`. A failed node remains unsettled (and can be retried once);
its descendants remain `pending`. After retry exhaustion, the controller may mark the node `blocked` with evidence;
blocked nodes never unlock descendants.

After the frontend node settles, `pending_batches` is empty. The controller enters `ACCEPTANCE_CHECK`, runs the
applicable root `AGENTS.md` validations and integration review, and then either:

- transitions to `COMPLETE` with `closeout_status: completed` when acceptance passes
- creates bounded new pending nodes only at the acceptance boundary when acceptance exposes an in-scope repair; it
  increments `topology_revision`, preserves accepted nodes, and recomputes the ready set
- transitions to `BLOCKED` with evidence when required authority or context is unavailable

If unfinished nodes remain but no node is ready and none is currently dispatched, the controller records
`graph_blocked` evidence and creates no worker; this is not a terminal topic decision. Recovery preserves the topology,
current node, pending nodes, revision, and failure evidence before `RESUME_CURRENT_BATCH -> DISPATCH`.

The terminal closeout has `continue: false`, `controller_state: COMPLETE`, an empty pending list, the final
`topology` object, passed acceptance evidence, and final budget usage. No worker may emit that record or any topology
controller fields.
