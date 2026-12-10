# Example workspace adapter

This directory is a schema example for adapter authors. It deliberately contains
no product rules, project names, framework assumptions, or source code. Copy the
two files into the primary checkout's `.harness-adapter/<workspace>/` and replace
the workspace id, member names and roles with the actual system topology. Choose
a private collection repository, independent adapter repository or local directory
using the harness's `docs/maintainers/adapters.md` storage and maintenance guide.

The adapter describes what repositories make up one workspace and how the
harness should address them. Each member repository remains the authority for
its own `AGENTS.md`, source, tests, contracts, and release rules. The adapter
does not contain an `AGENTS.md` or a skill catalog.
