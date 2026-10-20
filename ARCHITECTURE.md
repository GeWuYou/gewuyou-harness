# Harness architecture

The harness resolves identity and provides personal workflow tools. Adapters map
public member commands. Members own implementation, engineering rules, runtime
lifecycle and validation. Invocation flows from skill → harness bridge → member
entrypoint; members never call back into this harness.

| Boundary | Authority | Feedback |
| --- | --- | --- |
| Workspace identity and command routing | `scripts/workspace.py`, `scripts/harness.py` | context and read-only doctor |
| Personal workflow decisions | repo-scoped `.agents/skills` | observed actions and scoped helper results |
| Composition and operational mappings | independent adapter `workspace.toml` | manifest validation |
| Product behavior, preview and test selection | member repository | member-owned commands and CI |

Capability effects describe commands; they are not authorization or a sandbox.
Product variation is a generic parameter or a member responsibility. Runtime
state belongs in ignored local directories; credentials never enter reports.

## Maintenance map

- [Task lifecycle](docs/task-lifecycle.md): autonomous acceptance, delivery and resource release.

- [Adapter contract](ADAPTERS.md): binding and capability changes.
- [Workflow evaluation](docs/workflow-evaluation.md): representative cases,
  measurements and task handoff.
- [Contributor instructions](AGENTS.md): phase and publication boundaries.

Preserve schema 1, existing command defaults, marker namespaces and leases.
Prefer small independent changes over an orchestration framework. Add a rule
only for a demonstrated failure or explicit acceptance scenario.
