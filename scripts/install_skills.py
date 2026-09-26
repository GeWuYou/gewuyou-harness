#!/usr/bin/env python3
"""Install only this harness's skills without overwriting unowned user files."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]

def inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}

def install(target, copy=False):
    target = target.expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    manifest = target / '.gewuyou-harness-install.json'
    prior = json.loads(manifest.read_text()) if manifest.exists() else {}
    sources = sorted((ROOT / 'skills').glob('gewuyou-*'))
    # Preflight every destination before changing any skill.
    for source in sources:
        dest = target / source.name
        if dest.is_symlink():
            if dest.resolve() != source.resolve() or copy:
                raise ValueError(f'Conflicting skill link: {dest}')
        elif dest.exists():
            if not copy or source.name not in prior or inventory(dest) != prior[source.name]:
                raise ValueError(f'Unowned or locally edited skill: {dest}')
    installed = {}
    for source in sources:
        dest = target / source.name
        if copy:
            if dest.exists():
                assert dest.resolve().parent == target and not dest.is_symlink()
                shutil.rmtree(dest)
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            installed[source.name] = inventory(dest)
        elif not dest.is_symlink():
            dest.symlink_to(source, target_is_directory=True)
    if copy:
        manifest.write_text(json.dumps(installed, indent=2) + '\n')
    source = {'posix': str(ROOT)}
    if shutil.which('wslpath'):
        source['windows'] = subprocess.check_output(['wslpath', '-w', str(ROOT)], text=True).strip()
    (target / '.gewuyou-harness-source.json').write_text(json.dumps(source, indent=2) + '\n')
    print(f'Installed/verified {len(sources)} skills in {target}')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--copy', action='store_true')
    args = parser.parse_args()
    install(args.target, args.copy)
