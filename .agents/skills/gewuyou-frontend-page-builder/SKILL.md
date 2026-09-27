---
name: gewuyou-frontend-page-builder
description: Plan, implement, or review Aruhaia reader and creator pages with Vue 3 and Naive UI. Use for new pages, page-level redesigns, or substantial interaction and layout changes.
---

# Aruhaia Frontend Page Builder

Use the target project AGENTS.md to find applicable frontend, component and design guidance. A new page follows the existing visual system unless the task asks for a new direction. Read only guidance relevant to the affected page; planning and review do not require implementation steps.


## Declare the page contract

Classify the surface before implementation:

- `reader`: distraction-free long-form reading, navigation, progress, and accessibility;
- `catalog`: discovery, search, filters, ranking, and collection scanning;
- `work-detail`: work metadata, chapter entry points, and reading decisions;
- `creator`: drafting, editing, saving, previewing, and publishing workflows;
- `account`: user-owned settings and content summaries;
- `shell`: global navigation, route outlet, and shared providers.

For another type, state its primary user goal, information hierarchy, actions, state set, responsive behavior, and acceptance checks before coding.

## Build rules

- Apply root stack and import constraints; translate advisory UI/UX results into existing Naive UI components and theme tokens.
- Keep reusable layout in `layouts`, shared presentation in `components`, route pages in `views`, and remote requests in `api`; do not place page state in generated API files.
- Optimize reader surfaces for typography and focus; optimize creator surfaces for clear save state, unsaved-change safety, and recoverable errors.
- Define loading, empty, error, disabled, success, and destructive-confirmation states when relevant. Do not represent state through color alone.
- Ensure narrow viewport behavior, keyboard focus, text overflow, long localized copy, and light/dark theme readability.
- Prefer Naive UI theme tokens and component props over brittle DOM selectors or parallel CSS design systems.

Use focused behavior checks during implementation and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project). Report the material page/state and responsive-manifest changes, validation evidence, and any visual judgment left for human acceptance.
