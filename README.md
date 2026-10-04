# Gewuyou harness

The harness is a product-neutral personal workflow layer. A workspace adapter
describes a system made from independent repositories; the repositories own
their implementation rules and remain usable without this project.

## Select a workspace

Create a local, ignored `.local/targets.toml` from
[`targets.toml.example`](targets.toml.example). It maps workspace and member
names to the adapter and checkout paths on this machine. Relative paths resolve
from the configuration file's directory, not the terminal cwd. Absolute machine
paths never belong in tracked files.

Workspace selection: explicit argument > GEWUYOU_WORKSPACE > default_workspace.
Member selection: explicit argument > GEWUYOU_MEMBER > configured default.
Invalid explicit selections fail; there is no fallback to a different checkout.
Set GEWUYOU_TARGETS_FILE to use a session-specific mapping for worktrees instead
of changing the shared default while another session is active.

Inspect a workspace:

```bash
python3 scripts/harness.py workspace list
python3 scripts/harness.py workspace doctor <workspace>
python3 scripts/harness.py workspace context <workspace> --member <member>
```

Run a member command:

```bash
python3 scripts/harness.py run --workspace <workspace> --member <member> -- <command>
```

The older `scripts/project.py --project <checkout> -- <command>` bridge remains
available for compatibility. The legacy bridge validates an explicit Git root and exports only
GEWUYOU_PROJECT_ROOT; adapter mappings and managed helpers use the new bridge. Missing or invalid targets fail closed.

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

Start the agent from this harness when personal workflow skills are needed. At the start of a product task, run
`python3 scripts/harness.py workspace context` once. The local default removes
the need to repeat a path in each prompt. Override the workspace/member or set `GEWUYOU_WORKSPACE` and
`GEWUYOU_MEMBER` for the session. Before editing, the agent must read the
selected member's `AGENTS.md`; a multi-root editor window does not merge
instruction chains or skill catalogs.

The adapter contains only topology, relationships, capability mappings, and
cross-repository workflow entrypoints. It does not copy member `AGENTS.md`
files, skills, source, or architecture documents.

## Local maintenance

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/check.py
```

The `.local/` directory, virtual environments, credentials, and runtime logs
are ignored. No user-level skill installation is required.

## Adapter contract and maintenance boundaries

See [schema 1](ADAPTERS.md) and the
[example adapter](adapters/gewuyou-example-adapter/README.md).
New adapters are independent repositories; copying the example does not create
a remote, install a skill, or grant publication rights. No submodules are required.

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
Original licenses and attribution are retained. The explicit advanced protocols
and their tests remain available; their tests are harness maintenance checks only.
