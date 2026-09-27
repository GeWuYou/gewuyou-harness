# Example workspace adapter

This directory is a schema example for adapter authors. It deliberately contains
no product rules, project names, framework assumptions, or source code. Copy the
shape into an independent adapter repository and replace the member names and
roles with the actual system topology.

The adapter describes what repositories make up one workspace and how the
harness should address them. Each member repository remains the authority for
its own `AGENTS.md`, source, tests, contracts, and release rules. The adapter
does not contain an `AGENTS.md` or a skill catalog.
