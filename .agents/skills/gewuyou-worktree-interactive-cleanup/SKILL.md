---
name: gewuyou-worktree-interactive-cleanup
description: Classify and safely clean selected numbered Aruhaia worktrees using ancestry, patch-equivalence, dirty-state, lease, and explicit-confirmation evidence.
---

# Aruhaia Worktree Interactive Cleanup

Use `$gewuyou-worktree-manager` as lifecycle authority; this skill adds evidence gathering and confirmation for cleanup of user-named `.worktrees/XX` slots. It is based on Graft revision `66164821c454c37e31626967c0bfb680c8d10777`.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Inspect And Classify

Run manager `status` and `doctor`, then inspect only the named slots. Record the registered path, task branch, HEAD, upstream, clean/dirty and conflict state, lease lifecycle, and divergence from both the explicit integration ref and `origin/main`. Never treat `main-XX` as a task branch.

Classify each task branch:

- `integrated`: `git merge-base --is-ancestor <branch> <integration-ref>` succeeds.
- `equivalent-integrated`: ancestry fails, but every branch-only line from `git cherry <integration-ref> <branch>` is `-`; record patch IDs and matching integration commits.
- `unreleased`: at least one branch-only commit is neither an ancestor nor patch-equivalent.
- `unsafe`: dirty/conflicted, unregistered or non-numbered, branch identity ambiguous, or lease mismatch.

A deleted or gone upstream is not disposal evidence. A current manager lease must also be `release-ready`; historical clean branches may be reported as `legacy-untracked`.

## Confirm, Mutate, Verify

Present the exact slots, branches, integration ref, classification, and intended mutations. Require explicit user confirmation for that cleanup batch, including equivalent histories; reuse existing confirmation for the same target, scope, and risk. Recheck evidence immediately before mutation and ask again only if the proposed batch materially changes.

- For `integrated`, invoke manager `release --worktree <slot> --confirm-integrated <integration-ref>`.
- For `equivalent-integrated`, recheck cleanliness and patch equivalence immediately before mutation. Switch to the matching `main-XX` marker at current `origin/main`, unset marker upstream, rebuild declared shared links, then delete only the confirmed local task branch. Never fake an ancestry confirmation.
- Refuse `unreleased` and `unsafe` slots.
- Run manager `reconcile --confirm <selected-slots>` after release to refresh the confirmed slots.

Verify selected slots are registered, clean, on their correct `main-XX`, at current `origin/main`, and reported `available`; verify only the confirmed task branches were deleted and no unselected worktree changed. Never use `git worktree remove`, delete administrative metadata by hand, or modify the primary checkout.
