---
name: gewuyou-multi-agent-task
description: Execute one bounded Aruhaia worker round for a loop controller or an explicitly delegated slice.
---

# Aruhaia Multi-Agent Task

This is the worker bridge for `$gewuyou-multi-agent-loop`. Root `AGENTS.md` governs the work. Accept the caller's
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
repository validation guidance (`docs/development/agent-validation.md` in the target project).

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.
