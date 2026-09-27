# Gewuyou harness

Personal Aruhaia workflows in an independent repository. Requires Python 3.12+, Git and the target project's tools. Gitea helpers additionally require authenticated Tea. Credentials and local state are never tracked.

## Workspace and skill scope

Open `aruhaia.code-workspace` through VS Code Remote - WSL. It opens the sibling Aruhaia checkout first and this harness second. Edit, debug and run application tasks in Aruhaia; start personal AI sessions with this harness as their working directory. Multi-root folders do not automatically merge Codex skill catalogs. If the extension cannot choose the harness session directory, open the harness folder in a separate WSL window for AI work and keep the multi-root window for editing/debugging.

The 16 personal skills live in `.agents/skills` and require no installation. Ordinary Aruhaia sessions discover only its three shared skills. Do not install personal skills in user directories or link them into Aruhaia. After changing scope start a fresh session to verify discovery.

## Target selection

Run application commands through `python3 scripts/project.py --project ../Aruhaia -- just <recipe>`. It requires an explicit checkout, rejects this repository, runs in the selected checkout and exports `GEWUYOU_PROJECT_ROOT`. Pass a selected worktree path explicitly for isolated work. Any machine-specific workspace/path overrides belong in ignored `.local`, never in shared configuration.

Read the target checkout's AGENTS.md; let it route task-relevant shared guidance. Its CI, contracts, migrations and delivery rules remain authoritative. This harness does not grant publication, deployment or cleanup permission.

## Maintenance

Prepare `python3 -m venv .venv` and `.venv/bin/python -m pip install -r requirements.txt`; run `.venv/bin/python scripts/check.py`. Add `--project ../Aruhaia` for optional environment probes. Environment inventory belongs in ignored `.local`.

The one-time legacy cleanup command is `python3 scripts/uninstall_user_skills.py --target <old-user-skills-directory>` (dry run); add `--apply` after checking the list. It refuses unknown links or edited copies and leaves unrelated skills untouched.

Migrated from Aruhaia at the revision recorded in SOURCE.json. Original license and Graft attribution remain. Operational worktree lease/lock and PR marker identifiers are unchanged. See profiles/aruhaia/README.md for target-specific guidance.

## Scope migration verification

The installed VS Code extension's Codex app-server skill discovery returned 16 repo-scoped personal skills for this harness and none for the Aruhaia checkout after legacy user cleanup. Other user skills were left alone. Workspace task/debug paths were inspected; interactive VS Code folder selection still depends on the extension UI, so the separate harness-window fallback remains available. The global CLI on this workstation could not parse its custom model catalog; no user model configuration was changed.

Harness validation covers 19 controller, 3 workspace/cleanup, 28 worktree, 18 PR, and 11 optional environment tests. The project bridge requires explicit selection; workflow diagnosis uses the target project's `just check-ci-report` interface rather than importing private validator paths.

## Lightweight daily work

Shared project skills remain in Aruhaia and are routed by its AGENTS.md; personal skills do not depend on their names or locations. No harness test, environment inventory, worktree allocation or full audit is a prerequisite for application edits.

Ask for “frontend and backend in parallel” to use native subagents with separate context and disjoint ownership after agreeing on the interface. This does not load the advanced state machine. Explicitly select `gewuyou-multi-agent-loop`, `gewuyou-multi-agent-batch` or `gewuyou-multi-agent-task` for the retained advanced protocol. Their metadata disables implicit invocation; selecting a legacy workflow permits its internal protocol calls within the same scope.

These choices follow [OpenAI’s GPT-6 Astra guidance](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra) and [native subagent guidance](https://learn.chatgpt.com/docs/agent-configuration/subagents). They reduce prescribed process, not project acceptance standards. Performance improvement requires matched task/model measurements; fewer instructions alone do not prove faster or better results.
