#!/usr/bin/env python3
"""Validate repository skill discovery, UI metadata and task-guide coverage."""
from pathlib import Path
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
AUTHORING = 'docs/skill-authoring.md'
EXPLICIT_PROTOCOLS = {f'gewuyou-multi-agent-{mode}' for mode in ('loop', 'task', 'batch')} | {'gewuyou-team-lead'}
INVOCATION = re.compile(r'\$(gewuyou-[a-z0-9-]+)')


def local_links(text):
    # Examples in fenced code are not navigation or catalog entries.
    text = re.sub(r'^```[^\n]*\n.*?^```[^\n]*$', '', text, flags=re.M | re.S)
    return [target.split('#')[0] for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text)
            if target.split('#')[0] and ':' not in target]


def validate(root=ROOT):
    root = Path(root).resolve()
    skills = root / '.agents/skills'
    findings = []

    def report(path, message):
        findings.append(f'{path.relative_to(root).as_posix()}: {message}; see {AUTHORING}')

    def read(path):
        try:
            return path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as error:
            report(path, f'cannot read required file ({type(error).__name__})')
            return None

    def mapping(path, text):
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError:
            report(path, 'invalid YAML')
            return {}
        if not isinstance(value, dict):
            report(path, 'expected a YAML mapping')
            return {}
        return value

    def links(path, text):
        targets = []
        for target in local_links(text):
            resolved = (path.parent / target).resolve()
            if not resolved.is_file():
                report(path, f'broken link {target}')
            targets.append(resolved)
        return targets

    if not skills.is_dir():
        report(skills, 'missing skill directory')
        return findings
    names = {p.name for p in skills.iterdir() if p.is_dir()}
    display_names = {}
    for name in sorted(names):
        package = skills / name
        entry = package / 'SKILL.md'
        text = read(entry)
        if text is not None:
            frontmatter = re.match(r'^---\n(.*?)\n---(?:\n|$)', text, re.S)
            metadata = mapping(entry, frontmatter[1]) if frontmatter else {}
            if (metadata.get('name') != name or not re.fullmatch(r'gewuyou-[a-z0-9]+(?:-[a-z0-9]+)*', name)
                    or len(name) > 64 or not isinstance(metadata.get('description'), str)
                    or not metadata['description'].strip()):
                report(entry, 'invalid name/description or missing frontmatter')

        ui = package / 'agents/openai.yaml'
        text = read(ui)
        data = mapping(ui, text) if text is not None else {}
        interface = data.get('interface')
        if text is not None and not isinstance(interface, dict):
            report(ui, 'interface must be a mapping')
        interface = interface if isinstance(interface, dict) else {}
        for field in ('display_name', 'short_description', 'default_prompt'):
            value = interface.get(field)
            if text is not None and (not isinstance(value, str) or not value.strip()):
                report(ui, f'interface.{field} must be a nonempty string')

        title = interface.get('display_name')
        if isinstance(title, str) and title.strip():
            if not title.startswith('Gewuyou · ') or not title[len('Gewuyou · '):].strip():
                report(ui, 'display_name must use Gewuyou · <purpose>')
            if title in display_names:
                report(ui, f'duplicate display_name also used by {display_names[title]}')
            display_names[title] = name
        short = interface.get('short_description')
        if isinstance(short, str) and not 25 <= len(short) <= 64:
            report(ui, 'short_description must contain 25–64 Unicode characters')
        prompt = interface.get('default_prompt')
        if isinstance(prompt, str):
            invocations = set(INVOCATION.findall(prompt))
            if name not in invocations or invocations - names:
                report(ui, 'default_prompt must mention the exact skill invocation; remove stale identifiers')
        policy = data.get('policy', {})
        if not isinstance(policy, dict):
            report(ui, 'policy must be a mapping')
            policy = {}
        if 'allow_implicit_invocation' in policy and type(policy['allow_implicit_invocation']) is not bool:
            report(ui, 'allow_implicit_invocation must be a boolean')
        if name in EXPLICIT_PROTOCOLS and policy.get('allow_implicit_invocation') is not False:
            report(ui, 'advanced protocol must disable implicit invocation')
        for source in sorted(package.rglob('*.md')):
            text = read(source)
            if text is not None:
                links(source, text)

    guide = root / 'docs/skills.md'
    text = read(guide)
    if text is not None:
        targets = set(links(guide, text))
        for name in sorted(names):
            if (skills / name / 'SKILL.md').resolve() not in targets:
                report(guide, f'missing skill entry linking to {name}/SKILL.md')
        for name in sorted(set(INVOCATION.findall(text)) - names):
            report(guide, f'unknown skill invocation ${name}; update removed or renamed entries')
    return findings

if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    findings = validate()
    if findings:
        raise SystemExit('\n'.join(findings))
    print('Personal skill metadata and reference validation passed.')
