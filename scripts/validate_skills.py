#!/usr/bin/env python3
"""Validate renamed skill metadata and local reference discovery."""
from pathlib import Path
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / '.agents/skills'

def validate():
    findings = []
    names = {p.name for p in SKILLS.iterdir() if p.is_dir()}
    for name in sorted(names):
        root = SKILLS / name
        entry = root / 'SKILL.md'
        text = entry.read_text()
        metadata = yaml.safe_load(text.split('---', 2)[1])
        if metadata.get('name') != name or not metadata.get('description'):
            findings.append(f'{name}: invalid name/description')
        interface = root / 'agents/openai.yaml'
        if interface.exists():
            data = yaml.safe_load(interface.read_text())
            prompt = data.get('interface', {}).get('default_prompt', '')
            if prompt and '$' + name not in prompt:
                findings.append(f'{name}: stale default prompt')
            if name in {'gewuyou-multi-agent-loop', 'gewuyou-multi-agent-task', 'gewuyou-multi-agent-batch'}:
                if data.get('policy', {}).get('allow_implicit_invocation') is not False:
                    findings.append(f'{name}: advanced protocol must disable implicit invocation')
        for source in root.rglob('*.md'):
            for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', source.read_text()):
                target = target.split('#')[0]
                if target and ':' not in target and not (source.parent / target).is_file():
                    findings.append(f'{source.relative_to(ROOT)}: broken link {target}')
    return findings

if __name__ == '__main__':
    findings = validate()
    if findings:
        raise SystemExit('\n'.join(findings))
    print('Personal skill metadata and reference validation passed.')
