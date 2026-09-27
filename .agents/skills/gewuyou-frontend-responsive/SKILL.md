---
name: gewuyou-frontend-responsive
description: Plan, implement, or review responsive Aruhaia frontend pages and layout components with Vue 3 and Naive UI. Use when viewport or container adaptation, page width, density, overflow, touch, keyboard, or responsive acceptance behavior changes.
---

# Aruhaia Frontend Responsive

Use the target project AGENTS.md to locate responsive guidance. Inspect the affected page and its responsive contract directly; do not invoke another page-building workflow as a prerequisite.


## Workflow

1. Classify the route using the documented page patterns and inspect its manifest entry in `frontend/docs/responsive/manifest.json`.
2. Reuse `frontend/src/components/responsive/ResponsivePage.vue` and imports exposed by `frontend/src/responsive/index.ts` before creating another page-width or breakpoint abstraction.
3. Express shared behavior with semantic page width and `compact | comfortable | spacious` density. Keep container-specific adaptation in CSS and do not expose device-name booleans or duplicate route pages by device.
4. Cover the documented acceptance widths, breakpoint edges, narrow overlays, long content, keyboard focus, zoom, safe areas, and reduced motion as relevant to the change.
5. Keep manifest `exceptions` and `debt` empty unless the task explicitly authorizes a bounded exception with an owner and removal condition.

Use focused responsive checks during implementation and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project). Report manifest or behavior changes, acceptance evidence, and any visual acceptance still needed.
