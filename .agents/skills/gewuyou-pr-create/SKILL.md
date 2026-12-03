---
name: gewuyou-pr-create
description: Create or reconcile the current selected workspace Gitea or GitHub pull request through an idempotent helper. Use after the legal task branch is safely pushed; do not use for implicit commits, pushes, or unguarded auto-merge.
---

# PR Create

Use this skill for requested PR operations or the user's standing autonomous delivery workflow. Explicit task limits win. The selected repository's `AGENTS.md` remains authoritative. This adaptation is based on source revision `66164821c454c37e31626967c0bfb680c8d10777`.


Apply the [current review requirements](../../../docs/task-lifecycle.md#review-requirements)
when preparing delivery. Creating or reconciling a PR adds no separate minimum
approval count or mandatory domain-owner reviewer.

## Prepare Evidence

1. Read the selected adapter README from `workspace context` for entrypoints and policy references. Choose delivery, CI waiting and handoff using the [task lifecycle's rule order](../../../docs/task-lifecycle.md), applying current user instructions, repository rules and their named authorities, adapter supplements, then harness defaults. Inspect the branch, upstream, status, merge-base diff, commits, changed modules, the member root `AGENTS.md`, relevant repository documentation, and actual validation results.
2. Require a pushed branch following the repository's naming policy. Apply [Push's branch-name preflight](../gewuyou-push/SKILL.md#branch-name-before-publication) before an authorized preparatory push: preserve a branch with an open PR, otherwise correct a stale task name before publication. If push is not authorized, report the prerequisite rather than pushing implicitly. Detached HEAD and the repository default branch are rejected. The base comes from an explicit override, adapter mapping, or repository default.
3. Determine the committed scope from the current branch's commits relative to the selected PR base and its merge-base diff. Exclude uncommitted changes and unrelated history. Complete the issue workflow below before finalizing the PR description.

## Resolve Issues Before Creating The PR

Use the [issue-plan helper contract](references/issue-plan.md) when executing the
workflow below. It provides paginated inventory, template validation, retry
reconciliation and a unified issue/PR dry-run; semantic matching remains your decision.

A PR creation request includes the issue creation, linkage, and assignment described here for the same target and committed scope. Explicit read-only, preview, or no-issue-creation instructions take precedence. Diagnosis alone does not authorize remote writes. For a read-only or dry-run workflow, inspect and report proposed issue operations without creating or assigning issues or updating the PR; the helper's `--dry-run` does not guard separate issue API calls.

1. Resolve the target repository from its selected `origin` and query its remote issues through the repository's declared entrypoint and selected hosting provider. Inspect explicit commit references, titles, bodies, and acceptance requirements against the actual diff; keyword similarity alone is insufficient. Follow pagination as needed to cover candidates, distinguish issues from PRs, and inspect closed issues for duplicate detection. A query failure is not evidence that no matching issue exists: report the blocker before creating issues or publishing the PR. Clarify ambiguous matches rather than guessing; do not automatically reopen closed issues or create duplicates of them.
2. Reuse matching issues. For each independent problem or requirement in the committed scope that has no issue, prepare one issue; multiple commits for the same requirement share an issue. Read the target project's applicable issue templates and contribution rules, choose the appropriate template, and fill it with supported facts, expected behavior, and acceptance criteria. Do not invent reproduction steps or test results. If no template exists, use a concise background, problem or requirement, expected result, and acceptance criteria. Ask for specific missing mandatory information when the template cannot be completed truthfully.
3. Recheck remote issues immediately before creating each missing issue. Reuse an issue created by an earlier attempt; after an uncertain API outcome, reconcile remote state before retrying. If required issue creation fails or is explicitly prohibited, report the unresolved coverage and blocker rather than silently publishing an incomplete PR. Preserve successfully created issue URLs so a later retry can reuse them.
4. For both reused and new issues, try to identify the requesting user's remote account from the current repository's effective Git `user.email` and `user.name`, using this branch's commit identities as supporting evidence. Do not assume every commit author, a similar display name, or the authenticated API account is that user. Add the account only when the match is unambiguous and the account is assignable; preserve existing assignees and avoid duplicate assignment. Missing or ambiguous identity, unavailable lookup, or assignment failure is non-blocking: skip it and report why.
5. Include each fully resolved issue once on its own line as `Closes #123` in the authored PR description. For an issue only partially resolved, use an ordinary reference such as `Refs #123` and explain the remaining work. Do not promise automatic closure: it depends on the remote platform's configuration and target-branch rules. Do not manually close issues as part of this workflow.

Write the evidence-based PR description to a temporary file outside the repository, following [reporting](../../../docs/reporting.md) mapped into the repository's PR template: conclusion, before, change, after, verification and risks, with the issue references and material compatibility or deployment risks. Scale detail to the change and repository template; omit empty optional sections and unsupported claims. Screenshot pairs may reference local evidence images: the helper publishes them through an adapter `evidence-upload` capability, otherwise replaces them with text notes, and reports the result as `evidence`; a missing image or failed upload blocks the PR write. Reuse still-valid results according to the member's validation guide. Pass the references through `--description-file` so they land in the helper's managed description region; do not write reserved markers or replace human content outside that region.

The agent owns issue matching and resolution judgments. The PR helper executes
an explicit issue plan; authorization comes from the task and standing workflow,
not from the helper. Explicit preparation-only or no-merge limits remain binding.

## Reconcile Through The Helper

The helper dynamically discovers `owner/repo` from the selected `origin`, reads repository metadata through the hosting boundary, and creates or updates one Gitea or GitHub pull request. It reuses one matching open PR and fails closed on ambiguity. It owns only its adapter-namespaced description and metadata marker regions, preserving human or reviewer content elsewhere.

```bash
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --dry-run --description-file /tmp/gewuyou-pr-description.md
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md --format json
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md --json-output /tmp/gewuyou-pr.json
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --base main --description-file /tmp/gewuyou-pr-description.md
```

The helper uses the adapter-mapped base, otherwise the repository default. `--base` and `--title` are explicit overrides, so `--base main` deliberately targets `main`. `--description-file` is required and rejects empty text or reserved markers.

Automatic merge is opt-in through `--enable-auto-merge --confirm-automerge`;
existing task authorization determines whether to use those flags. The provider
pins the exact head and performs one readback. Report `enabled`, `queued`,
`merged` or `blocked` separately from PR publication. An unsupported server or
failed setup retains the actual PR URL and task binding.

Within authorized autonomous delivery, publication continues with
[event-driven waiting](../../../docs/task-lifecycle.md#event-driven-waiting) on the
exact PR/head. Persist the delivery owner and monitor, consume terminal CI events,
and route failures to task-owned repair. Use the separate
[verified merge helper](../../../scripts/merge_pr.py) and
[task release workflow](../../../docs/task-lifecycle.md) to reconcile and complete
the remaining delivery. Explicit limits and repository-required role handoffs
retain their named continuation owner. Queued auto-merge remains pending until
actual merge and resource release are verified.

Pooled tasks automatically bind the verified PR to their lease. If publication
succeeds but binding fails, preserve the returned PR URL and reconcile it; do not
create another PR. The merge helper attempts task release after verified merge;
report `task_release: pending` separately and resume it before claiming completion.

Report whether the PR was created, reused, updated, dry-run only, or blocked, with its URL and head/base or concrete diagnostic. Include reused or created issue URLs, closing versus partial references, and assignment results or skip reasons; distinguish proposed dry-run actions from completed operations. The helper never commits or pushes. Existing PR authorization remains valid within the same target, scope, and risk; merging and auto-merge remain separate actions.

## Harness self-maintenance

For this harness repository itself, use explicit `--harness`, `--base` and
`GEWUYOU_PROJECT_ROOT` pointing to its actual task worktree. The helper validates
the same harness Git common directory and registration, and uses the `harness`
managed marker namespace. This is not a product adapter or permission to treat
other repositories as harness targets. Product invocation remains unchanged.
The explicit mode also selects namespace `harness` for task leases and locks and
clears inherited product configuration. Pass hosting overrides explicitly. Pooled
self-maintenance tasks bind their PR and retain this mode through automatic
release and end-check; independent existing checkouts remain supported.
