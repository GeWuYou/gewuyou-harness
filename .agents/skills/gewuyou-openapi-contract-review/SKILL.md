---
name: gewuyou-openapi-contract-review
description: Review Aruhaia HTTP contract changes, requested API audits, or concrete consumer/contract mismatches for compatibility and generated-client alignment.
---

# Aruhaia OpenAPI Contract Review

`openapi/openapi.yaml` is the canonical HTTP wire contract. Generated Go or TypeScript files and frontend client types are derived artifacts: update the specification first, regenerate them, and never repair drift by hand-editing generated output.

Scope the review to affected operations and consumers. Ordinary consumer refactoring with unchanged wire semantics does not require a full API audit. A review-only request returns findings; generation and repairs apply when implementation is authorized.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Review workflow

1. Identify the operation, canonical schema, backend handler, generated artifacts, and frontend consumers in scope.
2. Classify the change as additive, corrective, behavioral, deprecated, or breaking.
3. Check names, operation IDs, methods, status codes, content types, required versus optional properties, nullability, formats, bounds, examples, error shapes, and authentication semantics.
4. Trace the contract through runtime validation and consumer behavior. Reject duplicate handwritten DTOs, database details in wire schemas, and UI assumptions not expressed by the contract.
5. For generated output, regenerate from the merged OpenAPI source rather than resolving generated conflicts by hand.

Treat removed or renamed operations and properties, stricter validation, new required inputs, narrowed enums, changed nullability, and changed response meaning as potentially breaking. Additions are safe only when existing consumers can ignore or tolerate them.

For authorized contract changes, use `just generate-api` and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project); the direct generation commands are `(cd backend && make generate)` and `(cd frontend && bun run generate:api)`. Use `just check-api-breaking <base>` (or `(cd backend && make check-breaking BASE=<base>)`) against the relevant agreed baseline when compatibility is at issue. YAML parsing alone is not semantic validation.

Report concrete findings and affected consumers, validation evidence, and unresolved compatibility decisions.
