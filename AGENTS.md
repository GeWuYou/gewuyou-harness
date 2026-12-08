# Gewuyou harness

Use [the architecture map](ARCHITECTURE.md) for ownership, [workflow
evaluation](docs/workflow-evaluation.md) for maintenance evidence and [agent
adapters](docs/agent-adapters.md) for client-specific tool mappings.

When adding, adopting, renaming or changing a skill, follow [skill authoring](docs/skill-authoring.md) and
update the [task-oriented skill guide](docs/skills.md) with its interface or behavior changes.

This repository contains personal workflow code. A selected product workspace adapter describes which
independent repositories belong together; those repositories remain the authority for source, contracts,
engineering rules, tests, CI, and release behavior. The harness must stay product-neutral. No
project-name-driven branches are allowed. Adapter data covers composition, relations, capability mappings
and cross-repository workflows; single-repository rules remain in that repository. Generic capabilities
encountering a product exception must take a generic parameter or defer to its owning repository.

## Workspace boundary

- `python3` in harness commands means the harness Python; where it cannot run Python 3 (for example the
  Windows Store placeholder), use the interpreter `workspace doctor` reports as `HARNESS_PYTHON`.
- At the first authorized action in each new root chat, run `python3 scripts/harness.py session start
  --client <client> --session <native-chat-id>` and reuse its receipt for follow-ups, new tasks in the same
  chat, resume, compaction and delegated agents; a missing native chat id reports startup as unestablished
  while continuing locally. At each new product task, run `python3 scripts/harness.py workspace start
  [workspace] --member <member>` before substantive analysis — explicit user targets take precedence — and
  read the command's synchronized baseline; dirty, unfinished or diverged local state blocks startup with a
  concrete report and preserved local work, and self-maintenance reuses the chat receipt or explicit
  `workspace start --harness --repo-dir <checkout>` for a fresh sync. Plan-only or explicitly read-only
  tasks use `workspace context` instead to report pending synchronization rather than starting or switching
  checkouts; delegated slices inherit the owning task's synchronized baseline. See [session
  startup](docs/task-lifecycle.md#session-startup) and [target and
  runtime](docs/task-lifecycle.md#target-and-runtime).
- Read the selected adapter README reported by context before starting work; do not infer policy from
  another task's handoff note. For delivery, waiting and handoff decisions, resolve conflicts in order:
  current user instructions, then the repository's rules and named authorities, then adapter supplements,
  then harness defaults.
- Resolve a workspace through `scripts/harness.py` and the ignored local mapping in `.local/targets.toml`;
  never infer a repository from the harness location or a sibling directory.
- Before editing a member, read that member's `AGENTS.md` and the nested instructions relevant to the task.
  Run commands through its declared entrypoint; do not copy member rules, source files, contracts, or
  architecture documents here.
- Reject missing, ambiguous, or self-referential targets before running tools.

## Daily work

Ordinary implementation tasks default to autonomous delivery — bounded acceptance, commit preparation,
commit, push, PR, verified merge and task-resource release — per the user's standing workflow preference;
explicit read-only, plan-only, prepare-only, no-publication or no-merge limits win, and deployment,
releases, force pushes and unrelated cleanup stay separate. The same rule order governs CI waiting,
monitoring, completion ownership and handoff: the responsible session retains ownership through delivery and
cleanup, prefers native completion events and a task-scoped monitor, and retains the exact PR/head, owner,
next action and task resources for any designated continuation, per [event-driven
waiting](docs/task-lifecycle.md#event-driven-waiting). Do not ask people to repeat behavior the agent can
verify with trustworthy evidence; ask only for an unresolved judgment, required human operation/approval,
unobservable acceptance condition or scope expansion. Use task worktrees for implementation and preview,
keeping the primary checkout a stable reference and allocating/recycling them through the harness workflow
and the selected member's entrypoint while preserving other active tasks (the manager's explicit `--harness`
mode for self-maintenance); leases, resource proofs and receipts — not client worktree attachments —
determine task ownership and completion. Choose a [task branch name](.agents/skills/gewuyou-worktree-manager/SKILL.md#new-task-branch-names)
before acquiring a worktree. See [task lifecycle](docs/task-lifecycle.md) for runtime, browser
handoff, merge and recoverable release.

Choose the execution approach from the actual change surface and dependencies: use [manager
mode](.agents/skills/gewuyou-team-lead/SKILL.md) when multiple independently verifiable outcomes or shared
contracts, write scopes and delivery dependencies make delegation worthwhile; handle small or tightly
coupled work, including small frontend/backend changes, directly with one agent, using engineering judgment
rather than file or requirement counts; ordinary parallel requests can use native subagents directly.
Automatic or explicit selection authorizes native workers within the task's scope; explicit single-agent,
no-delegation, read-only and plan-only limits take precedence, and reconsider the approach when requirements
expand. In manager mode, assign every new source change — tests, generated files, lockfiles, integration and
CI repairs included — to a worker with an exclusive, agreed-before-dispatch scope; workers stage and commit
only in their own checkout, and the lead reads critical code, reviews, verifies cross-boundary behavior,
owns conflict-free Git integration, publication and resource lifecycle, and alone writes the board. See the
team lead's [selection and transition](.agents/skills/gewuyou-team-lead/SKILL.md#selection-and-transition),
[responsibilities](.agents/skills/gewuyou-team-lead/SKILL.md#responsibilities) and
[dispatch](.agents/skills/gewuyou-team-lead/SKILL.md#dispatch) sections.

For queued delivery, resume the original responsible conversation first; only when it cannot be found or
recovered, and the user has authorized responsibility rebinding and delegation, use the delivery queue's
[missing-owner fallback](docs/delivery-queue.md#missing-owner-fallback). Queue enrollment, an idle owner or
context length alone does not trigger this fallback.

## Engineering judgment

Start from the user's goal, current evidence and real constraints; simplifying, reusing or declining a
feature can be the right outcome. Fix demonstrated failure mechanisms with the smallest sufficient change —
evidence determines whether a local correction or structural change is needed — distinguishing facts,
inferences and unknowns, and scaling investigation to complexity, impact and recurrence. Preserve the
request's planning, implementation and delivery boundaries. For recurring or unexplained failures, feature
necessity or consequential design tradeoffs, use [engineering
analysis](.agents/skills/gewuyou-engineering-analysis/SKILL.md) when deeper analysis is useful; routine
edits remain direct.

- Product content serves the current user task. Do not add slogans, repeated introductions, AI
  self-description or implementer-facing explanations without task value; preserve necessary labels,
  business rules, states, errors, consent and action consequences. When an interface is unclear, identify
  whether naming, information hierarchy, interaction or necessary guidance is at fault, then make the
  smallest sufficient change.
- Improve the target task and consider affected user operations, developer maintenance and agent execution
  paths. Protect existing contracts and behavior outside the requested change, explaining necessary
  tradeoffs; not every change must improve all three perspectives, and agent convenience does not justify
  unrequested product content or dedicated mechanisms.

## Iteration and commit preparation

Apply the [testing standard](docs/testing.md) when choosing a test layer, handling a failure or
reporting regression evidence.

- Features, fixes, optimizations and refactors default to implementation and observable feedback; do not
  routinely add/update automated tests or run check plans and gates at the end of each iteration. Report
  what was observed and what remains unverified — a preview is not acceptance.
- A minimal test or probe may run when it directly diagnoses the current problem; state its purpose and keep
  it bounded. Preview startup, necessary compilation and code generation may proceed as implementation work,
  but explicit requests for tests, validation or failing-test repair take precedence.
- A request to commit includes preparing the accumulated task-owned changes: review the full diff and
  affected consumers, add/update meaningful tests, run repository-owned scoped checks and repair task-caused
  failures, reusing sufficient existing coverage and still-valid results. Do not weaken checks.
- "Prepare for commit" stops after preparation; satisfaction alone does not authorize a commit. Stage and
  commit only the authorized scope, ensuring test evidence applies to the staged content including partial
  staging; report a concrete blocker when it cannot be established, without staging unrelated work.
- Task final reports, board reports and PR descriptions follow [reporting](docs/reporting.md): Markdown,
  conclusion first, then before, change and after, verification and open items, with paired screenshots
  side by side; repository templates and rules override it.
- Keep deferred validation with the task, including a short handoff note when needed, and reconstruct it
  from the actual diff on resumption rather than treating it as indefinite test debt. Push/PR steps reuse
  valid evidence instead of rerunning checks just because the phase changed; full acceptance remains in
  repository CI.

## PR issue linkage

Before pushing, including before PR creation, follow the branch-name preflight in
`.agents/skills/gewuyou-push/SKILL.md`: keep the source branch of an existing open PR; otherwise check the
complete publication scope and rename stale task branches safely before publishing.

When asked to create a PR, inspect related remote issues, reuse matches, and create issues for uncovered
committed work; include closing references only for issues fully resolved by the PR, and try to assign
reused and new issues to the identified remote user, skipping and reporting unresolved identities or
assignment failures. These issue operations are part of the PR creation request, subject to explicit
read-only, preview, or no-issue-creation constraints. Follow the detailed workflow in
`.agents/skills/gewuyou-pr-create/SKILL.md`.

## Core safety

- Keep personal skills repo-scoped; never install them globally or inject them into a member repository.
- Keep machine paths, credentials, leases, and runtime state under ignored `.local/` or environment
  variables.
- Harness hooks and helpers are guardrails, not replacements for repository CI.
- Preserve user changes and action-specific authorization. Do not commit, push, publish, deploy, or clean a
  member repository without that operation being authorized for the current scope.

## Validation

At commit preparation or explicit validation, run `python3 scripts/check.py` for harness changes and the
manifest checks for changed adapters. Validate changed skills with skill-creator's `quick_validate.py` and
review representative task behavior; structural validation is not behavioral or performance evidence. Run
the member repository's scoped validation through its declared entrypoints. Report missing prerequisites and
failed checks without presenting them as a pass. A member must remain independently usable when the harness
or adapter is absent.
