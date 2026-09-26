---
name: gewuyou-commit
description: Create safe, logically scoped commits for Aruhaia after explicit commit authorization. Use when committing the current validated task slice without bundling unrelated or later-arriving changes.
---

# Aruhaia Commit

Commit only when the user explicitly asks for it or an authorized Aruhaia closeout workflow delegates that exact action. Root `AGENTS.md` remains authoritative for ownership and validation. This adaptation is based on Graft revision `66164821c454c37e31626967c0bfb680c8d10777`.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Freeze The Authorized Scope

1. Capture `git status --short`, `git diff --name-status`, and `git diff --cached --name-status` before staging.
2. Treat that initial inventory as the upper boundary. Later-arriving paths are not authorized by the original request.
3. Classify each path as task-owned, pre-existing user-owned, or ambiguous. Stop if mixed ownership cannot be separated by exact paths or reliable hunks.
4. Group the owned inventory into independently meaningful, independently validated slices. Do not combine unrelated changes merely to empty the worktree.

Read Git status columns precisely: `M ` is staged and ` M` is unstaged. IDE selections are not staging evidence.

## Validate And Commit

Use agent validation (`docs/development/agent-validation.md` in the target project) for gate selection and equivalent fallbacks. Reuse evidence for unchanged relevant code/configuration/dependencies; do not rerun successful suites merely to prepare a commit or install another task runner. When the HTTP contract changes, verify generated artifacts came from `openapi/openapi.yaml`.

After exact staging, inspect the staged inventory and confirm it covers the intended slice. The commit hook runs `just check-staged` against an isolated snapshot of the actual index; `just check-staged-plan` previews its scope. Do not manually run `check-staged` again immediately before the hook, or run `just check`, `check-changed`, domain-wide checks, or `bun run check` solely to prepare a local commit. Use focused checks to diagnose changes or hook failures. Local implementation/commit completion does not establish merge readiness; full publication gates belong to pre-push and CI. Use the documented direct equivalents when Just is unavailable.

Stage exact owned paths or hunks for one slice. Before each commit, inspect `git diff --cached --name-status` and `git diff --cached`; never use `git add -A` or `git add .` unless the frozen inventory is wholly owned, still unchanged in membership, and intentionally forms one slice.

Agent-authored ordinary commits must use:

```text
<type>(<scope>): <English summary>

- concrete change or behavior
- validation or important implementation detail
```

Allowed types are `feat`, `feature`, `fix`, `refactor`, `docs`, `chore`, `build`, and `ci`. Prefer `feat` for new feature commits; accept existing `feature` usage for compatibility. The scope is required. A normal agent commit must contain a real multiline body with at least one truthful `- ` bullet; do not pass literal `\n` text.

After each commit, re-check status and continue only through the frozen, validated slices. Report titles/SHAs, material scope, validation evidence, and excluded changes. Follow the shared failure-repair policy for safe local hook failures; stop on ambiguous ownership, missing feasible validation, or changes outside that policy. Existing commit authorization remains valid within the same target, scope, and risk.
