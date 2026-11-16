# Gewuyou harness

Use [the architecture map](ARCHITECTURE.md) for ownership,
[workflow evaluation](docs/workflow-evaluation.md) for maintenance evidence and
[agent adapters](docs/agent-adapters.md) for client-specific tool mappings.

When adding, adopting, renaming or changing a skill, follow
[skill authoring](docs/skill-authoring.md) and update the
[task-oriented skill guide](docs/skills.md) with its interface or behavior changes.

This repository contains personal workflow code. A selected product workspace
adapter describes which independent repositories belong together; those
repositories remain the authority for source, contracts, engineering rules,
tests, CI, and release behavior. The harness must stay product-neutral. No project-name-driven branches are
allowed. Adapter data covers composition, relations, capability mappings and
cross-repository workflows; single-repository rules remain in that repository.
Generic capabilities encountering a product exception must take a generic
parameter or defer to its owning repository.

## Workspace boundary

- `python3` in harness commands means the harness Python. Where it does not run
  Python 3 (for example the Windows Store placeholder), use the interpreter that
  `workspace doctor` reports as `HARNESS_PYTHON`; helpers handle locks and UTF-8
  through `scripts/platform_support.py` on every platform.
- At the first authorized action in each new root chat, run
  `python3 scripts/harness.py session start --client <client> --session <native-chat-id>`.
  Use the client's actual conversation identity (Codex exposes `CODEX_THREAD_ID`
  or `CODEX_SESSION_ID`; Claude supplies `session_id`). The command updates a
  clean harness primary on its default branch when a fast-forward is available,
  then records the result under the canonical harness `.local/`. Reuse that
  receipt for follow-ups, new tasks in the same chat, resume and compaction.
  Operational failures preserve local work and report the current SHA while
  work continues with available local capabilities. Retry synchronization with
  `--retry` only when explicitly requested.
- After a harness update, read its current `AGENTS.md` and the canonical
  `SKILL.md` files already loaded for the task. The receipt records check-time
  evidence; inspect the actual current checkout when another chat may have
  updated it. When the native chat id is missing, inspect available client
  context and report that per-chat startup remains unestablished while continuing
  locally.
  Plan-only and explicitly read-only tasks query context and report pending
  refresh. Delegated agents inherit the owning chat's receipt.
- At each new product task, resolve the intended workspace/member and run
  `python3 scripts/harness.py workspace start [workspace] --member <member>`
  before substantive analysis. Explicit user targets take precedence. The command
  synchronizes the canonical primary checkout to the adapter's
  `workspace.default_base_branch`, defaulting to `main`, then reports its exact
  fetched SHA and current instructions. Read those synchronized sources.
  Harness self-maintenance uses the chat's harness refresh receipt.
  `workspace start --harness --repo-dir <checkout>` remains available for an
  explicitly requested fresh synchronization or manual recovery.
  Dirty product primary checkouts, unfinished Git operations, ahead/diverged
  local base branches and product synchronization failures block product startup
  and require a concrete report. Preserve local work and branches.
- Plan-only or explicitly read-only tasks use `workspace context` to inspect
  identity and report pending synchronization. Resume and compaction query context
  and reconcile the existing task; they do not start a new task or switch the
  primary checkout. A new product task in an existing chat runs `workspace start` again.
  Delegated slices inherit the owning task's synchronized baseline; the lead
  supplies its startup receipt before workers inspect their assigned checkouts.
- Read the selected adapter README reported by context before starting work,
  including its entrypoints and links to repository-owned rules. For delivery,
  waiting and handoff decisions, apply current user instructions first, then the
  selected repository's rules and the authorities it names, then adapter
  supplements, then harness defaults. Resolve conflicts in that order. Do not
  infer policy from another task's handoff note.
- Resolve a workspace through `scripts/harness.py` and the ignored local mapping
  in `.local/targets.toml`.
- Never infer a repository from the harness location or a sibling directory.
- Before editing a member, read that member's `AGENTS.md`, applicable nested
  instructions, and only the guidance
  relevant to the task.
- Run commands through the selected member's declared entrypoint. Do not copy
  member rules, source files, contracts, or architecture documents here.
- Reject missing, ambiguous, or self-referential targets before running tools.

## Daily work

Ordinary implementation tasks default to autonomous implementation, bounded
acceptance, commit preparation, commit, push, PR, verified merge and task-resource
release. This is the user's standing workflow preference for the requested scope.
Explicit read-only, plan-only, prepare-only, no-publication or no-merge limits win.
Deployment, releases, force pushes and unrelated cleanup remain separate.
Use that same rule order for CI waiting, monitoring and completion ownership.
The responsible session retains ownership through the authorized delivery and
cleanup outcomes. Prefer native completion events and a task-scoped background
monitor while waiting for workers or remote CI. When no independent work remains,
it may yield and let the running platform handle notification, waiting and
continuation through its native tools. Keep the task's identity, pending work and
next action durable, then reconcile the result on continuation. Follow the
[event waiting procedure](docs/task-lifecycle.md#event-driven-waiting) and the
project's role assignments. Explicit stop/handoff instructions retain the exact
PR/head, owner, next action and task resources for the designated continuation.
Do not ask people to repeat behavior the agent can verify with trustworthy
evidence. Ask only for an unresolved judgment, required human operation/approval,
unobservable acceptance condition or an expansion of scope.

Use task worktrees for implementation and preview; keep the primary checkout as
a stable reference. See [task lifecycle](docs/task-lifecycle.md) for runtime,
browser handoff, merge and recoverable release. Preserve other active tasks.
Allocate and recycle task worktrees through the harness workflow and the selected
member's supported entrypoint. Run from a stable checkout and select task checkouts
explicitly for commands and workers. Clients supply command execution and file
access. Harness leases, resource proofs and receipts determine task ownership and
completion. Client worktree attachments are optional presentation.
For harness self-maintenance, use the manager's explicit `--harness` mode. Its
pool belongs to the canonical primary checkout resolved from the Git common
directory. Run Git, the harness Python and file locks in the repository's native
environment, including WSL for a WSL-owned repository.

Choose the execution approach from the actual change surface and dependencies.
Use [manager mode](.agents/skills/gewuyou-team-lead/SKILL.md) when multiple
independently verifiable outcomes or coordination of shared contracts, write
scopes and delivery dependencies makes delegation worthwhile. Handle small or
tightly coupled work directly with one agent, including small changes spanning
frontend and backend. Use engineering judgment rather than file or requirement
counts. Ordinary parallel requests can use native subagents directly.

Automatic manager selection under this rule, or explicit selection by the user,
authorizes native workers within the current task's scope. Briefly explain the
choice and proceed. Explicit single-agent, no-delegation, read-only and plan-only
limits take precedence. During planning, outline assignments and acceptance;
create or update boards and dispatch implementation workers only when implementation
is authorized. Reconsider the approach when requirements expand. Before switching
an existing task into manager mode, reconcile its changes, worktrees, workers and
PRs and preserve their ownership. The lead plans, dispatches workers to isolated
task worktrees, reviews, delivers and reports, and only it writes the board.

Agree on interfaces, target members, exclusive write scopes, dependencies, and
acceptance checks before dispatching. In manager mode, assign every new source
change to a worker, including tests, generated files, lockfiles, integration
adaptation, conflict resolution and CI repairs. The lead reads critical code,
sets contracts, delegates, reviews and verifies cross-boundary behavior. It owns
conflict-free Git integration, publication and resource lifecycle. Assign
integration edits to the original worker or one integration worker after
reconciling scopes, dependencies and the previous writer.
Workers stage and commit only in their assigned isolated checkout.
Retain changes made by the lead before entering manager mode with their actual
ownership and have an independent reviewer check them before acceptance.
Subsequent edits belong to workers.

For queued delivery, resume the original responsible conversation first. Only
when it cannot be found or recovered, and the user has authorized responsibility
rebinding and delegation, use the delivery queue's
[missing-owner fallback](docs/delivery-queue.md#missing-owner-fallback).
Start one dedicated native subagent when that task is admitted, retain it through
delivery and resource release, then consider the next task. Queue enrollment,
an idle owner or context length alone does not trigger this fallback. An isolated
task worker may prepare, commit and publish its exclusive scope within existing
authorization; the coordinator retains queue control and verifies completion.

## Engineering judgment

Start from the user's goal, current evidence and real constraints; simplifying,
reusing or declining a feature can be the right outcome. Fix demonstrated failure
mechanisms with the smallest sufficient change; evidence determines whether a
local correction or structural change is needed. Distinguish facts, inferences
and unknowns, and scale investigation to complexity, impact and recurrence.
Preserve the request's planning, implementation and delivery boundaries. For
recurring or unexplained failures, feature necessity or consequential design
tradeoffs, use [engineering analysis](.agents/skills/gewuyou-engineering-analysis/SKILL.md)
when deeper analysis is useful; routine edits remain direct.

- Product content serves the current user task. Do not add slogans, repeated
  introductions, AI self-description or implementer-facing explanations without
  task value. Preserve necessary labels, business rules, states, errors, consent
  and action consequences. When an interface is unclear, identify whether naming,
  information hierarchy, interaction or necessary guidance is at fault, then make
  the smallest sufficient change.
- Improve the target task and consider affected user operations, developer
  maintenance and agent execution paths. Protect existing contracts and behavior
  outside the requested change; explain necessary tradeoffs. Not every change
  must improve all three perspectives, and agent convenience does not justify
  unrequested product content or dedicated mechanisms.

## Iteration and commit preparation

- Features, fixes, optimizations and refactors default to implementation and
  observable feedback. Do not routinely add/update automated tests or run check
  plans and gates at the end of each iteration. Report what was observed and
  what remains unverified; a preview is not acceptance.
- A minimal test or probe may run when it directly diagnoses the current
  problem; state its purpose and keep it bounded. Preview startup, necessary
  compilation and code generation may proceed as implementation work. Explicit
  requests for tests, validation or failing-test repair take precedence.
- A request to commit includes preparing the accumulated task-owned changes:
  review the full diff and affected consumers, add/update meaningful tests,
  run repository-owned scoped checks and repair task-caused failures. Reuse
  sufficient existing coverage and still-valid results. Do not weaken checks.
- "Prepare for commit" stops after preparation; satisfaction alone does not
  authorize a commit. Stage and commit only the authorized scope. Ensure test
  evidence applies to the staged content, including partial staging; report a
  concrete blocker when it cannot be established, without staging unrelated work.
- Keep deferred validation with the task, including a short handoff note when
  needed; reconstruct it from the actual diff on resumption. Do not treat it as
  indefinite test debt. Push/PR steps reuse valid evidence rather than rerunning
  checks just because the phase changed. Full acceptance remains in repository CI.

## PR issue linkage

Before pushing, including before PR creation, follow the branch-name preflight
in `.agents/skills/gewuyou-push/SKILL.md`: keep the source branch of an existing
open PR; otherwise check the complete publication scope and rename stale task
branches safely before publishing.

When asked to create a PR, inspect related remote issues, reuse matching issues,
and create issues for uncovered committed work using the target repository's
issue templates and rules. Include closing references only for issues fully
resolved by the PR. Try to assign reused and new issues to the remote user
identified by local Git information; skip and report unresolved identities or
assignment failures. These issue operations are part of the PR creation request,
subject to explicit read-only, preview, or no-issue-creation constraints.
Follow the detailed workflow in `.agents/skills/gewuyou-pr-create/SKILL.md`.

## Core safety

- Keep personal skills repo-scoped; never install them globally or inject them
  into a member repository.
- Keep machine paths, credentials, leases, and runtime state under ignored
  `.local/` or environment variables.
- Harness hooks and helpers are guardrails, not replacements for repository CI.
- Preserve user changes and action-specific authorization. Do not commit, push,
  publish, deploy, or clean a member repository without that operation being
  authorized for the current scope.

## Validation

At commit preparation or explicit validation, run `python3 scripts/check.py` for
harness changes and the manifest checks for changed adapters. Validate changed
skills with skill-creator's `quick_validate.py` and review representative task
behavior; structural validation is not behavioral or performance evidence.
Run the member repository's scoped validation through its declared entrypoints.
Report missing prerequisites and failed checks without presenting them as a pass.
A member must remain independently usable when the harness or adapter is absent.
