# Refactoring UI: focused design decisions

Use this reference for hierarchy, spacing, typography, colored surfaces, depth, or over-divided layouts. Search the matching Issue in `data/ux-guidelines.csv` with `--domain ux`; use a separate query with the target `--stack` for implementation guidance. These are advisory refinements of existing components and tokens, not a replacement design system.

| Searchable Issue | Decision and acceptance | PDF pages |
| --- | --- | --- |
| De-emphasize Surroundings | When the main item still competes with its neighbors, reduce secondary weight, saturation, or decoration before adding more emphasis. Secondary content must retain readable contrast and accessible names. | 39–40 |
| Nonlinear Spacing Scale | Use fine steps for close relationships and wider steps as group spacing grows. Select existing tokens by relationship; do not proliferate almost-identical large values or apply a rigid increment to every size. | 60–64 |
| Mixed Text Baseline | Align related text of different sizes by baseline when sharing a row, including a heading and nearby text action. Let content wrap and preserve control hit areas; geometric centering can still suit icons or unrelated controls. | 102–104 |
| Colored Surface Secondary Text | Pick a secondary foreground that belongs to the colored surface. A gray chosen on white may look disconnected or lose contrast elsewhere. Use surface-specific theme tokens and measure contrast in both themes; do not lower whole-element opacity as a shortcut. | 36–38 |
| Adaptive Line Height | Longer lines and smaller text generally need more leading; larger display text often needs less. Start from existing typography tokens and check real scripts, wrapped headings, accents, zoom, and user spacing overrides. The book's numerical examples are not universal constraints. | 105–108 |
| Dual Shadow Roles | A broad, soft cast shadow establishes depth; a tight contact shadow defines proximity to the surface. Reduce the contact component as elevation increases. Reuse theme elevation tokens and inspect light/dark surfaces rather than adding arbitrary shadow layers. | 163–166 |
| Border Alternatives | Try spacing between groups, surface contrast, or restrained shadow when repeated dividers create clutter. Keep borders or other visible cues needed for input affordance, focus, selection, and non-text contrast. | 206–209 |

## Source and application boundary

Conceptual source: *Refactoring UI*, Adam Wathan and Steve Schoger. Page numbers refer to the supplied 218-page Chinese PDF (viewer page numbers coincide with the relevant printed pages). Reviewed 2026-09-14 against the listed passages. The wording above and the seven dataset rows are original summaries; no book pages or illustrations are distributed. The book is not covered by the upstream skill's MIT license.

The target repository's existing components, theme tokens, responsive content flow and accessibility authorities remain the implementation baseline. Preserve accessible form labels, normal-text contrast of at least 4.5:1 (large text 3:1), and visible focus. Do not introduce fonts, dependencies, raw global scales, or a new styling system for these refinements.

The seven representative queries and preselected Issue identities live in `scripts/tests/fixtures/refactoring-ui-cases.json`; the regression test requires each expected rule in the first three results. This verifies these queries, not every possible wording or every rule in the broader quick reference.
