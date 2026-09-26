# Gewuyou harness maintenance

This repository owns personal agent workflows, not application contracts. Skills currently target Aruhaia; always read the target project's AGENTS.md and applicable docs before acting there.

Keep skills under skills/gewuyou-*, project-specific defaults under profiles/aruhaia, and machine state under ignored .local. Helpers must resolve the target checkout from an explicit project parameter or working directory, never from their installation path. Keep legacy worktree lease/lock and PR marker protocols compatible.

Validate with `.venv/bin/python scripts/check.py` after preparing requirements.txt. Add `--project <checkout>` only for optional environment probes. Exercise destructive/publication behaviors in disposable fixtures; never use live resources for tests. Preserve original sources, licenses, user edits and action-specific authorization.

After changing skills, run the guarded installer to update user copies. Do not overwrite a locally edited installation or publish machine configuration, credentials or runtime state. Application gates remain in the application repository.
