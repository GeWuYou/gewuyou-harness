# Diagnosis and repair procedure

## Target and tools

1. Resolve the requested commit with `git rev-parse --verify '<input>^{commit}'`; default to `HEAD`. Retain the spelling and full SHA. Do not checkout or reset the user's worktree.
2. Read the selected adapter's hosting identity. Use existing Tea authentication for
   Gitea or gh authentication for GitHub; missing tools or permissions are evidence
   gaps, never a reason to send the request to a different server.
3. Use the helper through the harness bridge. Explicit `--provider`/`--api-url`
   are for declared standalone targets, not overrides of conflicting adapter data.
4. Missing remote authentication prevents remote evidence, not declared local
   policy checks. `--no-remote` keeps the operation offline from platform APIs.

## Helper modes

Run through the harness bridge so the adapter supplies the selected checkout and
ci-report capability. That capability accepts an appended workflow directory
and returns a JSON findings array; an absent mapping is reported as unavailable local evidence without blocking remote diagnosis.

For an authorized repair of the current checkout:

```bash
python3 <harness>/.agents/skills/gewuyou-pipeline-diagnosis/scripts/diagnose_pipeline.py --sha HEAD
```

For a non-mutating diagnosis, including all explicit read-only requests:

```bash
python3 <harness>/.agents/skills/gewuyou-pipeline-diagnosis/scripts/diagnose_pipeline.py --sha HEAD --read-only
```

Append `--repo OWNER/REPO --login NAME` only when the target/login are known. Append `--no-remote` to either command to restrict evidence to the checkout. For a non-mutating repair preview of another commit or dirty workflow paths, use `--snapshot-only --no-remote`; it transforms a temporary archive and never writes the checkout.

Current-worktree repair requires the target to resolve to `HEAD` and all existing selected workflow paths to be clean. The helper reports `blocked` without writing if either precondition fails. The provider opts into a known repair strategy; Gitea enables `bash-cache`, while GitHub repairs follow member-owned tools. The built-in strategy applies deterministic transformations, such as explicit Bash shell declarations and safe architecture-aware cache key fixes, then reports exact changed paths and before/after validator results. A pre-existing workflow edit never authorizes overwriting another owner's changes. Other clean, task-owned source repairs may continue after separating ownership.

`not_applicable` means no known helper transformation matched; it does not prove CI is healthy. The helper cannot repair runner scheduling, application behavior, E2E journeys or security findings automatically. Follow their evidence into the owning source paths when repair is authorized.

## Evidence and repair loop

Inspect the first actionable failure before downstream effects:

- Missing run or SHA mismatch: verify the selected platform ref, event, any declared revision assertion, checkout and Actions enablement.
- Failed setup: inspect runner image, private action resolution or pinned toolchain before product tests.
- Failed governance: use the existing repository validator and its precise finding.
- Failed backend/frontend/Compose/E2E/security job: fetch only its failure-centered log excerpt, reproduce the affected check locally, repair the owning source/config path, then validate.
- Skipped aggregate check: treat as an upstream failure consequence.

Use `--logs` for implicated failed-job excerpts through the provider; redact secrets and retain bounded excerpts. Do not dump all jobs or rerun remotely while diagnosing.

For authorized repair, continue safe workflow, shell, path, cache, environment, test, application, Dockerfile, Compose and pinned-tool corrections until affected gates pass or a concrete blocker is established. A failing job alone does not make a local fix high-risk. Demonstrate stale/flaky expectations before changing tests, preserve meaningful assertions, and validate the affected journey. Security scan fixes must preserve explicit runtime/deployment behavior and must not silently change authentication or authorization policy. Pinned tool corrections must preserve existing lock/checksum and validation contracts; broad upgrades require a separate concrete proposal.

Local validation is not evidence that a remote job has passed. Report missing remote evidence explicitly; do not rerun, dispatch or deploy merely to obtain it without the corresponding authorization. Reuse applicable validation evidence and close out according to the selected repository's validation guidance.

For an assignment that includes remote delivery, arm one read-only task monitor
for the exact repository/PR/head after publication. Follow
[event-driven waiting](../../../../docs/task-lifecycle.md#event-driven-waiting)
and the [client mapping](../../../../docs/agent-adapters.md#completion-and-wake-up).
Read the saved terminal event, reconcile the current remote head and run identity,
then diagnose its first actionable failure. Keep absent or incomplete required
checks pending. After an authorized fix is pushed, replace the superseded watch
with one for the new head. The delivery owner handles successful CI through
verified merge and resource release. A diagnosis-only worker returns its evidence
to that owner.
