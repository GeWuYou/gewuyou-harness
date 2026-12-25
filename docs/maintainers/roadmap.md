# Evolution roadmap

> **NON-NORMATIVE — DO NOT AUTO-READ.** This document records future maintenance
> direction for this personal harness. Stage 2 and Stage 3 describe unimplemented
> ideas, not existing CLI features or active requirements. Do not read or implement
> items from this file unless the user explicitly asks to plan or build them. It
> does not add runtime rules, alter adapter schema 1, or override `AGENTS.md` and
> repository-owned policies.

## Guiding principles

- **Product-neutral core**: Keep personal project topology in private adapters
  under ignored `.harness-adapter/` and machine paths/state in ignored
  `.local/`. Never branch core code on product names.
- **Fail-closed, small composable primitives**: Prefer focused, deterministic
  CLI helpers over monolithic frameworks or background daemons. Default to
  dry-run for destructive operations and require explicit authorization.
- **Single source of truth across clients**: Keep durable state (leases,
  boards, delivery queues, local task spaces, receipts) in plain JSON/TOML so
  Codex, Claude Code, Antigravity, and future clients share one lifecycle
  without vendor lock-in.
- **Low context tax**: Promote new operational rules only for demonstrated
  failures, and retire rules that newer models or deterministic tooling make
  unnecessary.

## Stage 1: Complete workspace lifecycle control plane (implemented)

Close every remaining manual gap in local multi-repository operations so
onboarding, daily work, triage, and offboarding are symmetric and scriptable:

- **Workspace offboarding (`workspace remove`)**: Safe, layered removal
  covering unbind, `.claude/settings.local.json` pruning, `.local/` cleanup,
  declared runtime destruction, local checkout removal, and adapter-mode
  handling (including `--all` shorthand with full safety guards).
- **Workspace onboarding & defaults (`workspace add` / `workspace default`)**:
  Scaffold `.harness-adapter/<workspace>/` from repository inspection (remote,
  hosting provider, default branch, public entrypoints), bind `.local/targets.toml`,
  sync client directory permissions, and run `workspace doctor`.
- **Global health cockpit (`harness status`)**: One read-only command (with
  `--json` and `--no-size`) summarizing all configured workspaces (ok / dirty /
  missing / invalid / active leases), open manager boards and pending human
  decisions, open delivery queues, `.harness-adapter/` Git sync status, `.local/`
  disk usage, and client setup drift.
- **Lifecycle closure & hygiene**:
  - Explicit board closure/archival (`board.py close` / `archive`) so
    empty or abandoned boards do not remain permanently open in `local reset`.
  - Soft disk-usage reminder (`GEWUYOU_LOCAL_WARN_BYTES`, default 2 GiB) when
    reclaimable `.local/` scratch/unowned files cross the threshold.
  - Adapter-collection status (`adapter status`) and machine bootstrap
    (`workspace bootstrap`) helpers so a new machine restores repository bindings
    and client setup cleanly.
- **Hosting provider parity**: Extended [hosting](../hosting.md) with a GitLab
  provider (`glab`) alongside Gitea and GitHub so merge preflight, PR/MR binding,
  and CI diagnosis share one boundary.

## Stage 2: Cross-client shared-state local cockpit (mid-term)

Build optional, zero-daemon presentation layers over the existing local truth
sources (`targets.toml`, `leases.json`, `board.json`, `delivery-queues/`,
`tasks/<lease_id>/evidence/`):

- Read-only TUI or client-native side-pane app (such as an MCP App) showing
  pool slot occupancy, active preview instances, board requirements/tasks,
  pending human decisions, before/after screenshot pairs, and delivery queue
  state.
- No generated HTML snapshots: they duplicate `harness status --json` and the
  board CLI, go stale between runs, and contradict the Markdown-only rule in
  [reporting](../reporting.md#format).
- Preserve strict separation between read-only views and explicit CLI-backed
  mutations; switching AI clients never loses task ownership or progress.

## Stage 3: Self-measuring personal engineering OS (long-term)

Turn [workflow evaluation](workflow-evaluation.md) and
[skill source maintenance](skill-sources.md) into a lightweight, evidence-backed
improvement loop:

- **Golden sandbox evaluations**: Run representative tasks in disposable
  repositories with fake remotes whenever `AGENTS.md` or skills change,
  comparing measured first-feedback latency, repeated reads/checks, scope
  compliance, and token usage across clients (extending trace grading beyond
  Codex and Claude Code).
- **Incident-to-eval feedback & rule garbage collection**: Convert recurring
  real-world agent mistakes into minimal rules paired with regression cases,
  and periodically prune instructions that no longer earn their context cost.
- **Clean three-layer reuse**: Keep the open-source core, private adapter
  collection, and machine-local `.local/` cleanly separated so the harness stays
  easy to maintain, share, and reproduce across operating systems.
