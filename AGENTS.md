# Gewuyou harness

This repository contains personal workflow code. A selected product workspace
adapter describes which independent repositories belong together; those
repositories remain the authority for source, contracts, engineering rules,
tests, CI, and release behavior. The harness must stay product-neutral. No project-name-driven branches are
allowed. Adapter data covers composition, relations, capability mappings and
cross-repository workflows; single-repository rules remain in that repository.
Generic capabilities encountering a product exception must take a generic
parameter or defer to its owning repository.

## Workspace boundary

- At the start of a product task, run `python3 scripts/harness.py workspace context`
  once to resolve the local default; explicit user targets take precedence.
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

Use one agent unless the user requests delegation. A request such as “frontend
and backend in parallel” uses native subagents, not an advanced state machine.
Agree on interfaces, target members, exclusive write scopes, dependencies, and
acceptance checks before dispatching. Workers do not stage or commit in a shared
checkout; the parent agent integrates and verifies cross-boundary behavior.

The three multi-agent protocol skills are explicit advanced workflows. They are
not prerequisites for ordinary parallel work and must not be loaded implicitly.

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

Run `python3 scripts/check.py` after harness changes. Run the selected adapter's
manifest checks and the member repository's own validation through its declared
entrypoints. A member must remain independently usable when the harness or
adapter is absent.
