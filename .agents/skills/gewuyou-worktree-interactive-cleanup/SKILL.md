---
name: gewuyou-worktree-interactive-cleanup
description: Classify and safely clean selected numbered selected workspace worktrees using ancestry, patch-equivalence, dirty-state, lease, and explicit-confirmation evidence.
---

# Worktree Interactive Cleanup

Use the `gewuyou-worktree-manager` skill as lifecycle authority; this skill adds evidence gathering and confirmation for cleanup of user-named `.worktrees/XX` slots. It is based on source revision `66164821c454c37e31626967c0bfb680c8d10777`.


## Inspect And Classify

Run manager `status` and `doctor`, then inspect only the named slots. Record the registered path, task branch, HEAD, upstream, clean/dirty and conflict state, lease lifecycle, and divergence from both the explicit integration ref and the pool base reported by the manager. Treat `pool/NN` and historical `main-NN` as local slot markers.

Classify each task branch:

- `integrated`: `git merge-base --is-ancestor <branch> <integration-ref>` succeeds.
- `equivalent-integrated`: ancestry fails, but every branch-only line from `git cherry <integration-ref> <branch>` is `-`; record patch IDs and matching integration commits.
- `unreleased`: at least one branch-only commit is neither an ancestor nor patch-equivalent.
- `unsafe`: dirty/conflicted, unregistered or non-numbered, branch identity ambiguous, or lease mismatch.

A deleted or gone upstream is not disposal evidence. A current manager lease must also be `release-ready`; historical clean branches may be reported as `legacy-untracked`.

## Confirm, Mutate, Verify

Present the exact slots, branches, integration ref, classification, and intended mutations. Require explicit user confirmation for that cleanup batch, including equivalent histories; reuse existing confirmation for the same target, scope, and risk. Recheck evidence immediately before mutation and ask again only if the proposed batch materially changes.

- For `integrated`, invoke manager `release --worktree <slot> --confirm-integrated <integration-ref>`.
- For `equivalent-integrated`, recheck cleanliness and patch equivalence immediately before mutation. Use manager `release --merged-pr <number> --base <branch>` when a merged PR proves the exact task source. For a legacy-untracked branch with only confirmed patch-equivalence evidence, switch to a detached HEAD at the reported pool base and run manager reconciliation for that slot. Delete the confirmed local task branch only after reconciliation succeeds. For a leased task without release proof, retain the lease and report the needed proof.
- Refuse `unreleased` and `unsafe` slots.
- Run manager `reconcile --confirm <selected-slots>` after release to refresh the confirmed slots.

Verify each selected slot is registered, clean, on its `pool/NN` marker at the reported pool base, and reported `available`. Check branch deletion against the confirmed list and compare unselected worktrees against the initial inventory.
Keep the numbered worktree registrations, administrative metadata, and primary checkout intact.
