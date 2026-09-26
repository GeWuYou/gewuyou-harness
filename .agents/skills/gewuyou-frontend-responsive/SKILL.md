---
name: gewuyou-frontend-responsive
description: Plan, implement, or review responsive Aruhaia frontend pages and layout components with Vue 3 and Naive UI. Use when viewport or container adaptation, page width, density, overflow, touch, keyboard, or responsive acceptance behavior changes.
---

# Aruhaia Frontend Responsive

Read `frontend/docs/responsive-design-guidelines.md`; use `frontend/docs/README.md` to select page or visual/interaction authorities when relevant. Follow root task-based skill routing, reusing completed reading and searches. Apply `gewuyou-frontend-page-builder` for page-level changes; for planning or review, assess the same responsive contract without executing implementation steps.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Workflow

1. Classify the route using the documented page patterns and inspect its manifest entry in `frontend/docs/responsive/manifest.json`.
2. Reuse `frontend/src/components/responsive/ResponsivePage.vue` and imports exposed by `frontend/src/responsive/index.ts` before creating another page-width or breakpoint abstraction.
3. Express shared behavior with semantic page width and `compact | comfortable | spacious` density. Keep container-specific adaptation in CSS and do not expose device-name booleans or duplicate route pages by device.
4. Cover the documented acceptance widths, breakpoint edges, narrow overlays, long content, keyboard focus, zoom, safe areas, and reduced motion as relevant to the change.
5. Keep manifest `exceptions` and `debt` empty unless the task explicitly authorizes a bounded exception with an owner and removal condition.

Use focused responsive checks during implementation and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project). Report manifest or behavior changes, acceptance evidence, and any visual acceptance still needed.
