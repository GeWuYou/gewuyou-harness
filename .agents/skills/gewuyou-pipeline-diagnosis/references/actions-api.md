# Actions evidence boundary

Use the harness hosting provider for run inventory, exact run readback, jobs and
failed-job logs. It pins the selected host and repository and handles pagination.
Gitea uses Tea; GitHub uses gh. Do not store a second token or hardcode another
server in diagnosis code.

Match requested SHA, head branch and event before attributing a failure. Inspect
failed steps before downstream skipped aggregates. `--logs` adds bounded redacted
failure excerpts; expand only an implicated job when more evidence is needed.
Unavailable logs are recorded per job so run and failed-step evidence is retained.

Provider workflow locations, authentication, pagination and optional repair
strategies follow the [hosting contract](../../../../docs/hosting.md#pipeline-diagnosis-provider-contract).

Workflow triggers, revision assertions and deployment policy belong to the member.
Diagnosis does not authorize reruns, dispatches, cancellation or deployment.

Provider semantics: [GitHub Actions API](https://docs.github.com/en/rest/actions/workflow-runs),
[Gitea API](https://docs.gitea.com/development/api-usage/).
