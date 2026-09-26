# Gewuyou harness

Personal Aruhaia workflow tools, maintained independently of the application. Requires Python 3.12+, Git and the task's project tools; Gitea helpers additionally require an authenticated Tea CLI. No credentials are stored here.

Install user skills with `python3 scripts/install_skills.py --target ~/.agents/skills` (symlinks), or add `--copy` for a Windows user directory reached from WSL. Installation refuses unrelated existing directories. Re-run to verify links or update an unchanged managed copy. Start a new agent session after installation.

From the Aruhaia checkout, run environment collection with `bash <harness>/scripts/collect-dev-environment.sh --write` then `python3 <harness>/scripts/generate-ai-environment.py`. Outputs stay in the ignored harness `.local` directory.

Prepare `python3 -m venv .venv` and `.venv/bin/python -m pip install -r requirements.txt`. Run `.venv/bin/python scripts/check.py --project /path/to/Aruhaia` to validate the harness. The project path is required for environment probes; harness-only tests require no application checkout.

The three shared project skills remain in Aruhaia. Project checks do not depend on this repository. See profiles/aruhaia/README.md for project-specific behavior.

Migrated from Aruhaia at the revision recorded in SOURCE.json. Original license and Graft attribution within the skills are retained. Skill names changed to gewuyou-*; persistent operational identifiers remain compatible.
