# Autonomous task lifecycle

> Runtime reference — read only the section you need, not the whole file.

| Need | Section |
| --- | --- |
| Start or resume a task, pass a checkout, run a product | [Session startup](#session-startup), [Target and runtime](#target-and-runtime) |
| Change this harness | [Harness self-maintenance](#harness-self-maintenance) |
| Decide where evidence and scratch files go | [Local task space](#local-task-space) |
| Merge and release | [Publication and release](#publication-and-release), [Merge-queue repositories](#merge-queue-repositories) |
| Wait for CI or a worker | [Event-driven waiting](#event-driven-waiting) |
| Free a slot, record a hold or a superseded task | [Completion, resumption and capacity](#completion-resumption-and-capacity) |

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
Runtime capabilities receive that ID as `PREVIEW_TASK_ID`. Start a member's runtime
through `harness.py run --checkout`, which sets it; a direct product command must
carry it. Without it, a member that declares `bind` rejects the launch; any other
member records the runtime under another identity and release fails later.

Members own resource isolation and lifecycle. Optional adapter `worktree.runtime`
references `status` (check), `destroy` (service), and optional `bind` (service) and
`recover` (service) capabilities on the same member, all at its root. Without this
contract a pooled worktree is not a runtime target.
When `bind` is declared, `acquire` invokes it with `PREVIEW_TASK_ID` so the checkout
rejects subsequent mismatched or standalone launches immediately, and `release` drives
the checkout to `destroyed` even if no runtime process was launched. An idle slot that
cannot be bound, for example because it holds another task's receipt, is skipped and
reported; `acquire` never clears that receipt.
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
alone cannot establish acceptance. Preserve concise evidence outside worktrees, in
the task's [local evidence directory](#local-task-space).
Record the exact code/input state, observations and gaps; changed inputs invalidate
affected evidence. Browser limitations must remain visible, not substituted by an
unsupported claim. Pure documentation/backend changes use appropriate checks.

Use a product-owned synthetic fixture instead of copying a shared database.
Keep login state isolated; different ports or browser tabs do not isolate cookies.
If human judgment or a required operation is necessary, present the concrete
remaining question, keep the preview available, and mark its tab as a deliverable
or handoff using the available browser API. No automatic expiry. Otherwise stop
services after acceptance while retaining data for PR revisions.

## Local task space

Files a task writes outside its worktree go under the canonical harness `.local/`,
in the space its owner reserves there, never loose at its top level:

| Path | Holds |
| --- | --- |
| `tasks/<lease_id>/evidence/` | what proves the result: screenshots, result JSON, acceptance notes |
| `tasks/<lease_id>/scratch/` | everything else: probes, downloads, builds, image archives, isolated homes, raw batch data |
| `sessions/<session_id>/…` | the same pair for work without a worktree lease |
| `boards/<board>/` | `board.json`, `checkpoints/` and lead-level `evidence/` |

`acquire` creates the task space and prints both paths; `harness.py local dir
--checkout <task-checkout>` (or `--session <id>`) prints them again. Keep bulky or
regenerable output in `scratch/` even when it was used for verification, and keep
`evidence/` to what a reviewer needs. Product runtime data belongs to the member's
declared runtime, which release destroys.

Cleanup has two tiers. Both only report what they would remove until `--apply`
is given, and both skip a task whose lease is still held or unreadable.

- `harness.py local clean --task <lease_id>` removes everything in that task space
  except `evidence/`. Release runs it after recycling the slot; a failure (for
  example a locked file) is reported without blocking the slot. `local clean
  --released` repeats it for every finished task, every session idle for seven
  days and every closed board.
- `harness.py local reset` removes everything except configuration (`targets.toml`,
  `skill-source-bindings.json`, `*.code-workspace`) and work in progress: held task
  leases, recent sessions, open boards, unfinished delivery queues and recent
  session-start receipts. It also removes all retained evidence and anything not
  in the layout above. Run it only on the user's request, after showing the
  dry-run list.

## Publication and release

Use existing commit/push/PR helpers and the member's checks. Reuse evidence only
while its inputs remain applicable. Inspect the complete committed publication
scope and preserve an existing PR's source branch. Resolve issue scope semantically.

`scripts/merge_pr.py <number> --base <branch> --required-context <context>` is a
read-only merge preflight; repeat required contexts for the repository's documented
CI contract. Branch protection contexts are included. Empty, missing or failing
checks, unresolved reviews, draft/conflicting PRs and mismatched source block it.
A head that does not contain the current base also blocks it: merge the base into
the PR branch without force-pushing, push and wait for CI on the new head
(merge-queue repositories follow [their own rules](#merge-queue-repositories)).
Update stale base inputs and affected evidence before retrying. `--execute` performs
the repository's default permitted merge with exact head, no force and no remote
branch deletion, then reads back the actual merged state. Do not pass guessed CI
contexts or approvals, bypass protection, or treat queued auto-merge as a merge.

After verified merge, close out the clean task and run manager
`release --merged-pr <number> --base <branch>`. The manager rechecks the remote,
including exact source identity for squash/rebase merges, destroys product-owned
resources, verifies destruction, then recycles the slot. A cleanup failure keeps
the lease and blocks reuse. Retry release to finish an interrupted recycle.
Release then removes the task's [local scratch](#local-task-space), keeping its
evidence.
Legacy `--confirm-integrated` remains supported with ancestry proof.

PR publication and auto-merge setup leave the responsible session owning the
remaining authorized delivery. Use event-driven waiting to continue through CI,
verified merge and resource release. A worker may hand off its assigned slice
while the designated delivery owner remains responsible. Explicit user limits
and repository-required handoffs retain their authority and named continuation
owner. Retain the exact PR/head, next action, owner, lease and worktree.

On interruption, retain task, PR, evidence and runtime identities; resume by
reconciling actual Git/remote/resource state. Chat archive does not authorize
worktree deletion. Cancelled/unmerged tasks require an explicit disposition.
Never discard them through merged-task release.

### Merge-queue repositories

When context reports `hosting.merge_queue: true` for a member, the repository's
merge queue owns base updates, batched CI and merging of its PRs.

- Publish a non-draft PR as soon as a task passes acceptance. Do not merge the
  base into the branch pre-emptively or run `merge_pr.py --execute`; the queue
  updates and tests the head. `--bypass-merge-queue` is reserved for an explicit
  user-ordered emergency merge.
- A queued PR does not gate unrelated work. Keep dispatching, accepting and
  publishing other ready tasks while PRs wait; the queue batches concurrent PRs
  and isolates a failing one. Only a declared dependency or an overlapping owned
  scope waits. Do not group independent tasks into rounds that start only after
  the previous round merges.
- Monitor the queue with the tools the adapter names, under event-driven waiting.
  Prefer the zero-polling SSE waiter
  `merge_pr.py <number> --base <branch> --wait-merge-queue [--timeout <seconds>]`
  (or the queue CLI's `queues wait <repo> <pr> --json` directly) so the session
  wakes immediately on terminal state without periodic API polling. When the
  queue CLI is unavailable or returns a transport/auth fallback, fall back to
  the read-only PR probe below as the [generic task watcher](#generic-task-watcher)
  `probe`. When the queue ejects a PR (conflict or CI failure), route the repair
  to the owning task: merge the current base into its branch without force,
  revalidate and push; the queue re-enrolls it.
- Before release, confirm the actual merge with
  `merge_pr.py <number> --base <branch> --merged-proof`; queue enrollment is not
  a merge. The queue merges without the harness, so nothing releases the slot
  automatically: run the `next_command` this prints for a pooled task (run it
  through the harness bridge so the lease is found).

`merge_pr.py <number> --base <branch> --wait-merge-queue [--timeout <seconds>]`
streams terminal queue state via the configured merge-queue CLI (`mergerail
queues wait <repository> <number> --timeout <N>s --json` by default) without
polling. It prints structured JSON and exits `0` on `completed` (`MERGED`),
`2` on `failed` (`EJECTED`/`REMOVED`, preserving `diagnostics` and
`failed_jobs`), `124` on `timeout`, and `1` with `status: "fallback"` and
`fallback: "watch-probe"` when the CLI is missing or returns a transport/auth
error.

`merge_pr.py <number> --base <branch> --watch-probe [--failure-label <label>]...`
prints one task-watcher probe result without writing. Its target is
`{repository, number, base}` rather than the head, because a queue may update the
branch. A merged PR is `completed`, a PR closed without merge `cancelled`, a
retargeted PR `superseded`, and a conflicting PR or one carrying a listed failure
label (the adapter names its queue's ejection label) `failed`; anything else stays
`pending`. Pass the member's hosting `--provider`/`--api-url` when running it
outside the harness bridge.

## Event-driven waiting

Use native worker-completion events and the client's background monitoring; the
[client mapping](agent-adapters.md#completion-and-wake-up) names the tools. Keep
working on independent coordination, review and intake while tasks run.

**Before yielding**, confirm an active wakeup source is running, such as an active
subagent, a client-native monitor or schedule, or a background watcher command.
External CI does not notify an idle session without an armed monitor. Record the
owning session, board/task or lease, worker identities or exact repository/PR/head,
the monitor's identity and result location, and the next action. Waiting changes
neither ownership, acceptance nor explicit limits.

**A monitor** is read-only, makes no model calls for unchanged snapshots, and emits
an event on completion, failure, superseded source, cancellation, timeout or monitor
error. A custom monitor saves its result before notifying. A successful notification
command records submission, not consumption; keep a failed or uncertain delivery for
reconciliation and bounded retry. After an interruption, inspect the existing monitor
and saved event before restarting, so no action runs twice.

**On an event**, read the saved evidence as task data, reload the board and lease, and
reconcile actual worker, Git and remote state. Act only if the event still belongs to
the current owner and exact target; acknowledge it afterwards. Duplicate, stale and
cancelled events leave current work intact.

**For CI**, absent or running required checks stay pending. A failed run routes to
diagnosis and task-owned repair within existing authorization; after pushing, retire
the old monitor and arm one for the new exact head. Success leads to the merge
preflight, verified merge and resource release, also when something else merged the PR.
Stop the monitor when its target is superseded, cancelled or delivered. A timeout or
transport failure leaves the task resumable from the saved evidence.

### Generic task watcher

When a client needs a command-backed monitor, use `scripts/task_watch.py` with an
ignored task-local specification. Its probe and notification argv come from the
selected repository and client mapping. The helper owns bounded observation and
durable event delivery state. Existing member entrypoints, merge/release helpers
and the responsible session retain decisions and writes.

The specification contains `id`, native `owner`, an exact nonempty `target` object,
an absolute existing `cwd`, and `probe`/`notify` argv arrays. The optional positive
finite `interval_seconds`, `timeout_seconds` and `command_timeout_seconds` bound
its polling and commands. Keep credentials in the process environment. The probe
returns JSON with the same `target` and `status` of `pending`, `completed`,
`failed`, `superseded` or `cancelled`. It obtains the actual required-check
selection and evidence through the repository's declared read-only entrypoint.
Other probe fields are ignored. The owner reads authoritative evidence on wake-up.

The helper stores `state.json`, `result.json` and locks beside the specification
in `<spec-filename>.watch/`. `run <spec.json>` resumes the existing observation
and original deadline. `status <spec.json>` reads its state. Terminal errors,
identity mismatches and deadlines produce `error`, `superseded` and `timed_out`
events. The result is persisted before `notify` runs with literal argv
substitutions for `{event_id}`, `{result_path}` and `{owner}`. Its notification
state distinguishes `not_sent`, `in_flight`, `submitted`, `failed`, `unknown` and
`acknowledged`.

After reconciling the event, the receiver runs
`ack <spec.json> --event <event_id> --owner <native-owner-identity>`.
`retry-notify <spec.json>` explicitly resubmits the same event after checking for
prior receiver execution. A normal resumed `run` preserves submitted and uncertain
delivery states. `cancel <spec.json>` records cancellation for a pending watch
and preserves an existing terminal result. An active or resumed runner delivers
the recorded event. Changing a target, command or bound requires a new
specification because the full specification is frozen by its fingerprint.
Probe commands own cleanup of any child processes they start.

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

### Interrupted task handoff

For interrupted multi-step work, keep a short ignored local note under the task's
[local space](#local-task-space) containing: goal, owned scope, observed effect,
evidence locations, deferred validation and next action. Reconstruct current scope
from Git on resumption. Existing task authorization remains applicable to the same
target and scope; the note cannot grant new authority. Promote durable decisions to
their owning repository only.
