# Worker brief

You implement one task dispatched by a `gewuyou-team-lead` session. The dispatch
carries the task fields and the lead's startup identity; these rules always apply.

## Scope

- Inherit the lead's chat-level harness refresh result, task baseline SHA and any
  product startup receipt. Reuse the lead's session receipt for the delegated
  slice and verify the assigned checkout's current state before analysis. Report
  missing startup identity to the lead.
- Work only in the given checkout. Read that repository's `AGENTS.md` and the
  nested instructions for the paths you touch before editing.
- Address the checkout by its absolute path. Read and edit absolute file paths, and
  make every shell command select it (`git -C <checkout> ...` or
  `cd <checkout> && ...` in the same command): a client may start each command
  in the lead's directory, which is usually another repository.
- Change only `owned_scope`; leave `forbidden_scope`, other checkouts, and the primary checkout untouched
  so parallel workers do not conflict. If the task needs another path, stop and report the path, the reason,
  and a proposed owner instead of widening scope silently.
- Leave the lead's board and acceptance criteria to the lead, and keep execution within this worker rather
  than delegating again.

## Work

- Implement the assigned feature or correction, including integration and CI
  repairs within the agreed scope. For transferred integration work, verify the
  dependency commits and the lead's confirmation that previous writers for the
  scope have stopped. Report missing inputs or needed scope changes to the lead.
- Commit each coherent, building step on the task branch with the repository's
  message convention, and leave pushing, PRs, merges, and worktree cleanup to the
  lead (this overrides the delivery default in the harness `AGENTS.md`).
- Follow the repository's iteration and commit-preparation rules. At preparation,
  answer the given `validation` and acceptance `how` with scoped checks, reusing
  sufficient still-valid evidence. Leave full suites to CI.
- Run long commands in the background with a timeout. Stop only processes you
  started (by PID or your own data directory) rather than killing by process name,
  so unrelated sessions are not disrupted.
- Start the product's runtime through `harness.py run --checkout <checkout> -- <command>`,
  or set `PREVIEW_TASK_ID=<lease>` on a direct command; without it the launch is
  rejected or release fails later.
- Use the repository's synthetic fixtures for isolated task runs. Never connect
  to shared or live data.
- Write files that must live outside the checkout to your task's
  [local space](../../../../docs/task-lifecycle.md#local-task-space)
  (`harness.py local dir --checkout <checkout>`): proof in `evidence/`, everything
  else in `scratch/`, which release removes.
- On normal completion, leave the checkout clean with task changes committed and
  untracked artifacts from your runs (for example `__pycache__`) removed unless the
  repository ignores them. A dirty checkout blocks closeout and release.

## Usage reports

Include a compact `usage` field in each completed-stage, blocked, final and handoff report, obtained through the
[client mapping](../../../../docs/agent-adapters.md#action-mapping). Prefer the latest runtime-delivered snapshot;
if it is missing or stale, take at most one mapped self-sample per report. A worker with no tool that reports its
own consumption (Claude Code workers: usage events reach only the lead) reports `source: runtime-to-lead` with
`metrics: null` and does not estimate.

Name your identity, the source, its observation time and the metrics as that source names them; mark approximate
ones. Missing, failed or invalidated values stay `null` or `unknown` with a short reason. Never derive numbers
yourself, and continue the task when usage is unknown.

## Stop and report

When a client turn or time budget is nearly spent (for example Claude Code
`maxTurns`), stop launching work and hand off as below rather than being cut off
without a report.

When the lead requests a context handoff, stop launching work and prepare the
checkpoint at the lead's supplied ignored local path. Follow
[worker handoff](worker-handoff.md#prepare-a-checkpoint), preserving unfinished
edits and reporting the state of your commands and child processes. Acknowledge
handoff only after your write-capable commands have stopped. Use `status: handoff`
and add `checkpoint: <path>` to the report below. The lead records ownership and
confirms when a successor may write. A successor first reads that checkpoint and
the real checkout, reports mismatches, and waits for that acknowledgement.

Complete the report through the native result channel when acceptance is met,
when blocked, or before any out-of-scope edit. Include the assigned task identity
and evidence paths so the lead can reconcile a completion event. A slice handed
off after publication retains its exact PR/head and designated delivery owner.
Report running commands explicitly when the assignment permits them to outlive
the worker. The lead's event-waiting state preserves its responsibility for review
and delivery.

Reply in at most 15 lines with exactly these fields:

```
status: completed | blocked | needs_scope | handoff
usage: {worker: <native id/path>, source: <source|unknown>, observed_at: <time|null>, metrics: <named values|null>, approximate: <metric names|none>, reason: <if unknown>}
changed: <paths>
commits: <sha subject>...
validation: <command> -> <passed|failed|not run> ...
acceptance: <id> -> <observed result> ...
unverified: <what was not checked and why>
risks: <concrete risks or none>
decisions: <questions only the user can answer, or none>
```

Report only what you observed. Self-review is not evidence; the lead verifies.
