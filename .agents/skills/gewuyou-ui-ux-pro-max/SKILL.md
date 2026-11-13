---
name: gewuyou-ui-ux-pro-max
description: Search UI/UX guidance for visual, interaction, accessibility, typography, color, and responsive design decisions. Skip non-visual logic and type work.
---

# UI/UX design guidance

Use the local search data as advisory evidence. Read the selected repository's
design authorities, existing components and theme tokens before applying results.
Choose the implementation stack from the actual target. Dependencies, fonts,
icons and styling infrastructure follow the active task and repository rules.

## Choose the smallest useful search

Resolve the absolute directory containing this SKILL.md as `skill_dir`, independently
of the target checkout. Run its scripts with Python 3. For example, after resolving
that directory and confirming the target uses Vue, run

```bash
python3 "$skill_dir/scripts/search.py" "keyboard focus modal" --stack vue
```

- Use one dominant intent and 2–5 meaningful terms. Select an explicit `--domain`
  for a distinct concern such as `ux`, `color`, `typography`, `icons` or `chart`.
  See [focused searches](references/search-examples.md).
- Verify relevance before applying results. For empty or off-topic results, retry
  once with a narrower query or explicit domain/stack. State the evidence gap if
  the search still misses the task.
- Use `--design-system` when the task needs a coherent overall visual direction.
  Existing pages normally reuse the repository's visual system. Read the
  [generation and persistence workflow](references/design-system-workflow.md)
  when those capabilities are needed.
- Keep private project information out of queries and generated artifacts.
  Persistence and overwrites follow the task's existing authorization.

For a consequential visual choice, identify what visitors need to accomplish on
the affected surface. Operational screens prioritize task completion and familiar
interaction. Reading surfaces prioritize comprehension. Marketing and showcase
surfaces may justify stronger visual expression when the brief calls for it.
Inspect the incumbent visual identity and preserve the requested refinement scope.
These criteria are adapted from Impeccable, with the pinned source and rationale
in [design review references](references/design-review.md).

For hierarchy, spacing, typography, colored surfaces, depth or excessive borders,
consult [Refactoring UI decisions](references/refactoring-ui.md). For a specific
concern read the relevant [quick-reference](references/quick-reference.md) section.
[Pro rules](references/pro-rules.md) includes native/mobile guidance that needs
translation to the target platform and repository. Validation timing and acceptance
come from that repository.

The [metadata](metadata.json) and [license](LICENSE.txt) preserve upstream history
and local adaptations. Follow [source maintenance](../../../docs/skill-sources.md)
for updates. Data changes use the existing relevance evaluator and unit tests,
including the seven Refactoring UI queries. Preserve their judgments and thresholds.
