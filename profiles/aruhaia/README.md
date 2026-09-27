# Aruhaia profile

These skills currently target Aruhaia. Read the target checkout's AGENTS.md and relevant docs before working.
Project commands, HTTP contracts and release policies belong to that checkout, not this harness.
Select the target explicitly with scripts/project.py --project <checkout> -- <command>; the worktree manager also accepts --repo-dir.
Environment collection and pipeline diagnosis accept GEWUYOU_PROJECT_ROOT when launched elsewhere; never infer Aruhaia from the harness current directory.
worktree-shared.json supplies optional links when no legacy project manifest exists.
Existing aruhaia-worktree-manager lease/lock filenames and aruhaia-pr-create managed markers are deliberately retained as a compatibility protocol.

Personal preferences: use the gewuyou commit/push/PR skills for explicitly authorized publication, and the worktree manager for numbered slots. Use native subagents for explicitly requested parallel work; load batch/loop/task protocols only when explicitly selected. Shared skill routing belongs solely to the project AGENTS.md. Do not start services or live migrations in numbered slots.
