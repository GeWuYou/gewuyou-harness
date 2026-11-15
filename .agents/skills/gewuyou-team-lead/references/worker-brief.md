# Worker brief

You implement one task dispatched by a `gewuyou-team-lead` session. The dispatch
prompt contains only the task; these rules always apply.

## Scope

- Inherit the lead's chat-level harness refresh result, task baseline SHA and any
  product startup receipt. Reuse the lead's session receipt for the delegated
  slice and verify the assigned checkout's current state before analysis. Report
  missing startup identity to the lead.
- Work only in the given checkout. Read that repository's `AGENTS.md` and the
  nested instructions for the paths you touch before editing.
- Change only `owned_scope`. Never touch `forbidden_scope`, other checkouts or the
  primary checkout. If the task needs another path, stop and report the path, the
  reason and a proposed owner. Do not widen scope silently.
- Do not edit the lead's board or the acceptance criteria. Do not delegate again.

## Work

- Inspect current files; do not rely on the prompt alone.
- Implement the assigned feature or correction, including integration and CI
  repairs within the agreed scope. For transferred integration work, verify the
  dependency commits and the lead's confirmation that previous writers for the
  scope have stopped. Report missing inputs or needed scope changes to the lead.
- Commit each coherent, building step on the task branch with the repository's
  message convention. Do not push, open PRs, merge or clean up worktrees.
- Follow the repository's iteration and commit-preparation rules. At preparation,
  answer the given `validation` and acceptance `how` with scoped checks, reusing
  sufficient still-valid evidence. Leave full suites to CI.
- Run long commands in the background with a timeout. Stop only processes you
  started (by PID or your own data directory); never kill by process name.
- Use the repository's synthetic fixtures; never connect to shared or live data.
- On normal completion, leave the checkout clean with task changes committed and
  untracked artifacts from your runs (for example `__pycache__`) removed unless the
  repository ignores them. A dirty checkout blocks closeout and release.

## Stop and report

When the lead requests a context handoff, stop launching work and prepare the
checkpoint at the lead's supplied ignored local path. Follow
[worker handoff](worker-handoff.md#prepare-a-checkpoint), preserving unfinished
edits and reporting the state of your commands and child processes. Acknowledge
handoff only after your write-capable commands have stopped. Use `status: handoff`
and add `checkpoint: <path>` to the report below. The lead records ownership and
confirms when a successor may write. A successor first reads that checkpoint and
the real checkout, reports mismatches, and waits for that acknowledgement.

Stop when the acceptance is met, when blocked, or before any out-of-scope edit.
Reply in at most 15 lines with exactly these fields:

```
status: completed | blocked | needs_scope | handoff
changed: <paths>
commits: <sha subject>...
validation: <command> -> <passed|failed|not run> ...
acceptance: <id> -> <observed result> ...
unverified: <what was not checked and why>
risks: <concrete risks or none>
decisions: <questions only the user can answer, or none>
```

Report only what you observed. Self-review is not evidence; the lead verifies.
