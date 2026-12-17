#!/usr/bin/env python3
"""Validate the harness core independently of any product workspace."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from platform_support import PYTHON
def run(*command, cwd=ROOT):
    subprocess.run([*PYTHON, '-B', *command], cwd=cwd, check=True)
run('scripts/validate_skills.py')
run('scripts/validate_navigation.py')
run('scripts/agent_adapters.py', 'check')
run('scripts/check_skill_sources.py', '--offline')
ui_skill = '.agents/skills/gewuyou-ui-ux-pro-max/scripts'
run(f'{ui_skill}/validate_data.py')
run('-m', 'unittest', 'discover', '-s', f'{ui_skill}/tests')
run(f'{ui_skill}/evaluate-relevance.py')
run('-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_*.py')
for skill in ['gewuyou-worktree-manager', 'gewuyou-pr-create', 'gewuyou-audio-asset-pipeline', 'gewuyou-live2d-portrait', 'gewuyou-game-trailer-pipeline']:
    run('-m', 'unittest', 'discover', '-s', f'.agents/skills/{skill}/scripts')
