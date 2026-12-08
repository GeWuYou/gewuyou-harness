---
name: gewuyou-worktree-manager
description: Manage the selected workspace's reusable numbered task worktree pool, or this harness's pool with explicit --harness, through identity checks, leases, acquisition, integration proof, resource cleanup and completion receipts. Use the shared lifecycle across agent clients.
---

# Worktree Manager

Use the deterministic helper for reusable agent worktrees; do not manage the normal lifecycle with ad hoc `git worktree` commands. The selected repository's `AGENTS.md` remains authoritative. This adaptation is based on source revision `66164821c454c37e31626967c0bfb680c8d10777`.


## Pool Model

- New tasks first run `harness.py workspace start` under the [task lifecycle](../../../docs/task-lifecycle.md#target-and-runtime), including its explicit harness mode for self-maintenance. That command owns synchronized primary analysis. This pool manager allocates and recycles task worktrees. Task worktrees own implementation, acceptance and independent PRs; use a temporary integration worktree for combined changes.
- `.worktrees/01`, `.worktrees/02`, and so on are reusable slots. Their local markers are `pool/01`, `pool/02`, and so on. Slots start from and return to the adapter-declared `worktree.base_ref` (for example `origin/test`), falling back to the verified `origin/HEAD`. Use the reported `pool_base_ref` and `pool_base_sha` to identify that baseline.
- The manager recognizes existing `main-NN` markers and migrates them during safe reuse, release, repair, or reconciliation. Conflicting markers, external checkouts holding the marker, and unpublished marker commits require inspection.
- A clean, unleased slot on its marker (or detached) is reusable when resetting it loses no local-only commits: its HEAD is reachable from the current pool base or already contained in a remote-tracking branch, such as the previous base after a repository changes its default base branch. Unpublished local commits keep the slot occupied.
- `acquire` creates the first missing slot lazily; installing this skill or running `status` creates no worktree.
- Pool growth defaults to eight slots. Existing excess slots remain reusable. Remote audit and delivered-task recovery are explicit maintenance commands; acquire never triggers them. Capacity is local policy, not a product branch.
- Operational lease and lock filenames use the adapter-supplied marker prefix under the Git common directory. Keep the prefix stable for an existing pool; never create a second lock domain. They are local metadata and must not be committed or pushed.

## New task branch names

Pass the full name for the current task to `acquire`. Use the name the user
explicitly requests, then the repository's naming rules. Where the repository
has no rule, use a short kebab-case topic with `fix/`, `feature/`, `refactor/`,
`docs/`, `test/`, or `chore/` according to the change. The same rule applies
to every client. `acquire` rejects the `codex/` prefix for new tasks.

## Commands

Keep the session at a stable checkout and pass the task directory explicitly to
commands and workers. Choose Git and the harness Python in the repository's native
environment, including WSL for WSL-owned repositories. Client worktree UI is
optional presentation. Harness leases and receipts establish ownership and completion.

Run through the harness bridge with the selected member; it exports the marker prefix and shared-link mapping. An explicit `--repo-dir` selects a checkout but does not invent a namespace:

```bash
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py status
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py doctor
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py acquire feature/runtime-target
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py closeout
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py release --confirm-integrated <commit-or-ref>
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py repair --confirm 03
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py reconcile --confirm 01 02 03
python3 <harness>/.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py relocate --confirm
```

`status` is read-only; `doctor` includes concrete broken-slot reasons. `acquire` serializes allocation, fetches `origin`, refreshes the lowest clean reusable slot, safely recovers the lowest ancestor marker, or lazily creates the lowest missing slot. Any broken directory/registration evidence or divergent marker blocks allocation. Acquisition preserves other tasks, performs no hosting API calls, and reports capacity exhaustion with explicit audit/recovery instructions.

`acquire` also creates the task's [local space](../../../docs/task-lifecycle.md#local-task-space) under the harness `.local/tasks/<lease_id>/` and prints its `evidence/` and `scratch/` paths. A successful release removes that space except `evidence/`; a failure there is reported without blocking the slot and is retried by `harness.py local clean --released --apply`.

`closeout` requires an acquired, clean task worktree and records its exact HEAD as release-ready. `release` previews first; mutation requires `--confirm-integrated <ref>`, a clean release-ready lease (or explicitly reported legacy-untracked branch), and proof that the task branch is an ancestor of the confirmation ref. It restores `pool/NN` at the resolved pool base and deletes only the local task branch. Release retries use the recorded marker and commit. A release interrupted by an older tool after resource destruction completes on its historical marker, which migrates on the next reuse or reconciliation.

`repair --confirm` restores only a safely recoverable ancestor marker. `reconcile --confirm` refreshes selected clean idle slots, including slots parked on a published previous pool base, to the current pool base. `relocate --confirm` is a one-time guarded move from legacy sibling `<repo>-wt-XX` paths and preflights all affected slots and shared links before mutation.

## Harness self-maintenance

Use the same commands with explicit `--harness --repo-dir <registered-harness>`.
Identity is checked against this harness's Git common directory and registration.
The pool is `<canonical-primary>/.worktrees/NN`, with namespace `harness`, eight
slots and a base from verified `origin/HEAD`.
If that local symbolic reference is missing, acquisition discovers origin's HEAD
after fetching. Read-only commands preserve local configuration.
Self-maintenance clears inherited product runtime, link, base and namespace configuration. Pass hosting overrides
explicitly. PR, merge and automatic release retain that self-maintenance context.
Close out, release and run end-check for a self-maintenance task as for a member.
Existing non-pool worktrees remain external inventory.

## Guardrails

- Record goal, explicit limits and next action with `acquire --goal ... --limit ...` and `record`. A necessary human handoff uses `record --hold <reason>` until resolved; it never expires automatically. An explicitly authorized merge-review hold may use `--hold-scope merge --hold-reference <direct-human-reference>` with a new or retained reason. This permits queue preparation/publication only; merge and release remain blocked. Unscoped holds retain full blocking, and replacing a reason resets its scope unless explicitly supplied again.
- `record --limit` adds to existing limits. Use `record --clear-limit <limit>` only after the user explicitly revokes that restriction; refresh actual PR/CI inputs before resuming. Clearing one limit preserves the others.
- Use `audit --remote --json` to distinguish delivery, source changes and recovery blockers. `recover [slots...]` previews; `--execute` rechecks and recovers only proven tasks. Historical recovery uses `--runtime-checkout <registered-current-tools>`.
- Resolve CI waiting, monitoring and handoff through the [task lifecycle's rule order](../../../docs/task-lifecycle.md). Continue through merge and cleanup when the effective project policy assigns them to this session. A required handoff after PR/auto-merge setup remains pending with its owner, exact PR/head and lease/worktree retained. Follow its stop condition. Before claiming complete delivery, run `end-check --worktree <root> --remote`. Receipts survive slot recycling; incomplete phases remain resumable. See the task lifecycle for explicit superseded/cancelled disposition evidence.

- Keep pool markers local and use the manager to migrate or restore them under the repository-local lock.
- Never release dirty, conflicted, unintegrated, mismatched-lease, or unconfirmed task branches.
- Runtime and browser acceptance are allowed only through verified member-owned isolation and lifecycle capabilities. Pass the selected checkout and task lease; never connect task migrations or fixtures to shared/live services. Without the capability contract, keep the worktree non-runtime.
- Shared links come from the selected workspace adapter through `GEWUYOU_SHARED_LINKS`, with an existing member `.worktree-shared.json` taking precedence when supported. The harness does not prescribe member-specific environment or IDE paths.
- Follow the user's standing autonomous delivery preference and explicit task limits in [task lifecycle](../../../docs/task-lifecycle.md). After confirmed PR merge, close out and use `release --merged-pr <number> --base <branch>`; resource destruction must succeed before the slot is reusable. Interrupted cleanup preserves the lease. Never infer delivery from chat closure.
