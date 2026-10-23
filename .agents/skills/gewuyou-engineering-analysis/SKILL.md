---
name: gewuyou-engineering-analysis
description: Analyze recurring or unexplained failures, feature necessity and consequential design tradeoffs, including explicit first-principles requests. Keep routine edits direct.
---

# Engineering analysis

Turn the current goal or issue and available repository/runtime evidence into a
supported decision and proportionate solution. Use the owning repository's rules
and sources of truth. This skill supports engineering judgment; it does not own
specialist diagnosis, implementation or delivery procedures.

## Frame the decision

Establish who needs to accomplish what, the observable success condition and real
constraints. Separate the requested outcome from a proposed implementation.
For feature evaluation, consider simplification, reuse and not adding the feature;
do not manufacture a defect or implementation merely to produce work.

Read the relevant source, consumers and available observations before claiming a
cause. Distinguish established facts, causal hypotheses and missing evidence.
Ask only for consequential judgments or information that cannot be discovered.

## Explain the mechanism and choose a solution

For failures, connect the symptom and triggering conditions to the violated
invariant and its owning boundary. For recurrence, inspect relevant earlier fixes
and identify the condition they missed; visual similarity alone does not establish
the same cause. When evidence cannot distinguish plausible causes, propose or run
the smallest bounded diagnostic probe permitted by the request. Keep unknowns
explicit rather than guessing a root cause.

Compare viable alternatives only where the choice matters. Recommend the smallest
sufficient change that addresses the demonstrated mechanism or user need, taking
affected consumers, compatibility and lifecycle into account. A one-line correction
can be a root-cause fix; recurrence alone does not justify a rewrite, new abstraction
or unrelated cleanup. If immediate mitigation is requested, label its remaining
mechanism and follow-up rather than presenting mitigation as a permanent fix.

When best practices inform the decision, state the principle, its applicability
and relevant tradeoff. Consult authoritative sources when research is requested,
facts may have changed or material technical uncertainty remains. Repository
constraints determine how the guidance applies; popularity is not evidence of fit.

Use specialist skills only when their work is needed: browser interaction probes
belong to [frontend behavior investigation](../gewuyou-frontend-behavior-investigation/SKILL.md),
HTTP compatibility to [contract review](../gewuyou-openapi-contract-review/SKILL.md),
and shared capability candidates to [asset reuse](../gewuyou-shared-asset-reuse/SKILL.md).
Do not load these workflows merely because the task mentions their subject.

## Make the decision observable

Report the supported judgment, recommendation and reason, affected scope, evidence
that would establish success, and material unknowns. Match detail to the task;
no fixed report headings or exhaustive alternatives are required.

A plan-only request ends with a plan. An implementation request continues within
the existing authorization without adding an approval checkpoint. Preserve explicit
read-only, preparation and publication limits. Follow the repository's iteration
and commit-preparation rules for test timing; this skill introduces no extra gate.

## Design references

These explain the skill's design; reading them is not a prerequisite for each task.

- [Harness Engineering](https://openai.com/index/harness-engineering/): concise entrypoints, inspectable knowledge and feedback around invariants.
- [Build skills](https://learn.chatgpt.com/docs/build-skills): reusable workflows loaded on demand.
- [Evaluate skills](https://developers.openai.com/blog/eval-skills): judge captured behavior and outcomes, including efficiency, rather than preferred wording.
