#!/usr/bin/env python3
"""Validate the harness core independently of any product workspace."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
def run(*command, cwd=ROOT):
    subprocess.run(command, cwd=cwd, check=True)
run(sys.executable, '-B', 'scripts/validate_skills.py')
run(sys.executable, '-B', 'scripts/validate_navigation.py')
for pattern in ['test_validate_skills.py', 'test_loop_controller_contract.py', 'test_workspace.py', 'test_adapter_runtime.py',
                'test_diagnostics.py', 'test_hosting.py', 'test_pipeline_diagnosis.py', 'test_publication.py', 'test_evaluate_workflows.py', 'test_merge_pr.py', 'test_task_state.py', 'test_delivery_queue.py']:
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'scripts', '-p', pattern)
for skill in ['gewuyou-worktree-manager', 'gewuyou-pr-create']:
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', f'.agents/skills/{skill}/scripts')
run(sys.executable, '-B', 'scripts/validate_loop_controller_contract.py')
