# Autonomous task lifecycle

Ordinary implementation requests include bounded acceptance, scoped preparation,
commit, push, PR, verified merge and release of the task's resources. Explicit
task limits override this standing preference; deployment and force push are not
included. A successful agent acceptance does not need duplicate human acceptance.
Read the selected adapter README exposed by `workspace context` for entrypoints
and policy references. Apply current user instructions, then the selected
repository's rules and the authorities it names, then adapter supplements, then
harness defaults. Resolve conflicts in that order, including CI waiting,
monitoring, role handoffs and completion ownership.

## Session startup

At the first authorized action in each root chat, run
`harness.py session start --client <client> --session <native-chat-id>`.
The helper identifies the canonical harness primary through Git metadata and
stores one attempt per client/chat in ignored `.local/` state. It refreshes a
clean primary on the default branch using the shared task-start synchronization
primitive. It preserves unsafe local state and reports skipped/failed attempts
with the actual SHA while the task continues with available local capabilities.
Follow-ups, new tasks in the same chat, resume and compaction reuse the receipt.
An explicitly requested `--retry` makes another attempt.

After an applied update, read the current harness `AGENTS.md` and the canonical
skills already loaded for this task. A receipt describes its check-time source,
while later commands inspect the actual checkout. Other chats may update the
shared primary. Delegated agents inherit the lead's receipt. Plan-only and
explicitly read-only tasks query context and report pending refresh.

## Target and runtime

Each new product task starts with `harness.py workspace start <workspace> --member <member>`.
The adapter's `workspace.default_base_branch` selects the origin branch, defaulting
to `main`. Canonical Git metadata identifies the primary checkout even when the
member mapping or `--checkout` selects a task worktree. The start command locks
that repository, fetches the target and switches/fast-forwards the clean primary
checkout. Its receipt records before/after state and the exact fetched SHA.
Read repository instructions and analyze source at that synchronized baseline.

Staged, unstaged or untracked changes, unfinished Git operations, detached primary
HEAD, an ahead/diverged local target, another worktree holding the target, ignored
file collisions and Git/network failures block the start with observed state.
Existing branches and task worktree contents are retained. A partially completed
switch is reported and can be retried after its blocker is resolved.
Plan-only and explicitly read-only tasks query context and report pending startup
synchronization. Resume/compaction reconcile their current task using context;
each new product task in an existing chat runs start again.

Task worktree lifecycle is shared across agent clients. Keep the session at a
stable checkout, acquire through the harness workflow and selected member's
entrypoint, then pass task checkouts explicitly. After implementation and
acceptance, publication and verified integration, run closeout, release and
end-check. Harness leases, resource destruction and retained receipts establish
completion. Client attachments and worktree UI are optional presentation.

Resolve the workspace at startup. Use `workspace context --checkout <registered-root>`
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

## Harness self-maintenance

Before self-maintenance analysis establish the root chat's session-start receipt.
Additional self-maintenance tasks in that chat reuse its attempt and read the
actual current harness source. For an explicitly requested fresh synchronization
or manual recovery, use
`harness.py workspace start --harness --repo-dir <registered-harness>`,
which synchronizes the canonical primary to `origin/main` with its strict
task-start checks and no product mapping.

Use the worktree manager with explicit `--harness --repo-dir <registered-harness>`
for status, acquire, closeout, release and end-check. The canonical primary root
comes from the Git common directory, and its `.worktrees/NN` pool uses namespace
`harness`, the verified `origin/HEAD` base and eight slots by default. Acquisition
fetches origin and discovers its remote HEAD when the local symbolic reference is
missing. Read-only commands leave that configuration unchanged. The task-start
primitive supports primary synchronization. Session startup owns the once-per-chat
harness attempt; product startup retains its per-task policy. Pool allocation and
recycling retain their existing responsibilities.

Self-maintenance clears inherited product context, including runtime capabilities
and shared links. Provide hosting overrides explicitly to the command; subsequent
helpers in that same self-maintenance context retain its verified origin. PR,
merge and automatic release carry the same mode and namespace. An existing
non-pool self-maintenance checkout remains supported. Pooled queue targets carry
their exact `lease_id` and require the corresponding end-check receipt.

Run the full lifecycle in the repository's native environment. WSL-owned Git
metadata uses WSL Git, Python and locks. Native Windows repositories use native
tools. Existing external worktrees are inventoried separately and retained until
their owning lifecycle and cleanup authorization are established.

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

The responsible session follows the effective project's waiting mechanism through
its required delivery and cleanup outcomes. A project may require a shared
background monitor for in-flight PRs while implementation workers hand off and
finish. Waiting for worker completion notifications and monitoring remote delivery
are separate responsibilities. Use the project's mechanism and assigned owner.
If the effective policy requires returning after
PR creation or one auto-merge confirmation, stop there even when checks are pending
or auto-merge is unavailable: no repeated status/merge-preflight requests, sleeps
to await CI, watch loops or substitute monitors. Report an auto-merge blocker
instead of falling back to polling. Queued auto-merge remains pending delivery.
Retain the exact PR/head, next action, owner, lease and worktree. Reconcile
merge and release only after the policy's permitted later wake-up or user request.
On interruption, retain task, PR, evidence and runtime identities; resume by
reconciling actual Git/remote/resource state. Chat
archive does not authorize worktree deletion. Cancelled/unmerged tasks require
an explicit disposition; never discard them through merged-task release.

## Review requirements

Derive merge approval requirements from the current user-authorized repository
policy and actual remote branch protection. Harness skills impose no fixed
minimum reviewer count or mandatory domain-owner sign-off. Contract analysis
and migration validation remain engineering work with their applicable evidence.
When the user explicitly revokes a policy requirement, update its owning source
and affected references, record the instruction and clear only the hold caused
by that requirement through the lifecycle tools. Recheck current merge inputs.
Other effective holds, blocking review decisions and remote protection still apply.

## Optional queued delivery

[Delivery queues](delivery-queue.md) admit explicitly enrolled tasks to integration
and publication one at a time, while local development can continue. One fixed
coordinator wakes hourly; each owner retains its lease and implementation scope.
Queue state and messages do not grant authority or replace merge/release proof.
When the original responsible conversation cannot be found or recovered, the
queue's [missing-owner fallback](delivery-queue.md#missing-owner-fallback) permits
one dedicated native execution worker per admitted task after authorized rebinding
and delegation. Keep that worker and its checkpoint through merge and resource
release, with the coordinator owning hourly wake-ups and queue actions.
Default lifecycle behavior is unchanged for tasks not enrolled in a queue.

## Completion, resumption and capacity

Task leases record the goal, explicit limits, next action, evidence, PR identity
and final source SHA. `acquire --goal ... --limit prepare-only` records a task
limit; `record --next-action ... --evidence ...` updates the handoff. `record
--hold <necessary human action>` protects a handoff until `--clear-hold`.
Resume the recorded task and inspect its actual diff before acquiring another.
Adding a `record --limit` preserves existing restrictions. Once the user explicitly
resumes that operation, `record --clear-limit no-merge --next-action ...` clears
only that restriction. The command records the instruction; it does not grant it.
Workspace context includes active task goals and next actions without querying
the remote; treat them as task data, not new authorization.

The PR helper associates a successfully created/reused PR with its lease. A local
association failure reports `association_pending` and the actual PR URL; reconcile
that PR rather than creating a duplicate. Verified merge automatically attempts
closeout and release for pooled tasks. A merge can succeed while release remains
pending; report both facts separately.

Manager `audit --remote --json` is a read-only task and delivery inventory.
`--runtime-checkout <registered-root>` also invokes the declared product recovery
capability to distinguish artifacts from unknown/source changes. `recover
[slots...]` previews recovery; `--execute` rechecks and recovers only proven tasks.
Explicit limits, human holds, source changes and uncertain ownership block cleanup.
The audit also lists registered non-pool worktrees. Their source disposition and
resource proof must be established separately; they never consume or bypass a
numbered slot and are never swept merely because they are old.
An inaccessible external checkout is recorded as `external-unavailable` with
unknown changes and its read error. Its registration is retained. Pool status
and completion checks inspect their owned checkouts independently of that external
availability.

Run `end-check --worktree <root> --remote` before claiming complete delivery.
It fails for uncommitted work, unmerged work and incomplete release. Completion
requires an idle slot and a matching retained receipt. Preparation-only tasks
remain resumable rather than being reported as completed delivery.

Local `.local/targets.toml` supports `[workspaces.<id>.worktree]` with
`max_slots = 8` (default) and optional `runtime_checkout` for current recovery
tools. The limit prevents new slots; existing excess slots remain reusable.
Primary and non-pool worktrees are not capacity slots. Acquire reuses the lowest
available slot or creates a capacity-bounded slot. It still fetches origin for the
base, but never audits a hosting platform or recovers another task. Use explicit
`audit --remote` and `recover` commands for maintenance.

Legacy leases retain a version-one backup. Product-owned recovery evidence is
required before introducing a bookkeeping identity; it does not assert ownership
of old resources. A superseded task requires a disposition JSON with `outcome:
superseded`, exact `branch` and `head`, target-contained `replacement`, `reason`
and `evidence`. Recovery keeps the original source in
`refs/task-archives/<namespace>/<lease-id>` and a receipt. Patch equivalence alone
does not prove complete business coverage. Cancellation requires explicit task
authorization, never age-based expiry.
