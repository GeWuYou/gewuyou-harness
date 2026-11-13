---
name: gewuyou-engineering-analysis
description: Apply first-principles, evidence-based engineering judgment to recurring or unexplained failures, feature necessity and consequential design tradeoffs. Keep routine edits direct.
---

# Engineering analysis

Turn the current goal or issue and available repository/runtime evidence into a
supported decision and proportionate solution. Use the owning repository's rules
and sources of truth. This skill supports engineering judgment; it does not own
specialist diagnosis, implementation or delivery procedures.

Whenever this skill is used, reason from first principles, evaluate relevant
established practices and ground the recommendation in the actual project.
Scale depth to the decision; these requirements do not depend on the user
repeating them or require a fixed report format.

## Frame the decision

Establish who needs to accomplish what, the observable success condition,
necessary constraints and system invariants. Derive solution requirements from
those foundations. Separate the requested outcome from a proposed implementation,
and distinguish necessary constraints from historical implementation choices;
check whether the existing or proposed approach is still needed.
For feature evaluation, consider simplification, reuse and not adding the feature;
do not manufacture a defect or implementation merely to produce work.

Read the owning repository's relevant rules, implementation, consumers and
available runtime observations before recommending a change or claiming a cause.
Distinguish established facts, assumptions to verify, causal hypotheses and
missing evidence.
Ask only for consequential judgments or information that cannot be discovered.

## Explain the mechanism and choose a solution

For failures, connect the symptom and triggering conditions to the violated
invariant and its owning boundary. For recurrence, inspect relevant earlier fixes
and identify the condition they missed; visual similarity alone does not establish
the same cause. When evidence cannot distinguish plausible causes, propose or run
the smallest bounded diagnostic probe permitted by the request. Keep unknowns
explicit rather than guessing a root cause.

When a working path or known-good state exists, compare its relevant inputs,
configuration and boundary observations with the failing case. For ambiguous
causes, state the prediction that would support or falsify each plausible
hypothesis. Choose a bounded probe that distinguishes those predictions and vary
one relevant condition at a time. Use the original user-visible symptom to judge
the correction. Performance claims need a comparable measurement baseline.

Compare viable alternatives only where the choice matters. Recommend the smallest
sufficient change that addresses the demonstrated mechanism or user need, taking
affected consumers, compatibility and lifecycle into account. A one-line correction
can be a root-cause fix; recurrence alone does not justify a rewrite, new abstraction
or unrelated cleanup. If immediate mitigation is requested, label its remaining
mechanism and follow-up rather than presenting mitigation as a permanent fix.

For consequential abstraction choices, include everything callers must know to
use the interface correctly, including ordering, failure and configuration.
Inspect whether the proposed boundary concentrates complexity or spreads it
across callers, and what removing it would do. Ground the choice in actual
consumers and change patterns.

Identify established practices relevant to the decision; explain their principles,
applicability, benefits and costs. Consult and cite official documentation,
standards or original research when the user requests best-practice references
or other research, facts may have changed or material technical uncertainty
remains. If sources cannot be verified, disclose the evidence gap rather than
claiming authoritative support.

Map the guidance to concrete project evidence and constraints. Explain why it is
adopted, adapted or rejected where that affects the recommendation; popularity is
not evidence of fit. Keep product-specific rules in their owning repository.
If no established practice materially informs the choice, say so briefly rather
than inventing one.

Use specialist skills only when their work is needed: browser interaction probes
belong to [frontend behavior investigation](../gewuyou-frontend-behavior-investigation/SKILL.md),
HTTP compatibility to [contract review](../gewuyou-openapi-contract-review/SKILL.md),
and shared capability candidates to [asset reuse](../gewuyou-shared-asset-reuse/SKILL.md).
Do not load these workflows merely because the task mentions their subject.

## Make the decision observable

Report the supported judgment and recommendation, connecting the key principles,
project evidence and material tradeoffs to the chosen solution. Include affected
scope, evidence that would establish success and material unknowns. Provide a
concise decision rationale, not a full reasoning transcript. Match detail to the
task; no fixed report headings or exhaustive alternatives are required.

A plan-only request ends with a plan. An implementation request continues within
the existing authorization without adding an approval checkpoint. Preserve explicit
read-only, preparation and publication limits. Follow the repository's iteration
and commit-preparation rules for test timing; this skill introduces no extra gate.

## Design references

These explain the skill's design; reading them is not a prerequisite for each task.

Pinned external influences, adapted principles and retained licenses are recorded
in [metadata](metadata.json) and the [source manifest](../../../skill-sources.json).
Local task scope, specialist ownership and validation timing govern their use.

- [Harness Engineering](https://openai.com/index/harness-engineering/): concise entrypoints, inspectable knowledge and feedback around invariants.
- [Build skills](https://learn.chatgpt.com/docs/build-skills): reusable workflows loaded on demand.
- [Evaluate skills](https://developers.openai.com/blog/eval-skills): judge captured behavior and outcomes, including efficiency, rather than preferred wording.
