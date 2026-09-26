#!/usr/bin/env python3
"""Validate personal tools independently, optionally probing an Aruhaia checkout."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--project', type=Path)
args = parser.parse_args()
def run(*command, cwd=ROOT):
    subprocess.run(command, cwd=cwd, check=True)
run(sys.executable, '-B', 'scripts/validate_skills.py')
for pattern in ['test_loop_controller_contract.py', 'test_workspace.py']:
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'scripts', '-p', pattern)
for skill in ['gewuyou-worktree-manager', 'gewuyou-pr-create']:
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', f'.agents/skills/{skill}/scripts')
run(sys.executable, '-B', 'scripts/validate_loop_controller_contract.py')
if args.project:
    os.environ['GEWUYOU_PROJECT_ROOT'] = str(args.project.resolve())
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_collect_dev_environment.py', cwd=ROOT)
