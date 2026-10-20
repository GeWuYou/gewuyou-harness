---
name: gewuyou-commit
description: Prepare accumulated task changes for a commit, or create a scoped commit when authorized. Preparation alone does not commit.
---

# Commit

If the member provides structured execution reports, use them to distinguish
passed checks, gaps and interrupted runs. Compare their input bindings before
reusing evidence; a working-tree report never certifies different staged content.

Use the selected repository's instructions and validation entrypoints. A commit
request includes necessary test updates, scoped checks and repair of task-caused
failures. A preparation-only request stops before staging or committing; user
satisfaction alone is not commit authorization.

1. Inspect the branch, staged inventory and accumulated task diff, including new,
   deleted and renamed files and affected consumers. Reconstruct scope from the
   actual changes and task context, not just the last iteration or a handoff note.
2. Add/update meaningful tests: relevant normal, rejection and failure paths for
   new behavior, regression coverage for fixes, and preserved behavior for
   refactors. Reuse sufficient existing tests; do not mechanically add tests or
   change assertions merely to match the implementation.
3. Reuse passing evidence while relevant code, configuration, dependencies and
   environment remain unchanged. Run repository-owned scoped checks and explicit
   consumer tests missing from automatic selection. No matching tests or an empty
   selection is a coverage gap, not a pass. Do not escalate to full gates just
   because a commit is requested, or pre-run checks the installed hooks will run.
4. Repair task-caused failures and rerun affected checks only. Missing prerequisites
   and failed required checks block preparation; report the concrete gap and next
   step. Report unrelated existing failures separately, following repository
   policy, without expanding scope or weakening checks.
5. Before an authorized commit, stage only task-owned paths or hunks and review
   the actual staged content. Evidence from the working tree applies only when
   all relevant inputs match the proposed commit. Partial staging or uncommitted
   dependencies can invalidate it; use existing repository snapshot validation
   where sufficient, otherwise report the blocker. Do not stage unrelated work
   or build a new snapshot test system to make the evidence fit.
6. Use the repository's message format and installed hooks, commit only the
   reviewed scope, and report checks run, reused evidence and pending CI acceptance.

Preserve existing authorization for the same scope, including the standing
autonomous delivery preference in AGENTS.md unless explicitly limited. A local
commit does not establish CI success. Later push/PR steps reuse valid
evidence; changed inputs or concrete failures justify affected checks.
