---
name: gewuyou-multi-agent-loop
description: Advanced explicit-only protocol for multi-round delegation and recovery. Use only when the user selects this skill or its legacy workflow.
---

# Multi-Agent Loop

This is an explicit advanced workflow. Ordinary parallel requests use the native collaboration guidance in the harness AGENTS.md without loading this protocol. Once the user selects the legacy workflow, its internal loop/batch/task calls share that authorization within the same scope.

Use when delegated work needs multiple rounds under one acceptance boundary. The selected repository's `AGENTS.md` governs the work.
The outer main agent exclusively owns topology, loop state, integration, acceptance, recovery, and terminal decisions;
workers return evidence only. Do not create a second orchestration path or fresh-session runner.

`topic-completion-loop` is the default: continue until final acceptance passes, a real blocker or explicit stop occurs,
or budget is reached. `checkpoint-loop` is opt-in and hands back state after one accepted batch. Worker success,
commit success, an empty pending list, and retry exhaustion cannot establish completion by themselves.


## Operation references

- Before the first dispatch, read [orchestration details](references/orchestration-details.md) for the lifecycle,
  bounded dispatch, budgets, verification, and recovery. Dispatch rounds through `$gewuyou-multi-agent-task`.
- Before graph planning, wave selection, settlement, revision, or recovery, read
  [the topology contract](../gewuyou-multi-agent-batch/references/topology-contract.md).
- Before validating worker evidence or emitting controller state, read
  [the output contract](references/output-contract.md), which routes worker-only restrictions to their authority.
- For default-mode progression, read [topic completion](references/topic-completion-loop.md).
  Read [checkpoint mode](references/checkpoint-loop.md) only when explicitly selected.

Worker commit authority defaults to false; explicit dispatch authorization and an independent task worktree are both
required. The main agent retains final repository validation even when a worker may commit its slice.

After changing the loop, batch, or task contracts, run `python3 <harness>/scripts/validate_loop_controller_contract.py` and apply
repository validation guidance (the selected repository's validation guidance in the target project).
