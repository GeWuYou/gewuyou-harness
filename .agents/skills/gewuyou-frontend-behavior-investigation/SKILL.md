---
name: gewuyou-frontend-behavior-investigation
description: Investigate uncertain Aruhaia Vue frontend behavior with evidence-gated probes and cleanup. Use when static source, tests, DOM inspection, and documented contracts do not explain an interaction or lifecycle issue.
---

# Aruhaia Frontend Behavior Investigation

Adapted from `../Graft/.agents/skills/graft-frontend-behavior-investigation`; event schema, evidence gate, and cleanup guidance are retained while probes and authorities are Aruhaia-specific.

Use this skill to explain observable Vue 3 behavior before changing it. Start with static source, unit tests, browser DOM state, router lifecycle, and the Naive UI contract. Read only the relevant references in `references/` for the probe or handoff being used.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Evidence gate

- Record the question, expected behavior, current evidence, and the smallest falsifiable hypothesis.
- Prefer L0 static evidence, then L1 focused tests or DOM inspection. Use runtime probes only when those levels cannot distinguish the cause.
- A probe must have an event schema, bounded scope, and an explicit removal owner. Do not add a second logger, global monkey patch, or permanent case instrumentation.
- Promote a finding into a regression test or production behavior only after it is reproduced and tied to a repository authority.
- Remove temporary probes and verify `git diff` contains no instrumentation before closeout.

## Aruhaia constraints

Use Vue Router hooks, `<script setup lang="ts">`, composables, and direct Naive UI APIs. Keep page data loading feedback local; a root navigation indicator must not absorb every API request. Do not change OpenAPI/generated files while investigating a frontend symptom.

## Handoff

If evidence still requires a user session, provide a short reproduction recipe and exact fields to capture. After an authorized fix, complete focused regression checks and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project), reusing still-valid results.

See [evidence-gate.md](references/evidence-gate.md), [event-schema.md](references/event-schema.md), [vue-probes.md](references/vue-probes.md), and [promotion-cleanup.md](references/promotion-cleanup.md).
