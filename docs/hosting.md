# Repository hosting

The harness owns a common hosting interface with built-in Gitea, GitHub and GitLab
implementations. Workspace adapters select a provider; they do not implement API
clients. Member repositories still own branch naming, required checks, merge
methods, engineering rules and release policy.

```toml
[members.service.hosting]
provider = "gitea"
# Required for a Gitea SSH origin; optional for a conventional HTTPS origin.
api_url = "https://git.example/api/v1"
merge_method = "merge"
```

For GitHub use `provider = "github"`. `github.com` is recognized without a
declaration; other hosts need explicit selection. GitHub Enterprise uses its
selected host's conventional `/api/v3` API through `gh`. GitHub uses the selected host (with `api.github.com` for `github.com`).
For GitLab use `provider = "gitlab"`. `gitlab.com` is recognized without a
declaration; self-hosted GitLab instances need explicit `provider = "gitlab"` and
use `/api/v4` through `glab` (supporting nested group/subgroup repository paths).
Gitea permits an explicit `api_url` mapping for an alternate address of its Git
server; it is never inferred from Tea's default login. Tea still enforces its
login host, and merged proof compares the API target with the fetched Git origin. SSH aliases
are resolved through local SSH configuration; SSH-only Gitea origins need an
explicit HTTP API address. No credential is stored in adapter data.

Existing schema 1 adapters remain valid. Unknown hosting only blocks remote
operations, not local commands. Migrate existing Gitea adapters by adding their
provider before running remote publication, audit, merge or queue commands. The
ignored local member binding can alternatively declare `hosting.provider` and
`hosting.api_url`; this is the place for machine-specific API address aliases.
A declared provider cannot be overridden locally, and merge method stays with
the member's owning policy. These settings are merged in memory, not written to
the adapter manifest.
`workspace context`, including compact output, reports resolved hosting identity
or the reason it is unresolved, without contacting a platform.

The bridge exports `GEWUYOU_HOSTING` with the adapter settings and origin. Remote
helpers also accept `--provider`, `--api-url` and `--merge-method` for explicit
invocations such as harness self-maintenance. Conflicting settings are rejected.
The API endpoint, repository, provider and configured origin are pinned in new
PR bindings and merge proofs. Existing bindings without that metadata are
verified against the current origin and exact PR source before use.

Gitea uses existing Tea authentication; GitHub uses existing `gh` authentication;
GitLab uses existing `glab` authentication (`--hostname <host>`).
Requests specify the selected server and repository. Missing tools, authentication,
permissions, malformed responses and unsupported operations are blockers, not
empty inventories or permission to try another platform. JSON write payloads go
through stdin, with no shell interpolation. Credentials and raw CLI errors are
not copied to workflow reports.

The common operations cover repository metadata, issues and assignment, PR
inventory/create/update, branch heads, checks/reviews/protection, immediate or
automatic merge, and Actions runs/jobs/logs. Only provider implementations call
platform endpoints. Pagination detects repeated pages and never treats a short
page as a complete inventory. GitHub audit reads PR details for authoritative
merge state; checks include commit statuses and check runs with application
identity. Effective rules and server merge readiness are checked before an
immediate merge; unknown or unavailable rules block it.

Issue assignment matches the selected repository's effective Git email against
assignable users. On github.com it also recognizes the documented
[`noreply` formats](https://docs.github.com/en/account-and-profile/reference/email-addresses-reference#your-noreply-email-address):
`ID+USERNAME@users.noreply.github.com` uses the remote numeric account ID (which
survives username changes), while `USERNAME@users.noreply.github.com` uses the
case-insensitive login. Public profile email may be empty. This inference is not
applied to Gitea or GitHub Enterprise accounts. A display name or authenticated
API account alone is insufficient; ambiguous identities and lookup/assignment
failures remain non-blocking and are reported without guessing.

Explicit merge method wins, otherwise the platform default is used. GitHub has
no repository default merge style, so `merge` is selected if allowed; configure
an allowed method when it is unavailable. Automatic merge is explicitly requested,
pins the source SHA and reads back once. Gitea scheduling is established by
the documented HTTP 201 scheduling receipt plus exact-head PR readback; missing
receipt/status evidence is a blocker, not a queued-state claim. `enabled` or `queued` is pending delivery.
Unsupported setup returns a blocker and preserves the published PR identity.
Neither provider bypasses protection or deletes the remote source branch.

`acquire` fetches Git origin, then allocates locally under the existing manager
lock. It never queries platform APIs or recovers another task. At capacity it
reports the blocker; `audit --remote`, `recover` preview and `recover --execute`
are explicit maintenance. Holds, limits, source changes and runtime identity
checks still protect release. Remote follow-up follows the
[task lifecycle's rule order](task-lifecycle.md), including the project's waiting,
monitoring and handoff responsibilities. Platform support grants no additional
polling or cleanup authority.

## Pipeline diagnosis provider contract

`gewuyou-pipeline-diagnosis` owns the shared evidence/repair procedure. The
`PROVIDERS` registry in `scripts/hosting.py` supplies adapter classes to the factory,
CLI provider choices and workspace validation. Each adapter owns its public-host
detection, API-base resolution and validation, authentication and pagination.
Workspace adapters select registered providers through the existing schema 1
hosting declaration.

The CI interface returns dictionaries with stable fields. `runs(sha)` returns
runs for the exact commit; `get_run(id)` reads back its identity and source.
Runs expose `id`, `head_sha`, `head_branch`, `event`, `status`, `conclusion` and
`html_url`, with optional fields absent when the server cannot supply them.
`jobs(run_id)` supplies `id`, `name`, `status`, `conclusion` and optional `steps`
with `name` and `conclusion`. `job_log(run_id, job_id)` returns text through the
provider's CLI. Provider-specific response shapes must be normalized at this
boundary. The shared Actions endpoints serve the two built-in providers; another
platform can override these operations.

`workflow_directory` selects `.gitea/workflows`, `.github/workflows` or `.gitlab`
(with GitLab issue templates under `.gitlab/issue_templates`).
`workflow_repair` is an optional strategy key. Gitea opts into the existing
`bash-cache` transformations; GitHub and GitLab have no built-in repair strategy. Every
strategy requires the member's `ci-report` capability and retains the clean-file,
exact-HEAD and snapshot guards. An absent capability is unavailable local policy
evidence and remote diagnosis can still proceed.

`--logs` adds bounded redacted excerpts. A missing job log is recorded on that
job while retaining run and failure evidence. Diagnosis never implicitly reruns,
dispatches or deploys workflows. Repository-owned source fixes and validation
remain with the member.

To add a provider, implement and register its adapter, declare the workflow
location and any supported repair strategy, and exercise the shared contract
tests. Add a repair strategy only when the new platform needs distinct local
transformations. Update the supported-provider documentation with the adapter.
