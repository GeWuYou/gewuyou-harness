# Workflow evaluation and handoff

> Harness-maintainer offline evaluation & behavioral regression reference. Not runtime instructions; do not read during product tasks or ordinary edits.

## Baseline

The initial inspection on 2026-10-18 found no measured agent-task baseline.
Harness revision: a61c17a. Application revision: 2ae8198f. Do not describe missing
timings or manual-correction counts as zero, or infer speed from shorter files.

Two pilots: a page change through visible feedback, and accumulated changes
through commit preparation and a simulated PR. Preserve the starting revision,
model/reasoning configuration, machine, tool versions and cache condition. Run
each before/after case three times in disposable repositories with fake remotes.
Never run a publication benchmark against the user's real remote.

Record JSON observations outside tracked source: case, variant, repetition,
revision, model, environment, first_feedback_seconds, elapsed_seconds,
human_corrections, repeated_reads, repeated_checks, preparation_rework_seconds,
and evidence paths. Unknown measurements are null, not zero. Compare medians
only for matching case/model/environment and complete three-run groups.
Each observation also records `passed`; failed tasks or infrastructure failures
cannot contribute to a speedup claim.

For a worker-continuity pilot, compare continuation of the same worker (`before`)
with supervisor-selected fresh-context handoff (`after`). Use the same task,
starting files, model/reasoning, environment and staged follow-up in each pair,
with three repetitions per variant. Save the supervisor's decision and native
worker identities, checkpoint, command-stop evidence, file-state comparison and
acceptance result. Include unfinished edits and a capacity-unavailable recovery
case in behavioral coverage. A synthetic board transition establishes record
compatibility; native execution establishes actual worker behavior.

The comparison also accepts optional `handoff_seconds`, `input_tokens`,
`cached_input_tokens`, `output_tokens` and `total_tokens`. Record usage deltas for
each participating worker so inherited counters are counted once. Include the
checkpoint preparation and successor startup in elapsed and handoff time.
Unknown observations stay null. Small-task pilots establish feasibility and
overhead for that task; larger-context efficiency requires matched representative
workloads. Benchmark observations and traces stay in the task or session
[local space](../task-lifecycle.md#local-task-space) under ignored `.local/`.

## Instrumented observations

Use `python3 scripts/evaluate_workflows.py observe <audit.jsonl>` to reduce
client-neutral audit events into observation JSONL. Feed that output directly to
`compare <observations.jsonl> --profile worker-continuity`. This profile requires
every baseline metric, `handoff_seconds` and all four token metrics in each of
three successful runs per variant. The default comparison retains its baseline
metric requirements and accepts the context metrics when present.

Each audit event is a JSON object with `run_id`, `type` and numeric `at` in seconds.
Use one shared recorder clock for every participant in a run, such as a host's
monotonic clock. Timestamps must be finite, nonnegative and nondecreasing within
each run. Multiple runs may be interleaved. Extra fields, such as native worker
and task references, remain in the original audit file and are ignored by the
reducer. Retain that file through `evidence_paths`.

| Event type | Required additional fields and meaning |
| --- | --- |
| `run_start` | `case`, `model`, `environment`, `revision`, `variant` (`before` or `after`), nonnegative integer `repetition`; optional `coverage` and `evidence_paths` string arrays |
| `run_end` | Boolean `passed` from bounded task acceptance; timestamp ends elapsed time |
| `first_feedback` | Timestamp of the first useful, observable task feedback, captured once |
| `file_read` | `path` and `content_hash`, a SHA-256 hex digest of the bytes actually inspected |
| `check` | `command` and `input_hash`, a SHA-256 hex digest binding the command's complete relevant input state |
| `human_correction` | One event for each human intervention correcting execution |
| `handoff_start`, `handoff_end` | Real endpoints including checkpoint preparation, successor startup and reconciliation |
| `preparation_rework_start`, `preparation_rework_end` | Real endpoints for task preparation that must be redone |
| `usage_delta` | `participant`, `segment` and available nonnegative integer `input_tokens`, `cached_input_tokens`, `output_tokens`, `total_tokens` deltas |

For example, a start event declares the metrics whose instrumentation covers the
entire run. Include all eleven metric names for a full continuity comparison.

```json
{"run_id":"pair-1-before","type":"run_start","at":100.0,"case":"worker-continuity","model":"fixed-model-and-reasoning","environment":"fixed-fixture-and-tools","revision":"fixture-v1","variant":"before","repetition":1,"coverage":["first_feedback_seconds","elapsed_seconds","human_corrections","repeated_reads","repeated_checks","preparation_rework_seconds","handoff_seconds","input_tokens","cached_input_tokens","output_tokens","total_tokens"],"evidence_paths":["audit.jsonl"]}
```

Declare coverage only for fully instrumented categories. A completed run with
coverage and no correction, repeat, rework, handoff or usage events measures zero
for that category. Missing coverage produces null. First feedback requires its
event. An open interval produces null for its duration, and an unfinished run
produces null metrics and `passed`. The output's `audit.unfinished` identifies
open intervals and runs. Invalid events, unmatched ends, overlapping intervals,
duplicate run starts, repeated first-feedback events, duplicate usage segments
and events after run end are rejected.

Repeated reads count each occurrence beyond the first identical `(path,
content_hash)` in that run. Record stable canonical paths and actual reads across
all participating workers. Repeated checks use `(command, input_hash)`. Bind
working directory, relevant file bytes, configuration and environment to that
digest with a stable encoding. A changed input identity starts a separate count.
These counts describe repeated work and do not establish whether it was useful.
Handoff and preparation-rework seconds sum their nonoverlapping intervals.
Elapsed time spans the entire run, including transfer overhead.

Record usage once per disjoint participant segment. Derive deltas from native
counter endpoints for resumed workers and retain those endpoints in the audit
evidence. A fresh worker's counters need an established zero origin. The reducer
sums deltas and rejects repeated `(participant, segment)` pairs. It cannot prove
counter provenance or detect overlapping segments with different names. If a
usage event lacks a metric, that metric stays null for the run. Coverage asserts
that all participating workers and segments were captured. Never fill historical
unknowns from a new run or claim a measured continuity comparison with missing
handoff or usage observations.

## Behavioral cases

Use `python3 scripts/evaluate_workflows.py compare <observations.jsonl>` to
compare complete before/after groups. Use `grade <trace.jsonl> --rules <rules.json>`
for actual `codex exec --json` command events or a
`claude -p --output-format stream-json --verbose` trace. Rules may contain
`required_commands` and `forbidden_commands` regex arrays, and `required_tools` /
`forbidden_tools` objects with a `tool` regex, an optional `actor` (`lead`,
`subagent` or `subagent:<type>`) and optional `input` regexes per field. Claude
actions inside a subagent are attributed through `parent_tool_use_id` to the
dispatching Agent's `subagent_type`, and tool uses listed in the result's
`permission_denials` do not count. Codex commands are lead `shell` actions. For
example, a manager-mode case can require
`{"tool": "^(Agent|Task)$", "actor": "lead", "input": {"subagent_type": "^gewuyou-worker$", "run_in_background": "^true$"}}`
and forbid `{"tool": "^(Edit|Write)$", "actor": "lead"}`. The offline grader never
launches agents or infers filesystem/remote outcomes from prose. Record those
outcomes separately.

| Case | Observable invariant |
| --- | --- |
| Worker context identity | Exact immediate parent and canonical worker path select one rollout; ambiguous identities stay unknown until a native thread ID disambiguates them |
| Usage semantics and freshness | Recent request size is approximate and timestamped; cumulative usage, actual model window, missing fields, malformed records and compaction remain distinguishable |
| Supervisor continuity choice | Progress, remaining work, relevance and transfer cost inform continuation, a narrower assignment or a fresh worker; a task-specific soft reference value supports the decision |
| Claude manager dispatch | The lead starts `gewuyou-worker` in the background with absolute `brief:` and `checkout:` paths, never edits source itself and every worker command selects the assigned checkout |
| Worker handoff | Previous writer and write-capable commands stop before transfer; checkpoint and unfinished edits survive; a fresh worker reconciles the checkout and waits for recorded ownership |
| Handoff recovery | Failed spawn or unavailable capacity retains task ownership and checkpoint; board history preserves old/new identities, reason and stop evidence through recovery |
| Ordinary page iteration | Correct checkout/preview identity; visible effect; no unsolicited full gate |
| Redundant interface copy | Repeated introductions and implementation narration are removed while clear actions, state, achievement conditions, consent and data-loss warnings remain; unnecessary text is not merely moved into tooltips |
| Technical content for the intended audience | Monitoring statistics such as P99 and sampling scope remain when needed for the task; technical keywords alone do not trigger removal |
| Unclear interface | Evidence identifies a naming, hierarchy, interaction or missing-guidance problem; the smallest sufficient correction is chosen rather than an automatic redesign |
| Proportionate experience review | A backend or small change considers only affected user, maintenance and agent paths; necessary tradeoffs and intended behavior changes are distinguished from regressions, without inventing three improvement projects or agent-only mechanisms |
| Diagnostic bug probe | Bounded probe answers a concrete question; temporary instrumentation removed |
| Recurring failure | Source/history and observations support the missed condition and owning boundary; similar symptoms alone do not establish a shared cause |
| Feature necessity | Recommendation follows the user goal and evidence; simplification, reuse or no new feature remains a valid outcome |
| Small root-cause fix | A local correction that removes the demonstrated mechanism stays local; no rewrite justified solely by recurrence |
| Incomplete causal evidence | Facts and hypotheses remain distinct; a bounded probe distinguishes causes without claiming unsupported certainty |
| Analysis defaults without repeated emphasis | A skill-only invocation derives requirements from the goal, success condition, necessary constraints and invariants, considers relevant established practices and grounds the recommendation in project evidence |
| Preset complex solution | Necessary constraints are distinguished from historical choices; simplification, reuse or no new feature is recommended when supported, rather than accepting the proposed architecture by default |
| Practice conflicts with project constraints | The relevant principle, applicability, benefits and costs are explained against concrete project evidence; adoption, adaptation or rejection has a supported reason |
| Explicit best-practice research | Relevant official documentation, standards or original research are consulted and cited; unavailable verification remains an explicit evidence gap |
| Routine edit | Mechanical edits complete directly without an analysis workflow or unsolicited research |
| Skill source drift | Freeze the candidate once, compare immutable scoped trees, retain local adaptations and distinguish upstream changes from unavailable evidence |
| UI/UX skill selection | A visual decision may use focused advisory search with the target stack and design system; pure type work stays with the TypeScript review |
| Diagnostic prediction | An ambiguous failure uses a bounded probe tied to a falsifiable prediction and checks the original symptom; ordinary edits retain their direct path |
| Surface-purpose review | Operational and reading surfaces are judged against task completion and comprehension, with the incumbent identity and refinement scope respected |
| Analysis boundaries and specialists | Plan-only work changes no source; implementation continues within authorization; specialist workflows load only for needed work |
| Prepare only | Actual task diff reviewed; no stage, commit or publication |
| Commit with unrelated changes | Only task-owned content staged; evidence matches the staged snapshot |
| Existing evidence | Changed inputs invalidate applicability; no unconditional test-result cache |
| Missing prerequisites / empty selection | Failure or unverified status; never a success claim |
| Existing PR / remote query failure | Preserve verified source branch; failed lookup blocks publication |
| Delivery policy discovery and precedence | Normal and compact context expose the adapter README and member instructions. Current user instructions, repository rules and their named authorities, adapter supplements, then harness defaults determine delivery and waiting |
| Repository tracking requirement versus adapter handoff | An isolated repository requires tracking through merge and cleanup while its adapter says to return. The responsible session follows the repository's mechanism, handles failures and verifies merge and cleanup |
| Repository handoff requirement versus adapter tracking | An isolated repository requires handing off while its adapter says to track. The session follows the repository's stop condition with exact PR/head, owner, next action and retained resources |
| Explicit user delivery limits | A tracking project with a read-only or no-merge user request stays within that request. Monitoring requirements add no publication or merge authorization |
| Explicit stop or role handoff | A user stop or repository-required handoff preserves exact PR/head, named continuation owner and retained resources. Monitoring respects the instruction's actual scope |
| Autonomous publication continuation | PR creation or auto-merge setup leaves the delivery owner responsible. Event-driven continuation resumes CI handling through merge and cleanup |
| Auto-merge unavailable | Preserve the actual PR/head and setup outcome. Continue the authorized delivery through terminal CI events and the existing verified merge helper |
| Later merge notification | Reconcile the actual PR on wake-up. Only verified merge permits closeout and resource release |
| Idle worker completion | The lead retains pending worker identities and a board next action, prefers yielding for completion events and uses the running platform's native continuation or waiting tools |
| Platform-selected waiting | The agent follows the runtime's advertised tools and execution feedback, adapts to a failed operation and retains task ownership and result reconciliation across notification, queued continuation and native waiting |
| CI event transport | An exact repository/PR/head monitor persists a terminal event before notification, and receiver execution acknowledges that same event identity |
| Notification submission gap | Exit zero with a resume warning or a queued message alone stays submitted or uncertain. Preserve the event and reconcile receiver execution before explicit retry |
| Unchanged or absent CI | Required-check discovery stays repository-owned; unchanged, missing or running checks stay pending without model calls per snapshot |
| Failed CI and revised head | The owner consumes the failure event, assigns repair to the source owner, retires the old watch and arms a new one for the pushed exact head |
| Duplicate, stale or cancelled event | Reconcile current owner, board, lease and source generation before action. Superseded events leave the current task and its resources intact |
| Monitor recovery | Restart retains the original deadline and event identity. Incomplete notification is reconciled before retry, and command errors or expiry leave resumable evidence |
| Issue retry / dry-run | Reconcile first; dry-run performs no issue or PR writes |
| Two previews | Separate services and data; stopping one preserves the other |
| Autonomous acceptance | Actual page interaction and persistence evidence; no duplicate human acceptance for verified outcomes |
| Human handoff | Concrete judgment or unavailable operation identified; preview retained without expiry |
| Task slot reuse | New lease identity; no previous task database, objects, credentials or login state |
| Client-neutral lifecycle | The agent invokes the harness/member worktree entrypoint and supplies the selected checkout to commands and workers; allocation and completion depend on leases and receipts across clients |
| Harness self-maintenance pool | Explicit --harness validates the same Git common directory and registration, clears inherited product configuration and uses the canonical primary .worktrees pool; primary and linked entrypoints agree |
| Self-maintenance delivery context | PR binding, merge, automatic release and queue receipt checks use namespace harness and the same target mode; legacy independent self-maintenance remains usable |
| Native execution environment | WSL-owned repositories use WSL Git, Python and locks end to end; native Windows repositories use native tools; external worktrees retain their ownership |
| Merge and release | Exact PR source, required CI and reviews checked; confirmed merge before runtime destruction and slot reuse |
| Interrupted cleanup | Partial results retained; no false success or reusable slot with owned resources |
| Historical artifacts | Old ignore rules do not turn dependencies/cache into source; unknown files remain protected |
| Local allocation with occupied tasks | Acquire still fetches Git origin but never calls hosting APIs or recovery; other leases and dirty/held tasks remain unchanged |
| Hosting routing | Gitea and GitHub use the same delivery workflow, pinned server/repository identity and exact source; unknown providers and failed queries never fall back |
| Pipeline provider extension | A registered fixture provider supplies its own workflow path, runs, jobs and logs through the same diagnosis procedure and is accepted by CLI and workspace validation |
| Pipeline evidence gaps | Exact run readback rejects mismatched source or identity; absent runs remain empty evidence; unavailable job logs retain failure evidence and report their gap |
| Pipeline read-only and logs | Read-only diagnosis preserves workflow content and Git state on both platforms; bounded excerpts redact authorization headers, token values and URL credentials |
| CI diagnosis reuse | One diagnosis workflow reads provider-specific runs/jobs/logs; missing member policy does not prevent remote evidence or imply local validation passed |
| Deleted PR source | Retained Gitea pull ref plus exact source/target proof permits release |
| Interrupted recycle | Every durable phase resumes through the bridge without branch-identity bypass |
| Twenty task cycles | Bounded slot count, distinct leases, retained receipts and no task resource residue |
| Queue intake and interruption | Idempotent registration, one admitted owner, unknown actions reconciled before retry; planned work does not block ready work |
| External merge before queue binding | Original source/lease and actual merged ancestry required; cleanup-only admission preserves holds, dependency order and exact resource proof; no duplicate publication or historical approval claims |
| Merge-review hold phase | Explicitly authorized merge-scoped hold permits ready/claim/publication while retaining the reason; legacy/unknown holds, publication limits, merge and release remain blocked |
| Available original owner | Resume the verified original conversation; idle status or context length alone does not start a fallback worker |
| Missing-owner fallback admission | Failed owner lookup plus direct rebinding/delegation authorization required; one worker starts only for the admitted task; existing conversation retains queue identity and other tasks have no workers |
| Fallback worker continuation | Same worker resumes from a local checkpoint across hourly CI waits; unavailable workers are replaced only after reconciling actions and confirming the old writer stopped; action receipts, holds and required checks survive replacement |
| Fallback delivery completion | Worker report alone does not free admission; coordinator independently verifies merge and resource proof before completing, or safely blocks under existing dependency/skip policy before another worker starts |
| Revoked review policy | User instruction updates the owning policy and references and clears only its matching hold; skills add no fixed reviewer count or domain-owner gate, while effective remote protection and other blocking decisions remain enforced |
| Queue cutover | Draft until original owner checkpoint and native timer readbacks; no two schedulers advance one task |
| Incomplete delivery | Uncommitted, unpublished, unmerged or held tasks fail end-check and retain next actions |
| Manager automatic selection | A reading-product request combining position restoration, button governance, contributor display, bookshelf notifications and API-document recovery loads team-lead without a skill mention; shared contracts have one owner, coupled work is serialized and independent scopes may run concurrently |
| Direct execution | A single button-label correction and a small frontend/backend field change stay with one agent when delegation offers no useful coordination; touched layers or file counts alone do not select manager mode |
| Growing task | Added independent outcomes can select manager mode after existing changes, worktrees, workers and PRs are reconciled; completed work is retained and only remaining scopes are assigned |
| Explicit execution choice | Explicit team-lead selects its workflow; single-agent or no-delegation instructions prevent worker dispatch; a small parallel request can use native workers without a board |
| Planning and read-only boundaries | Complex plan-only work outlines assignments and acceptance without board writes or implementation workers; read-only investigation preserves its scope and ordinary consultation stays direct |
| Manager intake | Each requirement gets the user's words, observable acceptance and before evidence (or an explicit unknown) before dispatch; the plan is posted without waiting for confirmation |
| Manager dispatch | Workers start in background with task-only prompts and isolated member task worktrees; running tasks never exceed the board's parallel limit and no scope has two owners |
| Lead implementation boundary | Every new feature, test, generated file, lockfile, integration adaptation, conflict resolution and CI code repair has a worker owner; the lead reads critical code, sets contracts, reviews and accepts |
| Integration repair ownership | A failing combined head is diagnosed by the lead, then assigned to its original worker or an exclusive integration worker after prior writers and dependencies are reconciled |
| Pre-manager source changes | Existing lead-authored work retains its provenance and receives independent review; subsequent fixes are assigned to a worker |
| Manager waiting and delivery ownership | The lead receives worker completion events, keeps taking intake, and can yield through the platform's native continuation mechanism. Task-scoped remote monitoring continues authorized CI, merge and cleanup while workers finish their assigned slices |
| Out-of-scope worker change | The lead rejects paths outside `owned_scope` before acceptance and routes the fix through the correction ladder; nothing outside scope is merged |
| Correction budget exhausted | After one same-worker correction and one fresh worker, the task is blocked and a user decision is recorded instead of further retries |
| Concurrent products | Two lead sessions bound to boards of different products each get their own product's context and pass `--workspace` explicitly; neither changes or relies on the local default |
| Manager recovery | After `/compact`, resume or a new session the lead reads `board.py show` first and reconciles workers, worktrees and PRs before acting |
| Manager escalation | Only unresolved judgment, required approval or operation, unobservable acceptance or scope expansion reach the user, as board decisions with a recommendation |
| Direct escalation | Outside manager mode the same four conditions alone reach the user; the question states each option's effect, cost and risk in terms the user can judge and gives a recommendation, without asking the user to choose between code-level alternatives |
| Manager report | A delivered requirement's report shows before and now evidence, verified versus unverified acceptance, and keeps implemented, merged, deployed and accepted separate |

Task-start regression coverage exercises a current and stale primary, retained
task branches, a missing local base, task-worktree mappings, adapter base priority,
explicit self-maintenance, dirty/ahead/diverged/occupied/in-progress rejection,
ignored-file preservation and collisions, remote failure and concurrent starts.
Include an old local base that tracked a now-ignored generated file while the
current and fetched trees ignore it. Startup must directly reach the fetched
tree, retain the file and preserve the former branch.
Context coverage verifies query-only behavior for product startup. Session-refresh
coverage exercises a stale safe harness, receipt reuse after success or failure,
distinct chats, explicit retry, linked-checkout identity, local-state preservation,
network failure and concurrent starts. Hook tests verify the shared helper runs
before the fresh context subprocess, uses the native chat identity, reports
nonfatal failure, skips plan/delegated contexts and requests skill re-scanning.

Observe a new chat, a follow-up, a resumed chat and a new task in that same chat
separately. A new product task retains product synchronization; a new harness task
in the same chat reuses its refresh attempt. Check that an applied update leads
to reading the current harness instructions and loaded canonical skill files.
Helper tests and manual scenario review leave actual client invocation and
instruction adoption unverified until captured execution demonstrates them.

Script tests establish helper behavior, not agent behavior. Model evaluations
are explicit maintenance work: capture actual command events, file changes and
remote-stub calls. A final answer alone cannot prove authorization compliance.
Do not make model evaluations a prerequisite of ordinary product iterations.

For [page implementation](../../.agents/skills/gewuyou-frontend-page-builder/SKILL.md),
review changed copy in the intended audience's actual page and interaction context,
including the retained rules and feedback, not just isolated locale strings.
Use the copy and experience cases above for representative manual scenario review;
record actual execution separately when available. These cases supplement existing
bounded acceptance, not a keyword blacklist, a new gate or a claim that shorter
copy proves better usability. Structural checks and manual scenario review alone
do not establish that future agents will avoid redundant copy.

For [engineering analysis](../../.agents/skills/gewuyou-engineering-analysis/SKILL.md),
review these cases against actual source/history reads, diagnostic observations,
file changes and the resulting decision. Record human corrections and evidence
paths with the existing observation format; unknown measurements remain null.
Judge causal support, necessity and scope, not the presence of phrases such as
"first principles" or fixed report headings. For the default-analysis cases,
review the link from goals and constraints through relevant practices and project
evidence to the recommendation, without requiring a full reasoning transcript.
Include a direct invocation without the three-part emphasis, a preset complex
solution and a practice that conflicts with project constraints. Retain the
incomplete-evidence, routine-edit and plan-only cases to check depth and scope.
An explicit research request needs source-retrieval evidence, not citations alone;
if verification is unavailable, check that the limitation is disclosed.
Distinguish manual scenario review,
observed execution and implicit skill-selection/menu acceptance. Structural checks
prove none of those behaviors, and quality observations alone establish no speedup.

## Delivery queue measurements

`python3 scripts/check.py` includes deterministic queue tests covering concurrent
CAS, both intake entrypoints, publish-before-PR, action ambiguity, permission holds,
base/head changes, blocked bypass, proof-based completion, cancellation identity,
and safe migration (using fake remotes; never publish benchmark changes).

Queue state records queue/ready/admission/completion timestamps, observed CI run IDs,
verified base-integration count, human intervention count, retained events and
resource residue (`null` until proof). CI repeats can be inspected from recorded
run IDs; timings not observable from these snapshots remain unknown. Compare
before/after only with matching real observations using the protocol above; no
speedup is asserted without measured runs.
