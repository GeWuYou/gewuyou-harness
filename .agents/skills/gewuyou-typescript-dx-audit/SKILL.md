---
name: gewuyou-typescript-dx-audit
description: Review Aruhaia TypeScript module and API boundaries for requested audits or concrete inference, unsafe-cast, and adapter-validation problems.
---

# Aruhaia TypeScript DX Audit

Adapted from `../Graft/.agents/skills/graft-typescript-dx-audit` for Aruhaia's Vue/Naive UI and OpenAPI boundaries; the upstream skill is not an authority for this repository.

Use this skill for focused TypeScript audits and evidenced boundary problems in Aruhaia's Vue frontend, not as a full audit prerequisite for ordinary development. Read the owning engineering or contract guidance; non-visual type work does not require UI skills. Review-only requests produce findings without editing or executing the implementation workflow.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Audit rules

- Prefer caller-first APIs and inference. Return named refs or values that callers can use directly; avoid wrappers that force `value.value` or duplicate generic parameters.
- Use `satisfies` for route/config literals and `as const` for finite UI mappings so literal unions remain available to Vue and TypeScript.
- Treat network and storage data as `unknown`. Narrow it in handwritten adapters before mapping to feature models or generated OpenAPI types.
- `openapi/openapi.yaml` is the sole HTTP contract authority. Files under `frontend/src/api/generated` are derived consumers used for comparison; resolve drift against that specification and regenerate stale output. Edit the specification first only for an intended wire-contract change; never hand-edit generated output or create a competing contract.
- Keep Naive UI imports on demand and respect the existing module boundaries. TanStack Vue Query is the server-state baseline: keep query keys and functions feature-owned, reuse the platform QueryClient, and do not add a competing request cache. Do not introduce React, TDesign, new type-test frameworks, brands, or assertion-heavy façade types.
- Remove a type assertion only when the compiler can prove the same fact; retain assertions at unavoidable platform boundaries and explain why.

## Workflow

1. Bound the affected callers and inspect their owning docs; inspect OpenAPI and its generated consumers when the HTTP boundary is involved.
2. Identify inference loss, unsafe casts, duplicated models, and boundary validation gaps.
3. Make the smallest caller-facing improvement, keeping feature-private mapping near the request adapter.
4. Add or update focused tests for malformed input and public composable behavior.
5. Run focused checks while fixing the issue and the applicable gates in agent validation (`docs/development/agent-validation.md` in the target project), reusing valid results instead of repeating tests/type checks already included in the gate.

## Exclusions

This skill does not authorize API redesign, generated-file edits, dependency additions, or mechanical SFC decomposition.
