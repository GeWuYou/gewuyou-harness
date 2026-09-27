---
name: gewuyou-frontend-behavior-investigation
description: Investigate unexplained browser interaction or lifecycle behavior using bounded evidence and temporary probes.
---

# Frontend behavior investigation

Compare the expected behavior with source, focused tests and observed DOM state. Use a runtime probe only when it distinguishes plausible causes; bound the captured fields and remove temporary instrumentation after diagnosis. Promote reproduced findings into a focused regression check when implementing a fix. Follow the member repository's framework and component guidance.

Use [evidence gate](references/evidence-gate.md), [event schema](references/event-schema.md) and [cleanup](references/promotion-cleanup.md) only when a probe needs them. [Vue probes](references/vue-probes.md) are optional technique examples for repositories that already use Vue; they do not prescribe a framework.
