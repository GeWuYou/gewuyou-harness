# Gewuyou harness

## Reading boundary

- **Product tasks (default)**: Follow this file (skip `## Harness self-maintenance`), the selected adapter
  `README.md`, and the member repository's `AGENTS.md` (including nested instructions). Load
  `.agents/skills/*/SKILL.md` and runtime references (`docs/task-lifecycle.md`, `docs/reporting.md`,
  `docs/testing.md`, `docs/agent-adapters.md`, `docs/delivery-queue.md`, `docs/hosting.md`) only when
  needed. **Do not read** harness maintenance, architecture, adapter-schema, roadmap, evaluation, human
  catalog, or provenance files (`README.md`, `docs/skills.md`, `docs/maintainers/*`, `SOURCE.json`,
  `skill-sources.json`) during a product task unless the user explicitly asks about harness or adapter
  setup.
- **Harness self-maintenance**: When the task modifies `gewuyou-harness` itself or a workspace adapter,
  follow `## Harness self-maintenance` below. Treat current source code, tests, and normative docs as
  truth; never treat `docs/maintainers/roadmap.md` or design rationale as current requirements or
  implemented capabilities unless explicitly requested.

A selected product workspace adapter describes which independent repositories belong together; those
repositories remain the authority for source, contracts, engineering rules, tests, CI, and release
behavior. Use [agent adapters](docs/agent-adapters.md) only when mapping client-specific tools.

## Workspace boundary

- `python3` in harness commands means the harness Python; where it cannot run Python 3 (for example the
  Windows Store placeholder), use the interpreter `workspace doctor` reports as `HARNESS_PYTHON`.
- **Session startup**: At the first authorized action in each new root chat, run
  `python3 scripts/harness.py session start --client <client> --session <native-chat-id>` and reuse its
  receipt across follow-ups, new tasks in the same chat, resume, compaction, and delegated agents. If no
  native chat id is available, report startup as unestablished while continuing locally.
- **Product and self-maintenance startup**: At each new product task, run
  `python3 scripts/harness.py workspace start [workspace] --member <member>` before substantive analysis
  (explicit user targets take precedence) and read the synchronized baseline. Dirty, unfinished, or
  diverged local state blocks startup with a concrete report so local work stays preserved. Self-maintenance
  reuses the chat receipt, or runs explicit `workspace start --harness --repo-dir <checkout>` for a fresh
  sync.
- **Read-only, plan-only, and delegated contexts**: Plan-only or explicitly read-only tasks use
  `workspace context` instead, reporting pending synchronization without starting or switching checkouts.
  Delegated slices inherit the owning task's synchronized baseline. See [session
  startup](docs/task-lifecycle.md#session-startup) and [target and
  runtime](docs/task-lifecycle.md#target-and-runtime).
- Read the selected adapter README reported by context before starting work rather than inferring policy
  from another task's handoff note. For delivery, waiting, and handoff decisions, resolve conflicts in
  order: current user instructions, then the repository's rules and named authorities, then adapter
  supplements, then harness defaults.
- Resolve a workspace through `scripts/harness.py` and the ignored local mapping in `.local/targets.toml`
  rather than inferring a repository from the harness location or a sibling directory, so checkout targeting
  stays deterministic.
- Before editing a member, read that member's `AGENTS.md` and the nested instructions relevant to the task.
  Run commands through its declared entrypoint, and keep member rules, source files, contracts, and
  architecture documents in the member repository so they do not drift from their authoritative source.
- Reject missing, ambiguous, or self-referential targets before running tools.

## Daily work

- **Delivery default**: Ordinary implementation tasks default to autonomous delivery — bounded acceptance,
  commit preparation, commit, push, PR, verified merge, and task-resource release — per the user's standing
  workflow preference. Explicit read-only, plan-only, prepare-only, no-publication, or no-merge limits take
  precedence; deployment, releases, force pushes, and unrelated cleanup remain separate.
- **CI waiting and handoff**: The same rule order governs CI waiting, monitoring, completion ownership, and
  handoff. The responsible session retains ownership through delivery and cleanup, prefers native completion
  events and a task-scoped monitor, and preserves the exact PR/head, owner, next action, and task resources
  for any designated continuation, per [event-driven waiting](docs/task-lifecycle.md#event-driven-waiting).
- **Evidence before asking**: Verify behavior directly when trustworthy evidence is available. Ask the user
  only for an unresolved judgment, required human operation or approval, unobservable acceptance condition,
  or scope expansion. When asking, give the options in terms the user can judge — what each changes, its
  cost and risk — with a recommendation, rather than handing over a code-level choice.
- **Task worktrees**: Use task worktrees for implementation and preview so the primary checkout stays a
  stable reference and other active tasks remain undisturbed. Allocate and recycle them through the harness
  workflow and the selected member's entrypoint (or the manager's explicit `--harness` mode for
  self-maintenance). Leases, resource proofs, and receipts — not client worktree attachments — determine
  task ownership and completion. Choose a [task branch name](.agents/skills/gewuyou-worktree-manager/SKILL.md#new-task-branch-names)
  before acquiring a worktree. See [task lifecycle](docs/task-lifecycle.md) for runtime, browser handoff,
  merge, and recoverable release.

- **Execution mode**: Choose the execution approach from the actual change surface and dependencies using
  engineering judgment rather than file or requirement counts:
  - Use [manager mode](.agents/skills/gewuyou-team-lead/SKILL.md) when multiple independently verifiable
    outcomes or shared contracts, write scopes, and delivery dependencies make delegation worthwhile.
  - Handle small or tightly coupled work (including small frontend/backend changes) directly with one agent;
    ordinary parallel requests can use native subagents directly.
  - Automatic or explicit selection authorizes native workers within the task's scope, while explicit
    single-agent, no-delegation, read-only, and plan-only limits take precedence. Reconsider the approach
    when requirements expand.
- **Manager-mode boundaries**: Assign every new source change — tests, generated files, lockfiles,
  integration, and CI repairs included — to a worker with an exclusive, agreed-before-dispatch scope.
  Workers stage and commit only in their own checkout. The lead reads critical code, reviews, verifies
  cross-boundary behavior, owns conflict-free Git integration, publication, and resource lifecycle, and
  alone writes the board. See the team lead's
  [selection and transition](.agents/skills/gewuyou-team-lead/SKILL.md#selection-and-transition),
  [responsibilities](.agents/skills/gewuyou-team-lead/SKILL.md#responsibilities), and
  [dispatch](.agents/skills/gewuyou-team-lead/SKILL.md#dispatch) sections.
- **Queued delivery**: Resume the original responsible conversation first. Use the delivery queue's
  [missing-owner fallback](docs/delivery-queue.md#missing-owner-fallback) only when that conversation cannot
  be found or recovered and the user has authorized responsibility rebinding and delegation. Queue
  enrollment, an idle owner, or context length alone does not trigger this fallback.

## Engineering judgment

Start from the user's goal, current evidence and real constraints; simplifying, reusing or declining a
feature can be the right outcome. Fix demonstrated failure mechanisms with the smallest sufficient change —
evidence determines whether a local correction or structural change is needed — distinguishing facts,
inferences and unknowns, and scaling investigation to complexity, impact and recurrence. Preserve the
request's planning, implementation and delivery boundaries. For recurring or unexplained failures, feature
necessity or consequential design tradeoffs, use [engineering
analysis](.agents/skills/gewuyou-engineering-analysis/SKILL.md) when deeper analysis is useful; routine
edits remain direct.

- **Preserve reusable guidance as you work.** Consider whether the task establishes or changes a
  constraint, design decision or regression safeguard that future contributors need. When it does, update
  the owning repository's authoritative guidance in the same authorized change without waiting for a
  separate request. Explain why the rule matters and how to verify it. Prefer updating an existing source
  and linking to it. Skip task logs, speculative rules and duplicate summaries. Keep product rules in the
  member repository and respect read-only, plan-only and narrower task boundaries.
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
  side by side; repository templates and rules override it. Substantive completed tasks write a delivery
  report file by default (`evidence/report.md`, plus the client's native report artifact per
  [agent adapters](docs/agent-adapters.md) when supported) unless the user opts out or the selected
  workspace adapter declares `[reporting]` `enabled = false` (`reporting.enabled: false` in context).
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

- Treat harness hooks and helpers as local guardrails rather than replacements for repository CI.
- Preserve user changes and action-specific authorization: commit, push, publish, deploy, or clean a member
  repository only when that operation is authorized for the current scope.

## Validation

Run the member repository's scoped validation through its declared entrypoints. Report missing
prerequisites and failed checks without presenting them as a pass.

## Harness self-maintenance

Applies only when modifying this harness repository or a workspace adapter; skip this section during
product tasks.

- Keep the harness core product-neutral: no project-name-driven branches. Adapter data covers composition,
  relations, capability mappings, and cross-repository workflows; single-repository rules remain in that
  repository. Generic capabilities encountering a product exception must take a generic parameter or defer
  to their owning repository.
- Keep personal skills repo-scoped under `.agents/skills/` rather than installing them globally or injecting
  them into a member repository, so each member stays independently usable.
- Keep machine paths, credentials, leases, and runtime state under ignored `.local/` or environment
  variables so personal environment details never leak into tracked history.
- Load maintainer references only for the surface being changed:
  - [Architecture map](docs/maintainers/architecture.md): harness module ownership and core invariants.
  - [Adapter schema 1](docs/maintainers/adapters.md): creating, editing, or validating workspace adapters.
  - [Skill authoring](docs/maintainers/skill-authoring.md) and [human skill guide](docs/skills.md): adding,
    adopting, renaming, or changing a skill.
  - [Workflow evaluation](docs/maintainers/workflow-evaluation.md): explicit offline benchmarks or trace
    grading (never routine iterations).
- `docs/maintainers/roadmap.md` is non-normative future direction; do not read or treat it as active
  requirements unless explicitly requested.
- Validation at commit preparation or explicit validation: run `python3 scripts/check.py` for harness
  changes and the manifest checks for changed adapters. Validate changed skills with skill-creator's
  `quick_validate.py` and review representative task behavior; structural validation is not behavioral or
  performance evidence. A member must remain independently usable when the harness or adapter is absent.
