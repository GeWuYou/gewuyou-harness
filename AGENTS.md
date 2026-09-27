# Gewuyou harness

Personal workflows live here; application contracts and checks belong to the target project. Keep skills repo-scoped under `.agents/skills`, project defaults under `profiles`, and machine state under ignored `.local`. Do not install skills globally or inject links into projects.

## Target and scope

Select a checkout explicitly: `python3 scripts/project.py --project <checkout> -- <command>`. Read that checkout's AGENTS.md once, then only task-relevant guidance it references. The project owns shared skill routing; this harness does not require particular shared skills or their installation paths. Never infer a target from this repository's location.

Preserve user changes and existing action-specific authorization. Repair failures caused by the requested change; report unrelated existing failures separately without widening the task or calling them passes. Reuse valid check results. Project development does not require running this harness's tests.

## Native parallel work

Use one agent unless the user requests delegation. A request such as "frontend and backend in parallel" uses native subagents, not the advanced loop/batch/task skills. Agree on the interface and shared-file owner first. Give each worker the objective, target checkout, exclusive write scope, dependencies and relevant acceptance checks; pass a compact task brief instead of the entire chat when possible.

Parallel workers may share a checkout only for disjoint files. A single owner changes contracts, generated files, dependencies and shared configuration. Serialize overlapping edits or use an isolated checkout when necessary. Workers in a shared checkout do not stage or commit. Return concise changes, verification and blockers; keep detailed logs out of the parent context unless needed. The parent integrates and verifies cross-boundary behavior. Keep a short handoff only for long-running work that needs it.

The three `gewuyou-multi-agent-*` skills are explicit advanced protocols. Load them only when the user names a skill or requests that legacy protocol, not merely because work is complex. Native parallel work needs no controller JSON or protocol validation.

## Maintenance and operational tools

Use the numbered-worktree manager only for its existing pool. Preserve legacy leases, locks and PR markers; never re-register or clean existing worktrees as incidental maintenance. Publication and destructive operations retain their action-specific authorization boundaries.

After harness changes run `.venv/bin/python scripts/check.py`; `--project <checkout>` adds optional environment probes. The advanced protocol validator and tests remain maintenance checks, not project-development prerequisites. Exercise publication/destructive helpers only in disposable fixtures. Preserve sources and licenses; never commit credentials, machine configuration or runtime state.
