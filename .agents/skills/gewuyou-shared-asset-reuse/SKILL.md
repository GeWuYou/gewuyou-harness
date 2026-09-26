---
name: gewuyou-shared-asset-reuse
description: Discover and govern reusable Aruhaia frontend, backend, cross-boundary, skill, and validator assets. Use before adding, moving, renaming, replacing, or removing a stable shared capability; do not use for generated refreshes or clearly feature-private implementation.
---

# Aruhaia Shared Asset Reuse

Read `docs/shared-asset-governance.md` and only the registries for the actual domains involved. Skills, validators, and shared governance entries use the cross-boundary registry; add frontend/backend registries only when their capabilities or related entries are involved. Governance work alone does not require all three.

Before adding a reusable asset, search registry `type`, `purpose`, and `use_when`, then use `rg` to inspect concrete implementations and callers. Classify candidates as shared-owned, feature-owned, contract-owned, generated-derived, or not reusable. Reuse only when ownership and semantics match, and record a concrete reason for rejecting a plausible candidate.

Add an entry only for a stable shared boundary, multiple-consumer capability, common duplication risk, cross-boundary contract, project skill, or governance validator. Never turn the registry into a source inventory or register generated/local output. If an existing registered path disappears, classify it as moved, renamed, replaced, or intentionally removed before changing the entry.

Use agent validation (`docs/development/agent-validation.md` in the target project) for the applicable governance gate and equivalent fallback. Report material reuse decisions, registry changes, and validation evidence; omit empty reporting categories. The registry does not authorize code changes, commits, pushes, or contract bypasses.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.
