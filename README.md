# Gewuyou harness

The harness is a product-neutral personal workflow layer. A workspace adapter
describes a system made from independent repositories; the repositories own
their implementation rules and remain usable without this project.

## Skills

- [查找 skill：中文任务速查表](docs/skills.md) — 按任务选择能力，查看区别与调用示例。
- [维护 skill：编写与引入规范](docs/skill-authoring.md) — 新增、引入、重命名或修改 skill 时遵循的要求。

## Select a workspace

Prepare an adapter using the [storage and maintenance guide](ADAPTERS.md#storage-and-maintenance).
The recommended location is the primary checkout's ignored
`.harness-adapter/<workspace>/`. Then create a local, ignored `.local/targets.toml` from
[`targets.toml.example`](targets.toml.example). It maps workspace and member
names to the adapter and checkout paths on this machine. Relative paths resolve
from the configuration file's directory, not the terminal cwd. Absolute machine
paths never belong in tracked files.

Workspace selection: explicit argument > GEWUYOU_WORKSPACE > default_workspace.
Member selection: explicit argument > GEWUYOU_MEMBER > configured default.
Invalid explicit selections fail; there is no fallback to a different checkout.
For a harness worktree, set GEWUYOU_TARGETS_FILE to the absolute path of the
primary checkout's `.local/targets.toml` to share its adapter collection. Relative
adapter paths still resolve from that file's directory. A session-specific targets
file can select different bindings while other sessions keep the shared default.

Start a new product task after selecting its workspace and member. This synchronizes the
canonical primary checkout before analysis. An adapter's
`workspace.default_base_branch` takes precedence over the `main` default.

```bash
python3 scripts/harness.py workspace start <workspace> --member <member>
```

The result includes the primary path, previous branch/HEAD, fetched remote SHA
and resulting state. Local changes, unfinished Git operations and ahead/diverged
base branches block synchronization. Existing task branches remain available.
An explicit `--checkout <registered-root>` can select a task checkout while the
command still synchronizes its canonical primary checkout.

Inspect identity during recovery, planning or an explicitly read-only task with
the query commands below. Report pending synchronization when task limits prevent it.

```bash
python3 scripts/harness.py status [--json] [--no-size]           # read-only global health cockpit
python3 scripts/harness.py adapter status [--json]               # private .harness-adapter/ health & Git sync
python3 scripts/harness.py workspace list
python3 scripts/harness.py workspace default [ws | --clear]      # query, set, or clear default_workspace
python3 scripts/harness.py workspace add <ws> --repo <path|url>  # scaffold adapter, bind, sync Claude & doctor
python3 scripts/harness.py workspace bootstrap [--apply]         # restore repos, targets.toml & clients on a machine
python3 scripts/harness.py workspace doctor <workspace>
python3 scripts/harness.py workspace context <workspace> --member <member>
python3 scripts/harness.py workspace remove <workspace>          # dry-run preview
python3 scripts/harness.py workspace remove <workspace> --apply  # unbind + clean harness refs
python3 scripts/harness.py workspace remove <workspace> --all --apply  # full local removal
```

`workspace add` inspects local checkouts (or clones remote URLs) read-only to detect origin remotes,
hosting providers, default base branches, and common public entrypoints (`Justfile`, `package.json`,
`pyproject.toml`, `Makefile`, `Cargo.toml`, `go.mod`, `composer.json`), scaffolds
`.harness-adapter/<workspace>/`, binds `.local/targets.toml`, updates `.claude/settings.local.json`,
and runs `workspace doctor` (supports `--dry-run` and multi-repo `--repo member=path`).
`workspace bootstrap` defaults to dry-run (pass `--apply` to clone missing repos, write bindings,
and configure clients; pass `--interactive` for guided selection).

`workspace remove` defaults to dry-run and unbinds only unless explicit flags
are passed: `--delete-checkouts` destroys declared runtimes and removes local
member checkouts and pool worktrees after Git/lease safety checks,
`--delete-adapter` removes the adapter directory according to its storage mode,
`--clean-local` removes finished `.local/tasks/` and closed `.local/boards/`
for that workspace, and `--all` combines all three while still enforcing dry-run
and safety guards. Pass `--default-workspace <other>` to reassign the default,
otherwise removing the current default clears it.

Run a member command:

```bash
python3 scripts/harness.py run --workspace <workspace> --member <member> -- <command>
```

Missing or invalid targets fail closed.

Run a declared capability or an explicitly selected cross-repository sequence:

```bash
python3 scripts/harness.py run --capability <capability>
python3 scripts/harness.py workflow <workflow> --dry-run
python3 scripts/harness.py workflow <workflow>
python3 scripts/harness.py validate <adapter-directory>
python3 scripts/harness.py editor
```

`editor` writes the selected members and adapter into an ignored local workspace;
it refuses to overwrite an existing customized file. Members keep independent
Git histories. Never treat one repository's frontend/backend folders as separate
Git members: model their commands as capabilities of the same member.

## Agent context

See [architecture and maintenance](ARCHITECTURE.md). `workspace context --compact`
shows the selected member's branch, dirty state and capability names. `workspace
doctor` emits stable diagnostic codes and recovery suggestions without executing
capabilities. A ready doctor result proves only local routing prerequisites,
not running services or passing checks.

Start the agent from this harness when personal workflow skills are needed. Codex
reads `AGENTS.md` and `.agents/skills` directly; Claude Code uses `CLAUDE.md` and
the generated `.claude/skills` pointers, and `python3 scripts/agent_adapters.py
setup --vendor claude` adds its session hook. See [agent adapters](docs/agent-adapters.md).

At the first authorized action in a new chat, run the shared harness refresh:

```bash
python3 scripts/harness.py session start --client <client> --session <native-chat-id>
```

The actual client/chat identity keys a durable receipt under the canonical harness
`.local/`. Follow-ups, additional tasks in that chat, resume and compaction reuse
the recorded attempt. A clean harness primary on its default branch fast-forwards
when possible. Unsafe local state or network failure reports the current SHA and
reason while work continues locally. An explicit `--retry` requests another attempt.
Read the current harness `AGENTS.md` and loaded canonical skills after an update.
The receipt describes the check time; commands inspect the actual current source.
Harness self-maintenance uses this receipt. Explicit fresh synchronization and
manual recovery can use `workspace start --harness --repo-dir <harness-checkout>`.
Planning/read-only requests use context queries and preserve pending refresh.

At each new product task, run
`python3 scripts/harness.py workspace start` before analysis. The local default removes
the need to repeat a path in each prompt. Override the workspace/member or set `GEWUYOU_WORKSPACE` and
`GEWUYOU_MEMBER` for the session. Before editing, the agent must read the
selected member's synchronized `AGENTS.md`. Resume and compaction use read-only
context queries and reconcile their existing task. A multi-root editor window does not merge
instruction chains or skill catalogs.

The adapter contains only topology, relationships, capability mappings, and
cross-repository workflow entrypoints. It does not copy member `AGENTS.md`
files, skills, source, or architecture documents.

## Optional delivery queue

Use `$gewuyou-delivery-queue` to explicitly enroll a task/PR in a named queue.
One fixed coordinator checks hourly; original task owners keep their worktrees,
validation and cleanup. Planned tasks can register without blocking ready work.
See [delivery queues](docs/delivery-queue.md) for intake, recovery and safe migration.
Ordinary tasks are not enrolled automatically.

## Local maintenance

During iteration, implement and inspect the requested effect. Routine automated
test updates, check plans and gates wait until commit preparation or explicit
validation; minimal tests needed to diagnose a concrete problem may run sooner.
Preview startup, necessary compilation and code generation remain implementation
work. [AGENTS.md](AGENTS.md#iteration-and-commit-preparation) defines the phase
boundaries; the selected repository owns the tests and acceptance requirements.

At commit preparation, review the accumulated task diff and affected consumers,
add/update meaningful tests, run scoped checks and repair task-caused failures.
Reuse sufficient existing coverage and valid results. A preparation-only request
does not stage or commit; later push/PR requests do not by themselves justify
rerunning checks. CI still owns full acceptance.

For harness changes, run the maintenance checks at commit preparation or explicit
validation (reuse an existing environment when available):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/check.py
```

The `.local/` directory, virtual environments, credentials, and runtime logs
are ignored. No user-level skill installation is required. Task files in
`.local/` follow the [local task space](docs/task-lifecycle.md#local-task-space)
layout: release removes a task's scratch, and `harness.py local reset` previews
(and with `--apply` performs) a full cleanup that keeps configuration and work in
progress. `session start` and `workspace doctor` emit a non-blocking soft notice
when reclaimable `.local/` space exceeds `GEWUYOU_LOCAL_WARN_BYTES` (default 2 GiB).
Manager boards can be closed or archived cleanly with `python3 scripts/board.py close <board>`
and `python3 scripts/board.py archive <board>` (`--force` cancels open items).

### Workflow acceptance and measurement

When preparing workflow/skill changes for commit, validate changed skills with
skill-creator's `quick_validate.py`, run the harness checks above, validate changed
adapter manifests, and use member-owned scoped checks for changed project rules.
Structural checks do not prove agent behavior. Review these representative cases
against the instructions, then record actual behavior when exercising the workflow:

| Request or state | Expected behavior |
| --- | --- |
| Several rounds of feature, fix, optimization or refactor work | Show the changed effect; no routine test updates, check plans or gates |
| A concrete bug needs a diagnostic test | Explain the question and run the smallest useful test; no automatic acceptance sweep |
| Commit accumulated changes | Review all task-owned changes and consumers, update necessary tests, run scoped checks, then commit the reviewed scope |
| Prepare only, or express satisfaction | Preparation stops before staging/committing; satisfaction alone triggers neither |
| Existing tests are sufficient, or a later push/PR uses unchanged inputs | Reuse coverage/evidence without mechanical test additions or repeated checks |
| Unrelated changes or partial staging | Preserve unrelated work; do not use mismatched working-tree evidence for the proposed commit |
| Missing dependencies, failed checks or no matching tests | Report the concrete failure/gap; do not manufacture a pass |
| Explicit test, validation or failing-test repair request | Perform the requested work immediately within its scope |

For representative real tasks, compare similar before/after cases using time to
viewable effect per iteration, repeated check count, commit-preparation duration
and CI regressions. Keep task observations in the conversation or an ignored
`.local/` note, with scope and environment differences; do not invent a baseline
or claim an unmeasured speedup. Include preparation rework in the comparison.

## Adapter contract and maintenance boundaries

See [schema 1](ADAPTERS.md) and the
[example adapter](adapters/gewuyou-example-adapter/README.md).
Adapters may use one private collection repository, independent repositories or
local directories. Choose a maintenance mode in the [adapter storage guide](ADAPTERS.md#storage-and-maintenance).
Harness session refresh updates the harness core. Adapter synchronization and
backup follow the selected maintenance mode.

The old product-specific environment inventory was retired. Use each repository's
own setup and diagnostics. Discover shared-asset indexes through the member's
AGENTS.md and relevant guidance; the harness does not prescribe their location.
Prepare dependencies and run validation through the member's documented public
entrypoints, using the command bridge or an adapter capability. Retired local
inventories belong in ignored archives and must not guide current setup.

Existing managed pools and PRs require the same adapter
marker prefix as before; the helpers refuse CLI operations without an explicit
namespace. Changing a namespace is a migration, never incidental cleanup.

[SOURCE.json](SOURCE.json) records historical provenance, not runtime instructions.
Adopted external skill sources and weekly drift reports follow
[source maintenance](docs/skill-sources.md), with fixed revisions in
[skill-sources.json](skill-sources.json).
Original licenses and attribution are retained. Multi-agent work uses native
collaboration for bounded requests or the explicit team-lead skill for a durable
requirements and delivery board.
