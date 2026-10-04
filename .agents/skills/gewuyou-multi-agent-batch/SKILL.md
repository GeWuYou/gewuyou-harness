---
name: gewuyou-multi-agent-batch
description: Advanced explicit-only protocol for a governed parallel implementation wave. Use only when the user selects this skill or its legacy workflow.
---

# Multi-Agent Batch

This is an explicit advanced workflow. Ordinary parallel requests use the native collaboration guidance in the harness AGENTS.md without loading this protocol. Once the user selects the legacy workflow, its internal loop/batch/task calls share that authorization within the same scope.

Use only when delegation is authorized and at least two file-level write sets are mutually exclusive, independently
reviewable, and bounded by an objective, owned/forbidden scope, and validation. Otherwise use a single-agent workflow.
The selected repository's `AGENTS.md` governs the work; this skill does not expand scope or authority.

The main agent owns architecture, topology, acceptance, integration, and final delivery. Plan the best-known
`hybrid-dag` before dispatch; only accepted hard dependencies unlock successors. A flat DAG supports independent
slices. Freeze each wave's owners, and do not replan while its workers are dispatched.

Workers retain their slices until closeout or the intervention conditions in the worker contract. Commit authority
defaults to false and requires explicit dispatch authorization plus an independent task worktree. Worker success or
retry exhaustion is evidence for the caller, never completion of an enclosing loop.


## Operation references

- Before planning, selecting a wave, settling, revising, or recovering the graph, read
  [the topology contract](references/topology-contract.md).
- Before dispatching, checking worker evidence or health, intervening, or retrying, read
  [the worker contract](references/worker-contract.md). It defines dispatch, full output restrictions, checkpoints,
  exclusive ownership, and the single retry.

After changing this skill or its contracts, run `python3 <harness>/scripts/validate_loop_controller_contract.py` and apply
repository validation guidance (the selected repository's validation guidance in the target project).
