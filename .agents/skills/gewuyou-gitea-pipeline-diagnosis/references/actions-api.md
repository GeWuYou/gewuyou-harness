# Gitea Actions evidence map

Use the official Tea CLI as the transport; do not store a second token or URL in the
repository. Tea 0.14.x exposes the following read-only calls:

```text
tea actions runs list --repo OWNER/REPO --login NAME --output json
tea api --login NAME /repos/OWNER/REPO/actions/runs/RUN_ID
tea api --login NAME /repos/OWNER/REPO/actions/runs/RUN_ID/jobs
tea actions runs logs RUN_ID --job JOB_ID
```

The run object is matched by `head_sha`, `head_branch`, and `event`. The jobs response
contains a `jobs` array; use `conclusion` and the nested step conclusions to identify the
first actionable failure. A skipped aggregate job such as `Required checks passed` is
downstream evidence, not an independent root cause.

The Gitea authority and source-revision contract is defined in
`docs/architecture/adr-001-github-gitea-authority.md`. Gitea push directly starts CI.
For manual CI execution, optional `expected_sha` must be a full SHA matching both
`gitea.sha` and the checked-out revision; an empty value trusts the selected Gitea ref.
CI must not dispatch deployment workflows. Write endpoints and rerun/dispatch commands
require action-specific authorization; existing authorization remains valid unless the
target, scope or material risk changes. A diagnostic or local repair request alone does
not grant it.
