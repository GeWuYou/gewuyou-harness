---
name: gewuyou-worktree-manager
description: Manage Aruhaia's reusable numbered agent worktree pool with guarded status, diagnosis, acquisition, closeout, release, repair, reconciliation, and relocation commands.
---

# Aruhaia Worktree Manager

Use the deterministic helper for reusable agent worktrees; do not manage the normal lifecycle with ad hoc `git worktree` commands. Root `AGENTS.md` remains authoritative. This adaptation is based on Graft revision `66164821c454c37e31626967c0bfb680c8d10777`.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Pool Model

- The primary checkout is the developer's integration and review workspace and is never switched, reset, or released by this manager.
- `.worktrees/01`, `.worktrees/02`, and so on are reusable slots, not task identities. Their local-only markers are `main-01`, `main-02`, and so on.
- `acquire` creates the first missing slot lazily; installing this skill or running `status` creates no worktree.
- Each acquired task uses one unique branch matching `(feature|fix|refactor|docs|chore|build|ci)/<lowercase-kebab-topic>`.
- Operational leases, lock files, and marker ownership retain legacy `aruhaia-worktree-manager` names under the Git common directory. They are local metadata and must not be committed or pushed.

## Commands

Run from any checkout of the repository:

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

`status` is read-only; `doctor` includes concrete broken-slot reasons. `acquire` serializes allocation, fetches `origin`, refreshes the lowest clean reusable slot, safely recovers the lowest ancestor marker, or lazily creates the lowest missing slot. Any broken directory/registration evidence or divergent marker blocks allocation.

`closeout` requires an acquired, clean task worktree and records its exact HEAD as release-ready. `release` previews first; mutation requires `--confirm-integrated <ref>`, a clean release-ready lease (or explicitly reported legacy-untracked branch), and proof that the task branch is an ancestor of the confirmation ref. It then restores `main-XX` at current `origin/main` and deletes only the local task branch.

`repair --confirm` restores only a safely recoverable ancestor marker. `reconcile --confirm` refreshes selected clean idle slots. `relocate --confirm` is a one-time guarded move from legacy sibling `<repo>-wt-XX` paths and preflights all affected slots and shared links before mutation.

## Guardrails

- Never push or manually delete `main-XX` markers, bypass the repository-local lock, or edit leases by hand.
- Never release dirty, conflicted, unintegrated, mismatched-lease, or unconfirmed task branches.
- Numbered worktrees are non-runtime environments: do not start backend/frontend servers, Compose stacks, browser QA, or long-running processes there.
- Do not apply live migrations or state-changing database operations there. Static validation, tests, builds, code generation, and `docker compose config` are allowed when they do not target live services.
- Shared links come from the harness `profiles/aruhaia/worktree-shared.json`, with an existing project `.worktree-shared.json` taking precedence for compatibility; every listed entry is optional and limited to `.env`, `backend/.env`, `frontend/.env.development`, `.idea`, and `.run`.
- Final merge or cherry-pick remains developer-controlled unless the user explicitly authorizes the exact integration operation.
