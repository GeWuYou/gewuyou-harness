---
name: gewuyou-openapi-contract-review
description: Review selected workspace HTTP contract changes, requested API audits, or concrete consumer/contract mismatches for compatibility and generated-client alignment.
---

# OpenAPI Contract Review

The selected member repository's declared OpenAPI source is the canonical HTTP wire contract. Generated language files and client types are derived artifacts: update the source contract first, regenerate them, and never repair drift by hand-editing generated output.

Scope the review to affected operations and consumers. Ordinary consumer refactoring with unchanged wire semantics does not require a full API audit. A review-only request returns findings; generation and repairs apply when implementation is authorized.


This skill's analysis covers contract correctness and compatibility. Merge
approvals follow the [current review requirements](../../../docs/task-lifecycle.md#review-requirements).
Invoking a contract review adds no mandatory domain-owner sign-off.

## Review workflow

1. Identify the operation, canonical schema, handler, generated artifacts, and consumers in scope.
2. Classify the change as additive, corrective, behavioral, deprecated, or breaking.
3. Check names, operation IDs, methods, status codes, content types, required versus optional properties, nullability, formats, bounds, examples, error shapes, and authentication semantics.
4. Trace the contract through runtime validation and consumer behavior. Reject duplicate handwritten DTOs, database details in wire schemas, and UI assumptions not expressed by the contract.
5. For generated output, regenerate from the merged OpenAPI source rather than resolving generated conflicts by hand.

Treat removed or renamed operations and properties, stricter validation, new required inputs, narrowed enums, changed nullability, and changed response meaning as potentially breaking. Additions are safe only when existing consumers can ignore or tolerate them.

For authorized contract changes, use the selected member's adapter-declared generation entrypoint when needed for implementation. Routine compatibility and generated-freshness gates belong to commit preparation or explicit validation; a requested compatibility audit or concrete diagnosis may run focused checks immediately. Syntax parsing alone is not semantic validation.

Report concrete findings and affected consumers, validation evidence, and unresolved compatibility decisions.
