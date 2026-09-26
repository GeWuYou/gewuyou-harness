# Gewuyou harness maintenance

This repository owns personal agent workflows, not application contracts. Skills currently target Aruhaia; always read the target project's AGENTS.md and applicable docs before acting there.

Keep skills under .agents/skills/gewuyou-*, project-specific defaults under profiles/aruhaia, and machine state under ignored .local. Helpers must resolve the target checkout from an explicit project parameter or working directory, never from their installation path. Keep legacy worktree lease/lock and PR marker protocols compatible.

Validate with `.venv/bin/python scripts/check.py` after preparing requirements.txt. Add `--project <checkout>` only for optional environment probes. Exercise destructive/publication behaviors in disposable fixtures; never use live resources for tests. Preserve original sources, licenses, user edits and action-specific authorization.

Skills are harness-scoped; never install them globally or into target checkouts. Select a target explicitly through scripts/project.py --project <checkout> -- <command>; read its rules before acting. Do not publish machine configuration, credentials or runtime state. Application gates remain in the application repository.
