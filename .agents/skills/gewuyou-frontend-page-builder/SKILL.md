---
name: gewuyou-frontend-page-builder
description: Implement or review a page or substantial interaction change using the selected repository's design system.
---

# Frontend page builder

When the member exposes a preview lifecycle, read its status before observing the UI.
Match checkout and instance identity, use the reported URL, and state whether data
comes from mocks or the real API. Capture the changed page or interaction in the
member's designated output location. Service readiness alone is not visual acceptance.

For visible or interactive changes, perform bounded browser acceptance of the
actual changed behavior and relevant persistence/permission outcomes. Use the
current chat's in-app browser and product-owned synthetic fixtures. If these
outcomes are verified, continue authorized delivery without asking the human to
repeat the steps. Escalate only a concrete subjective choice, required human
operation or evidence gap. If human input is needed, preserve the preview and
mark its tab for handoff; otherwise stop services after acceptance and retain
data until verified merge and worktree release. See [task lifecycle](../../../docs/task-lifecycle.md).

Start from the user goal and inspect the repository's existing pages, design tokens and component conventions. Define only relevant loading, empty, error, success and destructive-action states. Reuse existing primitives and account for keyboard access, narrow layouts and long content. During iteration, inspect the changed effect; defer routine automated test updates and systematic acceptance to commit preparation, unless explicitly requested or needed for a concrete diagnosis. At preparation, verify affected states and consumers using the repository's checks. Implementation structure, frameworks, dependencies and acceptance criteria come from the repository; this skill defines no product taxonomy.
