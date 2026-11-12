#!/usr/bin/env python3
"""Compatibility bridge for running a command in one explicit checkout."""
import argparse
import os
import subprocess

from workspace import resolve_project
from workspace import ROOT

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
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
