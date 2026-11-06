---
name: gewuyou-delivery-queue
description: Enroll an explicitly selected task or PR in a local Gitea delivery queue, coordinate hourly CI follow-up and recover interrupted delivery without transferring code ownership.
---

# Delivery Queue

Use this repository-scoped skill for an explicit queue request. Discovering a PR,
opening this skill, or ordinary implementation does not enroll anything.

A fixed coordinator owns one hourly heartbeat and admission order. Each original
owner keeps its worktree, lease, code, validation and resource responsibilities.
This is a small delivery protocol, not the advanced multi-agent controller.
Resume the original responsible conversation whenever it is available. Only for
an owner that cannot be found or recovered, after explicit user authorization to
rebind responsibility and delegate, use the
[missing-owner fallback](../../../docs/delivery-queue.md#missing-owner-fallback).
The coordinator starts one dedicated native subagent for the admitted task and
resumes that worker until verified delivery and resource release. Start the next
task's worker only after the current admission is completed or safely blocked
under the queue's existing skip policy.

## Enter from either conversation

- In a task conversation, identify this task and the named queue; enroll it and
  notify the coordinator once. This is the preferred intake path.
- In the coordinator conversation, inspect the explicitly selected task/PR and
  its original owner before enrolling. Do not scan and take over unrelated PRs.
- If multiple queue aliases match, ask which one. Thread titles are display text,
  never identities. Do not create a new conversation implicitly.

Use [the queue protocol](../../../docs/delivery-queue.md) for JSON inputs, commands,
operator recovery and safe legacy import. The helper is
`scripts/delivery_queue.py`; run it from the harness, not through a member mapping.
Member implementation commands still use their declared harness bridge.

Follow the [current review requirements](../../../docs/task-lifecycle.md#review-requirements).
A revoked policy requirement is resolved through its source and lifecycle hold.
Queue enrollment does not introduce a reviewer-count or domain-owner gate.

## Before registration

Read harness/workspace/member instructions and inspect actual task identity.
Record a direct human authorization reference and allowed actions. Queue state
cannot grant authority, erase a hold, or override read-only/no-push/no-merge limits.
An explicit enrollment request permits only necessary queue control messages
between this owner and the selected coordinator, alongside already authorized
implementation/publication actions. Do not post to other people or services.
An explicitly recorded `hold_scope: merge` permits queue readiness and publication
while preserving its reason and blocking merge/resource release. Use the manager
to record scope and direct human authorization; never infer scope from hold text.
Unscoped or unknown hold scopes retain the original blocking behavior.

A planned task may enroll without a target or PR and stays unready. A prepared
local task can become ready before its first push. Bind the real PR after normal
publication; an existing clean matching PR becomes ready automatically when task
limits permit. Reuse existing commit, push and PR skills for their operations.

## One scheduler, one admitted task

The coordinator creates/reuses one native hourly heartbeat for this queue; workers
do not create timers. Verify the native automation view before `activate`.
Keep its prompt short: queue ID, canonical harness location, this skill and tick
instructions. The durable queue, not an ever-growing prompt, carries checkpoints.

Each wake:
1. Read `status` and the actual owner/lease; run one `tick` with the current revision.
2. If no task is admitted, `claim` the first eligible ready task. Dependencies must
   be done; skipping a blocked predecessor requires an explicitly independent task.
3. Use `prepare-action` before notifying, publishing, merging or cancelling CI.
   A returned `execute: false` means reconcile, never resend blindly.
4. The owner normally merges the real intended base, resolves scoped conflicts,
   validates changed inputs and normally publishes. Preserve its PR source branch.
5. Pending/running CI: end quietly until the next hour. Do not poll continuously.
   Current-head failures: owner diagnoses and repairs within scope. Remote reruns
   require their own authority; cancellation is not a successful check.
6. Only `guarded-merge` permits calling the existing merge helper; revalidate there.
   Never replace required checks/reviews with a green badge or supplied receipt.
7. After actual merge, the owner releases only its own resources and uses manager
   closeout/release/end-check. `complete` independently verifies the retained proof.

If the same failure persists for two rounds without new repair/diagnostic evidence,
escalate and retain the reason. The enrolled blocked-skip policy can authorize the
coordinator's `control block`; do not repeatedly ask for an already authorized
routine transition. An unknown external outcome must be reconciled first.

## Ownership and exceptions

For a PR merged outside the queue before binding, use `adopt-merged` only after
verifying the direct human recovery instruction and original owner/lease. It
reuses exact remote merged-source proof and admits cleanup only; it neither
clears a hold nor claims missing historical reviews. The original owner resolves
any superseded hold from the actual user instruction, then performs normal
resource release. `complete` still requires the exact lease/source receipt.
Do not keep a confirmed external merge in a wait-for-open-PR loop.

- Run `progress` to record verified base integration or new diagnostic evidence.
- Pause prevents new dispatch/publication; an already started external action must
  still be reconciled. Never revoke an active owner and start another silently.
- An absent/deleted owner requires explicit rebinding to an existing conversation
  before the missing-owner fallback. Reuse a direct authorization already given
  for the same tasks. A native worker ID does not replace `owner_thread_id`.
- Changed origin, changed branch or a reused lease still blocks the task; worker
  replacement cannot repair that identity mismatch.
- Optional merge-CI cancellation defaults off. When explicitly enabled, only after
  resource proof, match repository + exact merge SHA + target branch + push event
  + workflow; re-read before native cancellation and acknowledge its real result.
  The helper itself never cancels/deletes runs or alters workflows.
- Preserve the original relay while using `import-preview`. For cutover, obtain
  the current owner's safe-checkpoint acknowledgment, verify the new coordinator
  heartbeat ACTIVE, stop old timers through native tools, then activate the draft.
  Never let both protocols advance the same task. No source conversation must be
  recreated; unresolved authority still requires a real human decision.

Notify only on material failure, completion or necessary human action. On complete
queue exhaustion, delete its native heartbeat and retain state/receipts. Blocked
or planned work remains resumable; do not label an unfinished queue delivered.
