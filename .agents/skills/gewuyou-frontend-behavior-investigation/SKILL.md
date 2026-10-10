---
name: gewuyou-frontend-behavior-investigation
description: Investigate unexplained browser interaction or lifecycle behavior using bounded evidence and temporary probes.
---

# Frontend behavior investigation

Compare the expected behavior with source, existing tests and observed DOM state. Run a minimal test or runtime probe only when it distinguishes plausible causes; state its diagnostic purpose, bound the captured fields and remove temporary instrumentation after diagnosis. Preserve the reproduced invariant and defer routine regression-test creation and acceptance checks to commit preparation, unless explicitly requested. Follow the member repository's framework and component guidance.

Use [evidence gate](references/evidence-gate.md), [event schema](references/event-schema.md) and [cleanup](references/promotion-cleanup.md) only when a probe needs them. [Vue probes](references/vue-probes.md) are optional technique examples for repositories that already use Vue; they do not prescribe a framework.
