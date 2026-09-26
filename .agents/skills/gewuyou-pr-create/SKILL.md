---
name: gewuyou-pr-create
description: Create or reconcile the current Aruhaia Gitea pull request through an idempotent helper. Use after the legal task branch is safely pushed; do not use for implicit commits, pushes, or unguarded auto-merge.
---

# Aruhaia PR Create

Use this skill only when the user requests PR creation, reconciliation, or diagnosis. Root `AGENTS.md` remains authoritative. This adaptation is based on Graft revision `66164821c454c37e31626967c0bfb680c8d10777`.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Prepare Evidence

1. Inspect the branch, upstream, status, merge-base diff, commits, changed modules, root `AGENTS.md`, relevant repository documentation, `openapi/openapi.yaml` when the HTTP contract is affected, and actual validation results.
2. Require a pushed `<type>/<lowercase-kebab-topic>` branch using `feature`, `fix`, `refactor`, `docs`, `chore`, `build`, or `ci`. Detached HEAD and the repository default branch are rejected. PRs target `test` by default.
3. Write an evidence-based description to a temporary file outside the repository. Lead with the problem and resulting behavior; include actual validation and material compatibility or deployment risks. Scale detail to the change and repository template; omit empty sections and unsupported claims. Reuse still-valid results according to agent validation (`docs/development/agent-validation.md` in the target project).

## Reconcile Through The Helper

The helper dynamically discovers `owner/repo` from the Gitea `origin`, reads repository metadata through `tea api`, and creates or updates one Gitea pull request. It reuses one matching open PR and fails closed on ambiguity. It owns only its legacy `aruhaia-pr-create` description and metadata marker regions, preserving human or reviewer content elsewhere.

```bash
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --dry-run --description-file /tmp/gewuyou-pr-description.md
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md --format json
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --description-file /tmp/gewuyou-pr-description.md --json-output /tmp/gewuyou-pr.json
python3 <harness>/.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py --base main --description-file /tmp/gewuyou-pr-description.md
```

The helper targets `test` by default. `--base` and `--title` are explicit overrides, so `--base main` deliberately targets `main`. `--description-file` is required and rejects empty text or reserved markers.

The repository's Gitea integration does not provide a dependable auto-merge contract. The helper therefore refuses auto-merge requests; merging remains an explicit Gitea UI/API operation after review and checks.

Report whether the PR was created, reused, updated, dry-run only, or blocked, with its URL and head/base or concrete diagnostic. The helper never commits or pushes. Existing PR authorization remains valid within the same target, scope, and risk; merging and auto-merge remain separate actions.
