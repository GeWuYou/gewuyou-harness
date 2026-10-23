---
name: gewuyou-push
description: Publish an already committed branch when the user requests a push or push diagnosis.
---

# Push

Verify the selected repository, remote, branch, upstream and commits to publish. Follow its installed hook and publication policy. Reuse existing authorization for the same scope. Do not force-push, delete remote refs or publish other branches without specific authorization. Report the pushed revision and CI status separately; successful transport is not successful CI.

Reuse applicable commit-preparation evidence; do not repeat local checks or expand to full gates merely because the user requests a push. Changed relevant inputs, concrete failures or an explicit validation request justify affected checks. Do not treat missing evidence as a pass.

## Branch Name Before Publication

Use the harness [publication preflight](../../../scripts/publication.py) through
the selected member bridge (`preflight`, optional `--base`) for read-only identity,
remote-base and complete publication scope. Its name-review recommendation requires
the repository naming policy and task judgment; it never renames or pushes.

- Before pushing, including a push preceding PR creation, query the target remote for open PRs matching the current source repository and branch. If exactly one matches, keep the established name and push the incremental commits to its verified source branch; do not rename it or create another PR. A failed query or multiple matches blocks publication rather than counting as no PR.
- If no open PR matches (including when an earlier PR was closed or merged), refresh the intended remote base and inspect the complete branch commit range and merge-base diff. Require a nonempty task scope and a name that describes that scope under the member repository's naming policy. A name is stale when it describes an earlier or unrelated task, not merely because it is old. If stale, choose a descriptive, non-conflicting name and rename the local task branch before pushing; this preparation is included in the push request. Ask only when the task scope or intended destination is ambiguous.
- Never rename a default, protected, or pool-marker branch through this flow. For a leased worktree, use a manager-supported rename that preserves lease consistency; if unavailable, report the blocker before changing the branch. Check local and remote name collisions, never force a rename, and explicitly push the renamed branch with its new upstream so the old upstream is not reused. Preserve the old remote ref; deleting it or rewriting history requires separate authorization. Read-only or preview requests only report the proposed rename and push. Report any rename and verify the published remote SHA equals local HEAD.

For harness self-maintenance only, publication preflight accepts explicit
`--harness` and `GEWUYOU_PROJECT_ROOT`. Product routing remains unchanged.
