# Vue probe selection

- Router lifecycle: inspect `beforeEach`, `afterEach`, and `onError` ordering.
- Component lifecycle: use a focused mount or a temporary `onMounted`/`onBeforeUnmount` callback.
- Naive UI provider behavior: inspect the provider subtree and teleported DOM.
- Async route behavior: delay only the named dynamic import in a Chromium test.

Prefer a deterministic fake or focused test over browser instrumentation.
