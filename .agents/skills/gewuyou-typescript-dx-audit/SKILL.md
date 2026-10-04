---
name: gewuyou-typescript-dx-audit
description: Audit TypeScript inference, unsafe assertions or API boundaries when requested or when a concrete type failure needs investigation.
---

# TypeScript DX audit

Trace the affected callers, input boundary and return types. Prefer inference and narrowing over duplicated generic parameters and unsupported assertions. Treat untrusted payloads as unknown until validated. Distinguish generated types from handwritten adapters using the repository's ownership rules. Verify changes with existing type checks and focused malformed-input tests. Review-only requests produce findings; this skill does not authorize dependency additions or API redesign.
