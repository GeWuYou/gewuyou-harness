# Autonomous task lifecycle

Ordinary implementation requests include bounded acceptance, scoped preparation,
commit, push, PR, verified merge and release of the task's resources. Explicit
task limits override this standing preference; deployment and force push are not
included. A successful agent acceptance does not need duplicate human acceptance.

## Target and runtime

Resolve the workspace once. Use `workspace context --checkout <registered-root>`
and `run --checkout <registered-root>` for task commands and capabilities. This
checks the selected repository identity and Git common directory without changing
the shared default mapping. A task lease has a unique ID independent of its slot.
Runtime capabilities receive that ID as `PREVIEW_TASK_ID`.

Members own resource isolation and lifecycle. Optional adapter `worktree.runtime`
references `status` (check) and `destroy` (service) capabilities on the same member,
both at its root. Without this contract a pooled worktree is not a runtime target.
Status is JSON with `schema: 1`, `checkout`, `task`, `instance` and `status`.
Destroy accepts `--dry-run` (no writes) and `--confirm-instance <instance>` and
returns the same identity plus `planned` or `destroyed`. Missing tools, foreign
ownership and uncertain cleanup must fail. This contract is not a shell template.

## Acceptance and handoff

Define observable task outcomes. For UI changes, use the member's real preview,
match its identity, operate the affected page in the current chat's browser and
verify persistence/permissions when relevant. A screenshot or HTTP health response
alone cannot establish acceptance. Preserve concise evidence outside worktrees.
Record the exact code/input state, observations and gaps; changed inputs invalidate
affected evidence. Browser limitations must remain visible, not substituted by an
unsupported claim. Pure documentation/backend changes use appropriate checks.

Use a product-owned synthetic fixture instead of copying a shared database.
Keep login state isolated; different ports or browser tabs do not isolate cookies.
If human judgment or a required operation is necessary, present the concrete
remaining question, keep the preview available, and mark its tab as a deliverable
or handoff using the available browser API. No automatic expiry. Otherwise stop
services after acceptance while retaining data for PR revisions.

## Publication and release

Use existing commit/push/PR helpers and the member's checks. Reuse evidence only
while its inputs remain applicable. Inspect the complete committed publication
scope and preserve an existing PR's source branch. Resolve issue scope semantically.

`scripts/merge_pr.py <number> --base <branch> --required-context <context>` is a
read-only merge preflight; repeat required contexts for the repository's documented
CI contract. Branch protection contexts are included. Empty, missing or failing
checks, unresolved reviews, draft/conflicting PRs and mismatched source block it.
Update stale base inputs and affected evidence before retrying. `--execute` performs
the repository's default permitted merge with exact head, no force and no remote
branch deletion, then reads back the actual merged state. Do not pass guessed CI
contexts or approvals, bypass protection, or treat queued auto-merge as a merge.

After verified merge, close out the clean task and run manager
`release --merged-pr <number> --base <branch>`. The manager rechecks the remote,
including exact source identity for squash/rebase merges, destroys product-owned
resources, verifies destruction, then recycles the slot. A cleanup failure keeps
the lease and blocks reuse. Retry release to finish an interrupted recycle.
Legacy `--confirm-integrated` remains supported with ancestry proof.

No timer or background daemon is installed. Continue the current delivery until
it finishes or needs attention. On interruption, retain task, PR, evidence and
runtime identities; resume by reconciling actual Git/remote/resource state. Chat
archive does not authorize worktree deletion. Cancelled/unmerged tasks require
an explicit disposition; never discard them through merged-task release.
