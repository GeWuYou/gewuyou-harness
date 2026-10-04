---
name: gewuyou-multi-agent-task
description: Advanced explicit-only worker protocol for a selected legacy multi-agent workflow. Not required for ordinary subagent tasks.
---

# Multi-Agent Task

This is an explicit advanced workflow. Ordinary parallel requests use the native collaboration guidance in the harness AGENTS.md without loading this protocol. Once the user selects the legacy workflow, its internal loop/batch/task calls share that authorization within the same scope.

This is the worker bridge for `$gewuyou-multi-agent-loop`. The selected repository's `AGENTS.md` governs the work. Accept the caller's
objective, exclusive owned/forbidden scope, validation, remaining budget, and immutable dispatch context. Keep blocking
architecture and authorization decisions with the caller.

Before work, read [the worker contract](../gewuyou-multi-agent-batch/references/worker-contract.md) for the dispatch
shape, full evidence-only output restrictions, checkpoints, ownership, and the single retry. Routing metadata is
input context and must not be echoed as controller state. The worker cannot settle batches, choose successors,
revise topology, resume recovery, or decide topic completion.

Use `$gewuyou-multi-agent-batch` internally only when further delegation is authorized and the round contains at least
two disjoint, independently reviewable write sets. Otherwise complete the round directly.

Commit authority defaults to false and requires explicit dispatch authorization plus an independent task worktree.
It never implies push or PR authority. Validate the owned slice and return its evidence; the main agent retains
integration and final acceptance. Continue the same round after a health checkpoint with `can_continue: true`.

After changing this bridge or its contracts, run `python3 <harness>/scripts/validate_loop_controller_contract.py` and apply
repository validation guidance (the selected repository's validation guidance in the target project).
