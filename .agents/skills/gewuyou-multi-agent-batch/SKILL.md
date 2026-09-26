---
name: gewuyou-multi-agent-batch
description: Coordinate one authorized Aruhaia implementation wave with at least two disjoint, independently reviewable worker write sets.
---

# Aruhaia Multi-Agent Batch

Use only when delegation is authorized and at least two file-level write sets are mutually exclusive, independently
reviewable, and bounded by an objective, owned/forbidden scope, and validation. Otherwise use a single-agent workflow.
Root `AGENTS.md` governs the work; this skill does not expand scope or authority.

The main agent owns architecture, topology, acceptance, integration, and final delivery. Plan the best-known
`hybrid-dag` before dispatch; only accepted hard dependencies unlock successors. A flat DAG supports independent
slices. Freeze each wave's owners, and do not replan while its workers are dispatched.

Workers retain their slices until closeout or the intervention conditions in the worker contract. Commit authority
defaults to false and requires explicit dispatch authorization plus an independent task worktree. Worker success or
retry exhaustion is evidence for the caller, never completion of an enclosing loop.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Operation references

- Before planning, selecting a wave, settling, revising, or recovering the graph, read
  [the topology contract](references/topology-contract.md).
- Before dispatching, checking worker evidence or health, intervening, or retrying, read
  [the worker contract](references/worker-contract.md). It defines dispatch, full output restrictions, checkpoints,
  exclusive ownership, and the single retry.

After changing this skill or its contracts, run `python3 <harness>/scripts/validate_loop_controller_contract.py` and apply
repository validation guidance (`docs/development/agent-validation.md` in the target project).
