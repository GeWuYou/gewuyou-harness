# Adapter schema 1

> Adapter schema 1 & storage guide. Read only when creating, editing, or troubleshooting a workspace adapter; skip during ordinary product tasks.

An adapter is data describing repository composition, relationships, capability
mappings and cross-repository workflows. Member repositories own their source,
AGENTS.md, skills, design and engineering rules. Neither core nor adapter copies
those rules. Core code must not branch on product names. New product variation
must become a generic parameter or stay in its owning repository.

## Manifest

Optional `worktree.runtime` references `status` and `destroy` capability names,
plus optional `bind` and `recover` capability names, all owned by the same member
at its root. `status` uses effect `check`; `destroy`, `bind`, and `recover` use
`service`. When `bind` is declared, `acquire` invokes it with `PREVIEW_TASK_ID` to
pre-bind the checkout to its lease, and `release` destroys it even when no process
was launched. See [task lifecycle](../task-lifecycle.md) for the JSON identity
and guarded cleanup protocol. Existing schema 1 adapters without it remain valid.
`--checkout` selects a registered member worktree without altering local mappings.

`workspace.toml` accepts only these tables; unknown fields and unsupported versions fail.

- `workspace`: required `schema = 1`, `id`; optional `default_member`,
  stable operational `marker_prefix` and publication `default_base_branch`.
- `members.<id>`: one distinct Git checkout per member, with `role`, optional
  `required_files` relative to its root, optional `repository` remote identity and `hosting` table. Hosting declares
  `provider` (`gitea`, `github` or `gitlab`), optional credential-free `api_url`,
  `merge_method` (`merge`, `squash` or `rebase`), and optional `merge_queue` boolean
  (when `true`, `merge_pr.py --execute` blocks direct merges unless `--bypass-merge-queue`
  is explicitly passed, while still allowing worktree release after the queue merges a PR;
  workspace context reports it with `merge_method` so agents apply the
  [merge-queue lifecycle rules](../task-lifecycle.md#merge-queue-repositories)).
  See [hosting](../hosting.md).
  Remote identities normalize HTTPS/SSH transport, without contacting the remote.
- `capabilities.<id>`: required `member`, nonempty string-array `argv`,
  `effect` (`check`, `generate`, `service`, `publish`, `deploy`), optional
  repository-relative `cwd` (default root). Arguments are passed directly,
  without shell interpolation, eval, templating or imported adapter code.
- `[[relations]]`: `from`, `to`, `kind`; endpoints must be distinct declared
  repositories. It describes topology, not an automatic scheduler.
- `workflows.<id>.steps`: an ordered array of capability names. Invoked only
  explicitly; stops at the first nonzero status and returns that status.
  No automatic retry, rollback, multi-repository commit or background service.
- `worktree`: optional `base_ref` and `shared_links` (source/target pairs).
  Used by the numbered pool helper when supported by the selected member. Links are optional and bounded
  to repository-relative paths; no built-in product file list.
- `reporting`: optional `enabled` boolean (default `true`). Controls whether
  substantive completed tasks write a default delivery report (client native
  report artifact or `evidence/report.md`; see [reporting](../reporting.md));
  set `enabled = false` to opt out for a workspace. Surfaced as
  `reporting.enabled` in `workspace context` (including `--compact`) and
  `workspace start`.

Capabilities are trusted local commands, like scripts in a checked-out repository.
Parsing does not execute them. An effect label informs the agent; it does not
grant authorization or provide an OS sandbox. Review an adapter before running it.

The optional `ci-report` capability supplies a JSON findings array and accepts
an appended workflow-directory argument for the Gitea diagnosis helper. Other
projects need not declare or implement it.

The optional `evidence-upload` capability (effect `publish`) enables screenshots in
PR descriptions. The PR helper appends one absolute image path and expects stdout
`{"url": "https://…"}`; a nonzero exit or another reply blocks the PR write.
Without it, local images become text notes. See [reporting](../reporting.md).

## Local binding and context

The ignored targets file maps each workspace id to an adapter path, and each
member id to a checkout root. Paths resolve relative to that file. Default
selection is local convenience; the resolved identity and HEAD appear in context.
Each local member may also declare `hosting.provider` and `hosting.api_url` for
existing adapters and local server aliases. A local provider must agree with an
adapter declaration. Merge policy follows the member's owning rules. Local API
mapping overrides the adapter address without rewriting its manifest.
Missing mappings, mismatched ids/remotes, duplicate checkouts, missing required
files, invalid references and path escapes fail without selecting another target.

`workspace context` (including `--compact`) exposes `adapter_guidance.path` and
`adapter_guidance.exists` for the adapter's conventional `README.md`, alongside
member instruction paths. Read that README for adapter usage, local resource use
and links to repository-owned policy. Delivery, waiting and handoff decisions
follow current user instructions, then the selected repository's rules and the
authorities it names, then adapter supplements, then harness defaults. Resolve
conflicts in that order. Keep member business and engineering rules in their
owning sources and link to them. A missing README is reported without invalidating a schema 1
adapter; no policy is inferred from an absent file. Context reports paths, not
file contents, and does not execute adapter prose or enable remote actions.
The agent reads relevant member instructions, including nested ones, before editing. Plain multi-root editor files do not load skills or grant
access. If the client cannot access a configured sibling checkout, add that
workspace through the client's normal mechanism; do not bypass its permissions.

## Storage and maintenance

The recommended local collection is `.harness-adapter/<workspace>/` under the
canonical primary harness checkout. The harness ignores this collection. Each
adapter contains its own `workspace.toml` and conventional `README.md`.
The tracked `adapters/gewuyou-example-adapter/` remains the reusable template.

Choose the version-management mode that fits the user's sharing and backup needs.

| Mode | Git root | Maintenance |
| --- | --- | --- |
| Private collection repository | `.harness-adapter/` | Commit and synchronize the adapters together with the user's private remote |
| Independent adapter repositories | Each `.harness-adapter/<workspace>/` | Commit and synchronize each adapter with its own remote |
| Local directories | Files maintained locally | Use the user's chosen backup process |

The loader reads the same manifest in all three modes. Existing explicit adapter
paths outside the collection remain supported. Harness session refresh updates
the core repository. Adapter synchronization follows the selected mode and its
own authorization.

From the stable primary harness checkout, create a new adapter directory and
copy only the two template files. These commands require a new destination.

```bash
mkdir -p .harness-adapter
mkdir .harness-adapter/example
cp adapters/gewuyou-example-adapter/workspace.toml .harness-adapter/example/
cp adapters/gewuyou-example-adapter/README.md .harness-adapter/example/
```

Choose one of the following setup operations for the selected mode.

- For a new private collection repository, run `git init .harness-adapter`.
  Save its adapter directories together with `git -C .harness-adapter add example`
  and `git -C .harness-adapter commit -m "Add example adapter"`.
- For a new independent repository, run `git init .harness-adapter/example`.
  Save it with `git -C .harness-adapter/example add workspace.toml README.md`
  and `git -C .harness-adapter/example commit -m "Add workspace adapter"`.
- For local directories, edit the copied files and use the user's backup process.

For either Git mode, an existing repository can be cloned into the corresponding
Git root with `git clone <user-selected-remote> <new-git-root>` before adding or
editing adapters. Use the remote and branch selected by the user for later
synchronization. Keep credentials in the Git credential mechanism or environment.

Bind each workspace explicitly in the ignored primary `.local/targets.toml`.

```toml
[workspaces.example]
adapter = "../.harness-adapter/example"
```

To scaffold and bind a new workspace adapter automatically, run
`python3 scripts/harness.py workspace add <workspace> --repo <path-or-url>`
(use `--dry-run` to preview). On a fresh machine with `.harness-adapter/` already
cloned, inspect adapter health with `python3 scripts/harness.py adapter status`
and restore bindings/checkouts with `python3 scripts/harness.py workspace bootstrap`
(dry-run by default; pass `--apply` and optionally `--interactive`).

To retire a managed workspace, run `python3 scripts/harness.py workspace remove <workspace>`
(dry-run by default). Unbinding keeps adapter directories intact unless
`--delete-adapter` (or `--all`) is passed. For a private collection Git
repository (`.harness-adapter/.git`), deleting an adapter directory leaves an
unstaged deletion inside `.harness-adapter/` and never auto-commits or pushes;
for an independent adapter repository, uncommitted or unpushed changes block
deletion unless `--discard-git-state` is given; external adapters outside
`.harness-adapter/` also require `--allow-external-adapter`.

Paths resolve relative to that targets file. For harness worktrees, set
`GEWUYOU_TARGETS_FILE` to the absolute path of the primary checkout's targets
file. Run harness commands from the stable checkout and pass task checkouts
explicitly. This shares the collection through the existing mapping mechanism.

## Example and validation

Edit the copied manifest to map existing repository entrypoints, and put machine
bindings in `.local/targets.toml`. Run `validate` without product checkouts, then
`workspace doctor` with local checkouts, and finally a focused declared check.
The template contains no product-specific files.

Validation rejects adapter skill catalogs and instruction files. This catches
structural mistakes, not arbitrary prose semantics; review still ensures README
text does not duplicate business or engineering rules. It does not ban README
documentation about topology, capability mapping or workflow usage.
