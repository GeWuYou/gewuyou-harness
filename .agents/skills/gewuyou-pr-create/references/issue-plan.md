# Publication helper contract

Run the harness `scripts/publication.py` through the selected member bridge.
`preflight` returns repository/head/base/base_sha and full committed scope;
`inventory` returns all remote issues and current repository template contents.
Both are read-only. Missing remote base objects require an authorized fetch first.

Prepare a JSON issue plan from those facts:

```json
{
  "repository": "owner/repo", "head": "full-commit-sha",
  "base": "integration-branch", "base_sha": "full-base-sha",
  "issues": [
    {"key": "stable-task-key", "number": 123, "resolution": "partial"},
    {"key": "another-stable-task-key", "resolution": "full",
     "template": ".gitea/ISSUE_TEMPLATE/maintenance.yml",
     "title": "Template-prefixed title", "body": "Completed factual template sections"}
  ]
}
```

Keys identify requirements, not retries. Reuse the same key after uncertain
results. The agent decides semantic matching and full/partial resolution;
the helper validates identity and template fields, and rechecks before writes.
Exact-title collisions require explicit reuse judgment, not automatic creation.

Use `ensure_pr.py --issue-plan <plan> --issue-result <journal> ... --dry-run`
to preview both issue and PR changes. The same command without dry-run executes
only within already authorized PR scope. Keep the journal outside the member
repository. It records pending creates before the request; an unresolved pending
operation blocks blind retry. Reconciled numbers become Closes/Refs lines inside
the existing managed description region. Assignment uses an exact Git-email match
among assignable users; lookup and assignment failures are reported, non-blocking.

`publication.py issues --plan <plan> --result <journal> [--dry-run]` is also
available for explicitly authorized issue reconciliation. No helper grants
publication permission, renames branches, pushes, merges, or closes issues.
