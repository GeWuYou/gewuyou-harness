#!/usr/bin/env python3
"""Compatibility entrypoint; the shared pipeline skill owns diagnosis."""
from pathlib import Path
import runpy
if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).resolve().parents[2] / 'gewuyou-pipeline-diagnosis/scripts/diagnose_pipeline.py'), run_name='__main__')
