---
name: gewuyou-typescript-dx-audit
description: Audit TypeScript inference, unsafe assertions or API boundaries when requested or when a concrete type failure needs investigation.
---

# TypeScript DX audit

Trace actual callers, the authoritative input shape and return types through the
affected boundary. Inspect the project's TypeScript version and generated versus
handwritten ownership before recommending changes.

- Check whether ordinary callers retain useful inference and receive an error at
  the invalid argument or missing case. Compare the public helper with a direct
  call to detect inference lost through generic wrappers. Require a concrete
  repeated caller need before introducing more type machinery.
- Preserve useful literals from canonical closed sets. Use `satisfies` where the
  project's compiler supports it and conformance should retain inferred types.
  Use `as const` where readonly literal inference fits the actual value's use.
  Check mutable state and framework inputs before narrowing them.
- Prefer inference and narrowing over duplicated generic parameters and unsupported
  assertions. Inspect whether an assertion bypasses an actual validation gap.
  Treat untrusted runtime payloads as `unknown` until validated, and keep generated
  types aligned through repository-owned generation and handwritten adapters.

Report caller evidence, the consequence and the smallest sufficient correction.
Review-only requests produce findings. Changes and focused regression checks follow
the repository's iteration and commit-preparation rules. A compile-time regression
case is useful when inference itself is a public contract and existing coverage
misses the failure. Reuse existing tooling and validate malformed runtime inputs
when the affected boundary accepts them.

Historical provenance and the unresolved original external source are recorded in
[metadata](metadata.json). Language references are the official
[TypeScript inference handbook](https://www.typescriptlang.org/docs/handbook/type-inference.html)
and [satisfies documentation](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-4-9.html).
Dependency additions and API redesign require the active task's scope.
