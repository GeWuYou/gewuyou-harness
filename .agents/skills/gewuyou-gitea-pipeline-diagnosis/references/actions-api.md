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

Workflow triggers, revision assertions and deployment policy belong to the selected
repository. Inspect that repository before interpreting a manual run. Adapter
membership does not authorize reruns, dispatches or deployment.
