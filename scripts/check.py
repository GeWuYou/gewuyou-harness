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
for pattern in ['test_platform_support.py', 'test_agent_adapters.py', 'test_board.py', 'test_validate_skills.py', 'test_loop_controller_contract.py', 'test_workspace.py', 'test_adapter_runtime.py',
                'test_diagnostics.py', 'test_hosting.py', 'test_pipeline_diagnosis.py', 'test_publication.py', 'test_evaluate_workflows.py', 'test_merge_pr.py', 'test_task_state.py', 'test_delivery_queue.py']:
    run('-m', 'unittest', 'discover', '-s', 'scripts', '-p', pattern)
for skill in ['gewuyou-worktree-manager', 'gewuyou-pr-create']:
    run('-m', 'unittest', 'discover', '-s', f'.agents/skills/{skill}/scripts')
run('scripts/validate_loop_controller_contract.py')
