#!/usr/bin/env python3
"""Run an explicitly selected application's command from its Git checkout."""
import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def resolve_project(value):
    if not value:
        raise ValueError("--project is required; the harness is not an application checkout")
    path = Path(value).expanduser().resolve(strict=True)
    repo = Path(subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"], text=True
    ).strip()).resolve()
    if repo == ROOT or ROOT in repo.parents:
        raise ValueError("Target must be an application checkout outside the harness")
    if not (repo / "Justfile").is_file() or not (repo / "AGENTS.md").is_file():
        raise ValueError("Target is missing Aruhaia project entrypoints")
    return repo

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        repo = resolve_project(args.project)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command after -- is required")
    env = {**os.environ, "GEWUYOU_PROJECT_ROOT": str(repo)}
    return subprocess.run(command, cwd=repo, env=env).returncode

if __name__ == "__main__":
    raise SystemExit(main())
