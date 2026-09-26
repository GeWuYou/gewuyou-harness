# Hybrid DAG Topology Contract

Read this reference before creating a batch topology, selecting a wave, settling nodes, revising the graph, or
handling a graph blocker. It defines scheduling state only; the root `AGENTS.md` and the worker contract remain the
governance and [worker closeout authorities](worker-contract.md).

## Controller-owned topology

The main agent is the outer controller and exclusively owns the graph, node status transitions, topology revision,
ready-set calculation, wave selection, recovery, acceptance, integration, and terminal decisions. Workers receive a
snapshot of the graph context and must not return controller fields or change the topology.

The graph has this shape:

```yaml
topology_mode: hybrid-dag
topology_revision: 1
nodes:
  - id: api-contract
    objective: Update the API contract and its focused checks
    depends_on: []
    owned_scope: [backend/api/openapi.yaml]
    forbidden_scope: [frontend/src/api/generated]
    validation: ["just check-openapi"]
    status: ready
```

`topology_mode` is always `hybrid-dag` for this skill. `topology_revision` is a positive integer, starts at `1`, and
changes only at a controller `SETTLE` or final acceptance boundary. Every node must declare exactly these fields:
`id`, `objective`, `depends_on`, `owned_scope`, `forbidden_scope`, `validation`, and `status`.

Dependencies are explicit hard dependencies. A dependency ID must exist, and a node may become `ready` only after every
ID in `depends_on` has status `accepted`. Source inspection, path ordering, worker advice, or likely build order never
creates an implicit edge.

## Node and wave state

The allowed node statuses are `pending`, `ready`, `dispatched`, `accepted`, and `blocked`. The normal transitions are:

```text
pending -> ready -> dispatched -> accepted
                                  \-> blocked
```

At planning and after each settled acceptance, recompute `ready` from pending nodes whose dependencies are accepted.
Dispatch changes selected ready nodes to `dispatched`; `SETTLE` changes verified nodes to `accepted`. A failed node
stays unsettled for the one permitted retry. After retry exhaustion, the controller may settle it as `blocked` with
the failure evidence. A blocked node does not unlock any descendant. Recovery preserves the blocked/current node,
unfinished nodes, topology revision, and failure evidence, then may explicitly reopen the current node as `ready` before
dispatching it again; this is not an automatic graph transition.

A wave is a non-empty set of ready nodes selected from one topology revision. Before dispatch, validate all of the
following:

- every selected node has all dependencies `accepted`;
- no selected node depends on another selected node in the same wave;
- selected nodes have pairwise disjoint `owned_scope` paths;
- each node's `owned_scope` and `forbidden_scope` are explicit, and no owned path is also forbidden for that node;
- each dispatch includes `node_id` and the exact `topology_revision` used for validation.

The worker's `owned_scope` remains exclusive until closeout. A worker may not edit forbidden paths, and the main agent
must reject scope drift even when validation succeeds.

When unresolved nodes remain but the graph has no `ready` node and no node currently `dispatched`, record
`graph_blocked` evidence and create no worker. This is distinct from an active wait and from a topic terminal state;
the controller must preserve the graph and request the missing authority, repair, or recovery context.

## Graph validation and revision

Before the first dispatch, reject duplicate IDs, empty IDs, missing dependency IDs, self-dependencies, cycles, invalid
statuses, non-positive revisions, and overlapping owned paths within the proposed wave. The graph must be complete to
the best of the main agent's current knowledge, but it may be revised incrementally only at `SETTLE` or acceptance
boundaries. Revisions are limited to the original task scope, budget, and authorization.

An allowed revision may add or reorder still-pending nodes and recompute readiness. It must not silently rewrite an
accepted node, alter the scope or validation of a dispatched node, remove a dependency needed by an accepted result, or
dispatch a stale revision. Increment the integer revision for every accepted graph change and pass the new value with
the next dispatch. If no graph change occurs, retain the revision.

## Flat DAG compatibility

A simple task may use a flat DAG in which every node has `depends_on: []`. All roots can enter the same wave when their
write sets are disjoint, preserving the prior independent-wave behavior. The suitability gate still applies: if there
is only one independently reviewable write set, use the single-agent workflow instead of creating a batch.

Topology planning does not change [worker authorization, retry, or ownership boundaries](worker-contract.md).
The main agent retains integration, final validation, and terminal control.
