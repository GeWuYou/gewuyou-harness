# Reporting

> Runtime reporting standard — load when writing task reports, board reports or PR descriptions.

One report shape for every project: a task's final delivery report (both the
conversation summary and the default delivery report below), the team
lead's board report (`board.py report`) and a PR description. A worker's
report to its lead keeps its fixed field block; the lead turns it into this shape.

## Format

Markdown is the source format. It renders in Gitea, GitHub and GitLab
descriptions, editor previews and plain terminals, it diffs line by line and it
stays cheap for agents to read and write. HTML does not render in hosted
descriptions and cannot be reviewed as a diff. A project that wants an HTML view
generates it from the Markdown as its own override; the harness keeps none.

Headings follow the conversation's language. The examples use the Chinese labels
the board report renders.

## Order

The three core sections are always present; write "unknown" (`未知`) rather than
omitting or guessing one.

1. **结论** — one line first: the outcome and its status word. Keep implemented,
   merged, deployed and accepted separate.
2. **之前** — the observed baseline: base SHA, repro output, screenshot, metric or
   code location. An unknown baseline stays unknown.
3. **改动** — what changed and why, the scope (modules, PR, commits). Not a diff dump.
4. **之后** — the result on the delivered head, observed with the same probe as
   之前 so the two compare directly.
5. **验证** — follow the [testing standard for delivery evidence](testing.md#delivery-evidence)
   when reporting changed tests, actual commands and results, and coverage gaps.
6. **遗留** — risks, decisions needed from the reader and next steps. Omit when empty.

Scale the detail to the change: a small fix can give each section one line in the
same order. Never claim an improvement that was not measured.

## Visual evidence

Capture before and after as a pair: the same route, viewport, data, zoom and
interaction state, and the same crop. Store them in the task's
[evidence directory](task-lifecycle.md#local-task-space) as
`<scenario>.before.png` and `<scenario>.after.png`. Keep originals unannotated; add
an annotated copy when a region needs pointing out. Pair animations and flows as
GIF or video the same way.

Show pairs side by side in a table, one scenario per row, followed by what to look at:

```markdown
| 场景 | 之前 | 之后 |
| --- | --- | --- |
| 列表第 2 页 | ![列表第 2 页 之前](page2.before.png) | ![列表第 2 页 之后](page2.after.png) |

看点：
- 列表第 2 页：不再重复第 1 页末尾
```

The board renders this from a requirement's `comparisons` entries
(`label`, `before`, `after`, optional `focus`). A screenshot shows appearance; it
does not establish acceptance on its own (see
[acceptance and handoff](task-lifecycle.md#acceptance-and-handoff)).

Non-visual evidence uses the same pairing: two command-output code blocks, or a
metrics table that states the method and sample count for both sides.

## Default delivery report file

Separate **raw evidence storage** from the **delivery report sink**:

- **Raw evidence directory**: task captures, original before/after screenshots,
  benchmark JSONs, acceptance logs and `uploads.json` always stay under
  `<task_local_space>/evidence/` (or `<session_local_space>/evidence/`),
  retained after worktree release for worker sharing and PR evidence upload.
- **Single-sink delivery report**: substantive completed tasks (feature
  implementation, bug fixes, refactors or deliveries) write one default
  delivery report (`reporting.enabled = true`), following the section order
  above and pairing before/after screenshots when visual or UI behavior changed:
  - **Clients with a native user-facing report artifact** (for example,
    Antigravity): write only the client's native report artifact per
    [agent adapters](agent-adapters.md#action-mapping) in this report shape,
    without duplicating `evidence/report.md`. Fall back to `evidence/report.md`
    only when no native artifact directory is available.
  - **Clients without a native report artifact UI** (Codex, Claude Code):
    write `<task_local_space>/evidence/report.md` (under
    `.local/tasks/<lease_id>/evidence/`, retained after worktree release) for
    pooled worktree tasks, or `<session_local_space>/evidence/report.md`
    (obtained via `python3 scripts/harness.py local dir --session <session>`)
    for sessions without a worktree lease.
  - **Manager-mode boards**: keep running `board.py report` to maintain
    deterministic requirement reports under the retained board space
    (`.local/boards/<board>/reports/<R>.md`); on clients with a native report
    artifact, present the rendered report through that native artifact without
    authoring a separate `evidence/report.md`.

Pure questions, read-only exploration, plan-only turns and tasks on the
[light path](../AGENTS.md#daily-work) do not write a delivery report file or
artifact; a light-path task reports in its reply. Automatic delivery reports
(both `evidence/report.md` and automatic client-native delivery report
artifacts) are skipped when the current user explicitly opts out or when the
selected workspace adapter declares `[reporting]` with `enabled = false` in
`workspace.toml` (surfaced as `reporting.enabled: false` in `workspace context`
and `workspace start`). Opting out disables automatic delivery reports without
suppressing PR descriptions, explicit `board.py report` commands or explicitly
requested reports.

## Overrides

Apply the shared rule order: the current user instruction, then the repository's
rules (its PR template and contribution guide decide section names and order),
then the adapter README, then this default. When a repository template exists,
map the three core questions into its sections instead of adding duplicates.

## Images in remote descriptions

A remote description never carries local paths: readers cannot open them and they
reveal the local machine. The PR helper rewrites every local image before writing:

- When the adapter declares an `evidence-upload` capability (`effect: publish`;
  appends one absolute image path and expects stdout `{"url": "https://…"}`),
  each image is published through that project-owned command and its link replaced
  by the returned URL. Results are cached per file content in `uploads.json`
  beside the images, so retries do not upload twice. A dry run lists planned
  uploads without running the command.
- Otherwise each image becomes a text note naming its file, and the table keeps its
  shape. Upload is off by default.

`scripts/evidence.py <description.md> [--dry-run]` applies the same rewrite for
other remote text. Publish only screenshots of synthetic fixtures without
credentials or personal data.
