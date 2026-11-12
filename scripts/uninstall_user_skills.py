#!/usr/bin/env python3
"""Remove only unchanged copies or owned links from the legacy user installation."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]

def inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}

def uninstall(target, apply=False):
    target = target.expanduser().resolve(strict=True)
    metadata = target / '.gewuyou-harness-source.json'
    if not metadata.is_file():
        raise ValueError('Missing ownership metadata')
    source = json.loads(metadata.read_text())
    if Path(source.get('posix', '')).resolve() != ROOT:
        raise ValueError('Source metadata belongs to another harness')
    manifest = target / '.gewuyou-harness-install.json'
    prior = json.loads(manifest.read_text()) if manifest.exists() else {}
    owned = []
    for skill in sorted((ROOT / '.agents/skills').glob('gewuyou-*')):
        dest = target / skill.name
        if dest.is_symlink():
            if dest.resolve() not in {(ROOT / 'skills' / skill.name).resolve(), skill.resolve()}:
                raise ValueError(f'Unowned link: {dest}')
        elif dest.exists():
            if not dest.is_dir() or skill.name not in prior or inventory(dest) != prior[skill.name]:
                raise ValueError(f'Unowned or locally edited copy: {dest}')
        else:
            continue
        owned.append(dest)
    # All candidates pass before the first removal. Resolved directories must remain in target.
    for dest in owned:
        print(('Remove ' if apply else 'Would remove ') + str(dest))
        if apply:
            if dest.is_symlink():
                dest.unlink()
            else:
                if dest.resolve().parent != target:
                    raise ValueError(f'Unsafe directory: {dest}')
                shutil.rmtree(dest)
    if apply:
        manifest.unlink(missing_ok=True)
        metadata.unlink()
    return len(owned)

if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    uninstall(args.target, args.apply)
