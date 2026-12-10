# Testing standard

> Runtime testing standard — load when selecting test layers, handling failures or reporting delivery evidence.

Contributors and agents use the member repository's engineering rules, entrypoints,
fixtures and acceptance criteria. Each member's testing guide should identify the risk,
test location, narrowest command, prerequisites and observable pass condition. Follow
the [iteration and commit-preparation rules](../AGENTS.md#iteration-and-commit-preparation).
If a required rule cannot be followed, stop the affected work and explain the conflict.

## Choose the boundary

State the fault the check must detect. Choose the lowest layer that can reliably
produce and observe it. Cover a rule's meaningful combinations in one place. Add a
higher-level case only for a distinct risk introduced by connecting the parts.

| Risk | Check and essential dependency |
| --- | --- |
| Calculations, state transitions, parsing or retry policy | Unit test with controlled time, randomness and inputs. |
| A component presents the wrong error or a subsystem emits the wrong action | Component test with its renderer or minimal host. Exercise the component's public boundary. |
| Incorrect persistence, permissions, transaction isolation, message delivery or runtime wiring | Integration test with the real dependency responsible for the risk, such as a disposable database, queue, engine or HTTP stack. |
| Incompatible public API, wire data, generated output or saved format | Contract check against the published definition, supported fixture or consuming code. It can run at unit or integration level. Compile a minimal consumer when source compatibility is the claim. |
| A complete user or consumer journey breaks across working components | End-to-end (E2E) through the real system. Use a sandbox or stub only for an uncontrollable third party and identify it in the evidence. |
| Rendering, usability, performance or security properties | Use visual regression, human acceptance or a targeted check with the required device, workload or environment. |

Classify a smoke check by the boundaries and outcomes it actually exercises. A native
headless run can verify scene loading. Assessing overlap in a rendered UI requires
observing that UI at the affected size. Checking a shipped executable requires running
the relevant packaged artifact. For an unlisted risk, apply the same boundary rule and
ask the maintainer if the expected behavior or required acceptance is unresolved.

### E2E admission

New E2E coverage requires both a maintainer-approved core journey and a specific fault
lower layers cannot detect. Check the member's maintained list or documented decision
and cite it when proposing the case. Default to one success path per journey and add
only critical failure paths with distinct risks. An existing smoke suite documents
current coverage. Only a maintainer may approve adding a journey to the list. If
approval is missing, leave the candidate pending and ask before adding the E2E.

## Write independent checks

- Name the triggering condition and expected outcome. Derive expectations from the
  requirement, specification or supported contract. Never copy observed output as the
  expected result.
- Each test must run alone or in any order. Isolate mutable data, create and clean up
  task-owned state through fixtures, and use controlled clocks, seeds or external doubles
  where appropriate. Never mock the subject under test.
- Wait for an observable condition or signal with a bounded deadline. Never use fixed
  sleeps to guess readiness. Advance a simulated clock or an exact frame count when it
  is part of the behavior under test.
- In browser automation prefer roles, accessible names or stable test IDs. Never use
  styling classes or DOM ancestry as locators.
- Assert the observable result. Never bypass an assertion with a conditional or
  exception handler. A no-error check, a non-null value or a snapshot alone cannot
  establish a business rule. A reviewed snapshot can verify specified output shape.

## Changes and failures

During iteration a minimal reproduction may supply the initial evidence. At commit
preparation, run the same regression check against the affected baseline and the fix
for an automatically reproducible defect. Record the target failure on the baseline
and the expected behavior on the fixed revision. An unrelated setup or compilation
error cannot establish the regression. If the original device, environment or failure
cannot be reproduced, record the original observation, available evidence and remaining risk.

For new behavior, cover meaningful success, rejection and boundary cases. Reuse
existing coverage where sufficient. For refactors, preserve existing assertions and
run affected checks. Pure style or copy changes use visual or manual acceptance for
the affected presentation. Add logic tests when behavior changes.

Classify failures as product defects, incorrect tests, changed requirements or
environment failures. Record unresolved causes as unknown. Diagnose unstable tests
before changing them. Agents must obtain explicit human approval for the following actions.

- Deleting, skipping, focusing (`only`) or marking tests pending (`todo`).
- Changing assertions or expectations to obtain a pass, or refreshing snapshots or visual baselines.
- Increasing timeouts or retries to mask instability, or adding test-only branches in product code.
- Lowering coverage thresholds, changing CI or test configuration, or adding a testing framework or dependency.

For an approved requirement change, record each affected assertion, its old and new
expected values and the requirement supporting the change.

## Delivery evidence

Report added or changed tests with their layer and the fault that layer detects.
Record the commands actually run, results and runner-provided passed, failed and
skipped counts. For failures and skips, include the reason when known. Mark missing counts as “not provided”. Identify checks not run or
risks left uncovered and why. An empty selection, a preview and a successful build
must be identified as such. Claim a passing test only for an executed test with a
passing result.
