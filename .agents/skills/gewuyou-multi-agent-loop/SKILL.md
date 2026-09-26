---
name: gewuyou-multi-agent-loop
description: Run authorized Aruhaia delegated work across bounded serial rounds with main-agent acceptance, budgets, and recovery.
---

# Aruhaia Multi-Agent Loop

Use when delegated work needs multiple rounds under one acceptance boundary. Root `AGENTS.md` governs the work.
The outer main agent exclusively owns topology, loop state, integration, acceptance, recovery, and terminal decisions;
workers return evidence only. Do not create a second orchestration path or fresh-session runner.

`topic-completion-loop` is the default: continue until final acceptance passes, a real blocker or explicit stop occurs,
or budget is reached. `checkpoint-loop` is opt-in and hands back state after one accepted batch. Worker success,
commit success, an empty pending list, and retry exhaustion cannot establish completion by themselves.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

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
repository validation guidance (`docs/development/agent-validation.md` in the target project).
