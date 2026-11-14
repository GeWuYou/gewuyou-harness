# Local delivery queues

This optional harness capability separates fast local implementation from scarce
integration/CI capacity. It is opt-in and local (Linux, WSL, macOS or native Windows) with Gitea and GitHub providers. It does not
shorten an individual CI job, replace a repository's checks, or authorize deployment.
[Task lifecycle](task-lifecycle.md) remains the delivery authority.

## User entrypoints

In a new task: `Use $gewuyou-delivery-queue; add this task to queue A.`
In the fixed coordinator: `Add this selected PR/task to queue A.`
Either may ask for status, pause/resume or order changes. An enrollment request
explicitly permits necessary control messages between that owner and coordinator;
other actions retain their task-specific authority and restrictions. A queue record
contains provenance, not credentials and not a new permission grant. The agent
must verify the direct human request before recording it.

Each queue has a stable `--queue` ID, a unique alias, a designated conversation
and one native hourly heartbeat. Workers never move timers between conversations.
The heartbeat points here and to the queue ID, rather than copying task histories.

## Missing-owner fallback

Resume the original responsible conversation by its verified ID. An idle,
waiting or context-heavy conversation remains responsible. A native worker is a
fallback only after the conversation cannot be found or recovered and the user
has explicitly authorized responsibility rebinding and delegation for that task.
Reuse authorization already given for the same scope. Keep the lookup evidence,
direct authorization reference and existing restrictions with the task.

Bind queue ownership to an existing conversation through the normal recovery
controls at a safe checkpoint. The native subagent executes for that registered
owner; its agent ID is local execution metadata, never an `owner_thread_id`.
An active admission or uncertain external action must be reconciled before
ownership changes. If the helper cannot perform that transition, retain the
blocker instead of impersonating the missing actor or editing queue JSON.

The coordinator claims the eligible task before starting its dedicated native
subagent. Do not create workers for waiting tasks in advance. Start with a fresh
task context and a bounded handoff, using the native tool's minimal-context option
when available. Include the goal, authorized actions and limits, workspace and
member, exclusive checkout and paths, lease, PR/source/base, claim, evidence
locations, unresolved operations and acceptance/resource-release requirements.
The worker rereads actual source and owning instructions. It follows that task
through base integration, scoped repair, validation, publication, guarded merge
and cleanup. A worker with an exclusive task worktree may stage and commit only
its authorized scope. Other owners retain their checkouts.

The coordinator remains the sole scheduler and queue-control actor for this
fallback. Workers request queue progress and external-action preparation from it;
the coordinator records the intent under its real identity and returns the
operation key and fresh `execute` decision. The worker performs the exact
authorized action once and returns observable evidence for the coordinator's
receipt. Required checks, reviews, holds and the existing merge helper remain
effective. A child report cannot replace independent `complete` proof.

When CI is pending or running, checkpoint and yield until the coordinator's next
authorized hourly wake. The worker creates no timer, watch loop or repeated CI
queries. Resume the same native subagent when available, supplying changed
observations rather than replaying the full history. Persist its ID, task/lease,
claim, current head, evidence, action keys and next step under ignored `.local/`.
That checkpoint supplements the durable queue and member lease.

If the worker is unavailable, first reconcile Git, remote actions and resources,
and establish that the previous worker has stopped writing. Then replace only
that task's execution worker from its checkpoint. Replacement preserves the
registered owner, claim, limits and action journal. Uncertain external outcomes
remain blocked until reconciled.

Retain the worker through verified merge and resource release. Before starting
the next task's worker, independently complete the current admission, or record a
safe block under the existing blocked-skip policy and stop the old worker.
Dependencies and independent-task requirements still apply. This fallback uses
native delegation and existing queue/lifecycle helpers.

## Tool contract

```bash
python3 scripts/delivery_queue.py --queue delivery init --input .local/init.json
python3 scripts/delivery_queue.py --queue delivery status
python3 scripts/delivery_queue.py --queue delivery --revision 0 enroll --input .local/task.json
python3 scripts/delivery_queue.py --queue delivery doctor
```

Runtime files default to the canonical harness checkout's ignored
`.local/delivery-queues/`, shared by harness worktrees. `--state-dir` must remain
under that harness's `.local`. No installation, server or environment secret is
required. The JSON schema is 2, separate from legacy relay schema 1 and existing
workspace/task schemas. Output is structured JSON; failure exits nonzero with
`status: blocked`. Never hand-edit the files.

Every mutation except init requires the revision from the last status. A global
local-file lock, atomic replacement and a revision compare-and-swap prevent lost
updates and cross-queue duplicate PR ownership. Remote reads happen outside the
file lock; a concurrent update makes the stale operation fail before state commit.
Files are durable workflow checkpoints, not distributed transactions with the hosting server.

`init` input:

```json
{"alias":"A","coordinator_thread_id":"existing-coordinator-thread"}
```

Minimal planned `enroll` input (no worktree/PR needed yet):

```json
{
  "id":"new-feature",
  "title":"The explicitly requested feature",
  "actor":"original-owner-thread",
  "owner_thread_id":"original-owner-thread",
  "authorization":{
    "source_thread_id":"human-request-thread",
    "reference":"Direct human message/turn reference and authorized scope",
    "allowed_actions":["notify","implement","publish","merge","cleanup"],
    "limits":[]
  },
  "depends_on":[],
  "independent":false
}
```

Choose `independent: true` only after confirming the task may bypass blocked
predecessors; absence of declared dependencies alone is not that confirmation.
The coordinator is also a valid `actor` for registration. Keep a task's stable ID
when it gains a PR. Another task ID for the same origin/PR resolves to the same
entry only when ownership, target and intent agree; conflicting ownership fails.

A member `target` uses its explicit registered checkout and adapter identity:

```json
{
  "kind":"member",
  "workspace":"selected-workspace",
  "member":"application",
  "checkout":"/absolute/registered/task-worktree",
  "lease_id":"exact-current-task-lease",
  "origin":"https://git.example/team/project.git",
  "repository":"team/project",
  "branch":"feature/task",
  "base":"test",
  "required_contexts":["repository-required-aggregate-context"]
}
```

Resolve these fields through `harness.py workspace context`, the actual lease and
repository CI instructions; do not guess paths/contexts. Use the same explicit
`GEWUYOU_TARGETS_FILE` as the task when needed. Effective task holds and restrictions
are reread before work. A live lease with an explicitly authorized
`hold_scope: merge` permits `ready`, `claim`, `bind-pr`, diagnosis and publication,
but retains its hold reason and blocks merging and resource release. Record this
through the manager with `record --hold-scope merge --hold-reference <direct-human-reference>`;
the hold reason must already exist or be supplied with `--hold`. Never infer a
scope from free text, queue authorization or elapsed time. Unscoped/unknown holds
continue blocking delivery; a replacement reason resets the scope unless explicitly
set again. Other limits and required checks/reviews remain effective.
Required contexts are also rechecked by the existing merge
guard against branch protection. No product-specific branch is built into the queue.

For this harness's own tasks, use `kind: harness`, an explicit Git worktree of this
harness, `runtime: none` and origin/repository/source/base/required contexts.
Pooled self-maintenance targets carry their exact `lease_id` in namespace
`harness`; the queue verifies limits, holds and the release receipt against that
identity. Existing independent harness targets retain their lease-free contract.
Self-maintenance publication/preflight/merge CLIs use explicit
`--harness` with `GEWUYOU_PROJECT_ROOT` (publication/PR) or `--repo-dir` (merge);
they validate this harness Git common directory and registered worktrees. Product
resolution still rejects harness overlaps. Such a target is not mapped as its own product member. This first
version supports harness tasks that own no runtime; unsupported resource
lifecycles fail instead of accepting a cleanup boolean.

## Lifecycle commands

All inputs carry the relevant task ID and actor; admitted worker operations also
carry the `claim` returned by `claim`. The queue does not create threads or agents.

| Command | Input / result |
| --- | --- |
| `ready` | `task`, `actor`, optional initial `target`; clean committed identity and publish authority required; no PR necessary |
| `bind-pr` | `task`, `actor`, positive `pr`; verifies exact clean source/base/repository; makes an unready task ready |
| `activate` | Coordinator `actor` and native automation view fields: `id`, `kind: heartbeat`, `status: ACTIVE`, `interval_minutes: 60`, matching `target_thread_id` |
| `claim` | Coordinator `actor`; selects first eligible ready entry and returns owner and stable claim token |
| `adopt-merged` | Coordinator `actor`, `task`, explicit `target`, positive `pr`, exact `head`, direct `human_reference`; reuses remote merged-source proof and returns a cleanup-only claim for the original owner |
| `tick` | Coordinator `actor`; one live snapshot and next action; no remote write or repeated polling |
| `progress` | `task`, `actor`, `claim`, `phase: base-integrated` or `diagnosed`, `evidence`; verifies actual base or records fresh diagnosis |
| `prepare-action` | `task`, `actor`, `claim` where required, unique `key`, `kind`, `payload`; persists intent before external action |
| `receipt` | `actor`, action `key`, `outcome: confirmed/unknown/not-executed`, native-tool/remote `evidence` |
| `control` | Coordinator `actor`, direct `human_reference`, and `action` described below |
| `complete` | `task`, `actor`, `claim`; independently proves remote merge, released resources and optional CI disposition |

Prepared local work can claim before first push; after the owner publishes through
its normal repository tooling it binds the PR. Existing PR enrollment verifies its
source and auto-readies when clean and permitted. Unready planning tasks consume no
admission. There is at most one admitted task per queue; local development outside
that stage can proceed independently. Manual/unenrolled Git pushes cannot be
technically prevented by this helper; don't claim runner-level enforcement.

Before a worker publishes, it must check its current claim and prepare the publish
operation. The queue serializes cooperating owners, not arbitrary external actors.
If another actor changes the target branch, normal merge + affected revalidation
is required. Never reset a task or force-push to preserve an old CI result.

The helper calls the existing `merge_pr.readiness` before recommending a merge;
it never copies the required-check/review rules. The owner then calls the existing
merge helper with the exact intended target and required contexts. That helper
rechecks immediately before its write. Normal publication and PR creation keep
using their owning skills/tools. No queue command performs remote writes.

`tick` next actions: `publish-and-bind-pr`, `integrate-base`, `wait-ci`, `diagnose`,
`guarded-merge`, `cleanup`, or `attention`. Pending CI is quiet; an actual failed
job is diagnosable even when other jobs are running. Missing/skipped/cancelled
checks do not pass. An unchanged failure fingerprint for two rounds without new
evidence becomes attention. `progress diagnosed` resets this only with new evidence.
Remote reruns still need explicit action authority; automatic retry count is zero.

### External action journal

A publish payload contains exact `head` and `branch`. A merge payload contains exact
`head` and `base_sha`. A notify payload contains `target_thread_id` and the bounded
control message. A cancellation payload contains `run_id`. `key` is a stable
caller-selected operation ID, reused after interruption for that same intent.

Only a newly persisted `execute: true` is permission to attempt the already
authorized external action once. A repeated key returns `execute: false`; a changed
payload with that key fails. A crash before or after the remote call is therefore
uncertain, not automatically retried. The agent reads the target conversation,
branch/PR or exact CI run before recording the receipt. If native evidence cannot
resolve a message outcome, ask for human reconciliation rather than resending.
Confirmed receipts cannot be rewritten. Unknown/prepared actions block admission
and completion until reconciled; `not-executed` requires actual evidence and a new
operation key for a later authorized attempt. This is not an exactly-once promise.

### Controls and recovery

`control` actions: `pause-queue`, `resume-queue`, `reorder` (every task ID exactly
once), `block`/`pause-task`/`remove` (`task`, retained `reason`), `resume-task`,
`rebind` (blocked/unready task; explicit `owner_thread_id`, `target`, authorization),
`rebind-coordinator` (existing `new_thread_id`, verified `old_timer_stopped`), and
`cancel-policy`. Record the relevant direct request or already approved policy as
`human_reference`; do not ask again for ordinary transitions it already authorizes.

A blocked task retains its evidence, is not successful, and its dependents wait.
Only explicitly independent eligible tasks can bypass it. Unresolved external
operations cannot be skipped to free a slot. Pause stops new publication/dispatch,
but already-started effects must still be reconciled. Do not revoke a worker that
may still be operating; establish a safe checkpoint first. Rebinding a coordinator
requires no admitted/in-flight task, resets to draft, and requires a fresh verified
heartbeat activation. No deletion age or timer expiry authorizes takeover.

Only the member's live manager end-check and exact retained lease/source receipt
can establish release. After a pool slot returns to its marker, completion uses
the recorded source identity, never the marker as the PR head. A reused slot or
missing owner stays blocked. A harness-only task with no runtime needs a clean
checkout and actual remote merged-source proof; archive its native worktree only
after recording completion. No supplied `complete: true` can substitute for proof.

### External merge before binding

An externally merged PR may still belong to an unready, unbound entry. With a
direct human recovery instruction, the coordinator uses `adopt-merged` to bind
its exact original target/PR/head and admit it to `cleanup_pending`. The original
lease, branch, clean source, repository/base, remote merge and target ancestry
must still match. Another admission, unfinished dependency, uncertain operation,
changed owner/target or live hold blocks recovery. Existing publication limits
remain effective; the command performs no push/merge, bypass or hold removal.

A human confirmation of an already completed merge may resolve a stale review
handoff for cleanup. The original owner records that actual instruction with its
lifecycle tools; it must not fabricate historical approvals. A missing or reused
lease needs separate operator recovery. A failed resource end-check leaves the
entry pending and its dependents waiting. After original-owner release, `complete`
still independently verifies the retained exact lease/source receipt. Recovery
never turns a supplied completion boolean into delivery proof.

### Optional exact-merge CI cancellation

Off by default. `control cancel-policy` requires existing `cancel-merge-ci`
authority and `policy: {branch, workflow, human_reference}`. Branch must equal the
task's target; workflow is its repository-declared filename. After remote merge
and resource proof, `complete` returns matching runs or keeps a pending phase if
none are visible yet. This applies to the last task too.

For each still-active candidate, prepare one `cancel-merge-ci` action. The helper
re-reads repository-scoped run identity: exact merge commit, target branch, push
event and workflow. Use a supported native cancellation action, not a guessed API
endpoint. Do not delete history, alter triggers or cancel source/deployment runs.
Record the native result, then run `complete` again for remote terminal readback.
Already-terminal runs retain their actual conclusion, including failure. Cancelled
means cancelled, never passed. Resource proof is checked again before completion.

## Existing relay migration

Use `import-preview` with `{source_path}` first; it never writes the old relay or
queue. It inventories remaining owners, their PRs, old ACTIVE timer IDs and the
full source digest. It does not infer authority from the legacy JSON.

Import into an empty **draft** queue using `import-relay` with `source_path`, the
preview's `source_digest`, and explicit enrolled `bindings` for every remaining
original owner. Provide real targets/leases, dependencies, direct authorization
references and any separately authorized cancellation policies. Completed records
remain verbatim in the preserved legacy snapshot, not unverified new dependency
successes. Historical unknown timing/count metrics stay unknown.

At the original active owner's acknowledged safe checkpoint, verify the new
coordinator timer ACTIVE while its queue is still draft; stop the exact old timers
through native tools and verify stopped. Only then call `activate` with that native
`automation` snapshot, `owner_checkpoint_ack`, `stopped_automation_ids`, and original
`source_digest`. Activation also checks the source task-position digest hasn't
advanced; ordinary timer-stop bookkeeping may differ. If work advanced, reconcile
and recreate the draft import rather than force activation. Preserve the old file
for audit; never roll back actual merged work on a migration failure.

This implementation does not automatically migrate a live queue during delivery.

## Validation and measurements

`python3 scripts/check.py` includes deterministic queue tests. These cover concurrent
CAS, both intake entrypoints, publish-before-PR, action ambiguity, permission holds,
base/head changes, blocked bypass, proof-based completion, cancellation identity,
and safe migration. They use fake remotes and never publish benchmark changes.

State records queue/ready/admission/completion timestamps, observed CI run IDs,
verified base-integration count, human intervention count, retained events and
resource residue (`null` until proof). CI repeats can be inspected from recorded
run IDs; timings not observable from these snapshots remain unknown. Compare
before/after only with matching real observations via the existing
[workflow evaluation](workflow-evaluation.md); no speedup is asserted by this change.

## Design references

The design follows [OpenAI harness engineering](https://openai.com/index/harness-engineering/)
for legible state and enforceable feedback, [merge queue admission](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)
for fresh-base validation, and [idempotent request identities](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)
for uncertain external effects. These are design references, not substitutes for
this repository's authority or a claim of native Gitea merge-queue support.
