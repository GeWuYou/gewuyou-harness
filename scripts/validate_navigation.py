"""Check maintained harness navigation links and runtime/maintainer doc boundaries."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# Fenced code blocks hold examples, not navigation.
FENCED = re.compile(r'^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[^\n]*$', re.MULTILINE | re.DOTALL)
SELF_MAINTENANCE_HEADING = re.compile(r'^## Harness self-maintenance\b', re.MULTILINE)

MAINTAINER_ONLY_TARGETS = {
    'README.md',
    'SOURCE.json',
    'skill-sources.json',
    'docs/skills.md',
}
NON_NORMATIVE_TARGETS = {
    'docs/maintainers/roadmap.md',
}
MAINTENANCE_SKILLS = {'gewuyou-skill-intake'}


def _local_targets(text):
    return [
        target.split('#')[0]
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text)
        if target.split('#')[0] and ':' not in target
    ]


def _relative_target(root, source, target):
    resolved = (source.parent / target).resolve()
    if resolved.is_relative_to(root):
        return resolved, resolved.relative_to(root).as_posix()
    return resolved, None


def _is_maintainer_target(rel):
    return rel is not None and (rel in MAINTAINER_ONLY_TARGETS or rel.startswith('docs/maintainers/'))


def _has_scope_banner(text):
    non_empty = [line.strip() for line in text.splitlines() if line.strip()][:10]
    return any(line.startswith('>') for line in non_empty)


def validate(root=ROOT):
    root = Path(root).resolve()
    findings = []

    sources = [root / name for name in ('AGENTS.md', 'README.md') if (root / name).is_file()]
    claude = root / 'CLAUDE.md'
    if claude.is_file():
        sources.append(claude)
    docs_dir = root / 'docs'
    if docs_dir.is_dir():
        sources += sorted(docs_dir.rglob('*.md'))

    for source in sources:
        text = FENCED.sub('', source.read_text(encoding='utf-8'))
        source_rel = source.relative_to(root).as_posix()
        for target in _local_targets(text):
            resolved, _ = _relative_target(root, source, target)
            if not resolved.is_file():
                findings.append(
                    f'{source_rel}: broken link {target}; repair the link or restore its authority.'
                )

    agents = root / 'AGENTS.md'
    if agents.is_file():
        text = FENCED.sub('', agents.read_text(encoding='utf-8'))
        match = SELF_MAINTENANCE_HEADING.search(text)
        if not match:
            findings.append(
                "AGENTS.md: missing '## Harness self-maintenance' boundary section; "
                'isolate maintainer links and rules from runtime instructions.'
            )
        else:
            runtime_part = text[:match.start()]
            maint_part = text[match.start():]
            for target in _local_targets(runtime_part):
                _, rel = _relative_target(root, agents, target)
                if _is_maintainer_target(rel):
                    findings.append(
                        f'AGENTS.md (runtime section): forbidden link to maintainer/non-runtime target {rel}; '
                        "move maintainer links under '## Harness self-maintenance'."
                    )
            for target in _local_targets(maint_part):
                _, rel = _relative_target(root, agents, target)
                if rel in NON_NORMATIVE_TARGETS:
                    findings.append(
                        f'AGENTS.md (self-maintenance section): forbidden link to non-normative target {rel}; '
                        'keep roadmap references non-linked.'
                    )

    runtime_docs = []
    if claude.is_file():
        runtime_docs.append(claude)
    if docs_dir.is_dir():
        runtime_docs += sorted(p for p in docs_dir.glob('*.md') if p.name != 'skills.md')
    for source in runtime_docs:
        text = FENCED.sub('', source.read_text(encoding='utf-8'))
        source_rel = source.relative_to(root).as_posix()
        for target in _local_targets(text):
            _, rel = _relative_target(root, source, target)
            if _is_maintainer_target(rel):
                findings.append(
                    f'{source_rel}: runtime doc must not link to maintainer/non-runtime target {rel}.'
                )

    skills_dir = root / '.agents/skills'
    if skills_dir.is_dir():
        for package in sorted(p for p in skills_dir.iterdir() if p.is_dir()):
            is_maint_skill = package.name in MAINTENANCE_SKILLS
            for source in sorted(package.rglob('*.md')):
                text = FENCED.sub('', source.read_text(encoding='utf-8'))
                source_rel = source.relative_to(root).as_posix()
                for target in _local_targets(text):
                    resolved, rel = _relative_target(root, source, target)
                    if is_maint_skill:
                        if rel in NON_NORMATIVE_TARGETS:
                            findings.append(
                                f'{source_rel}: forbidden link to non-normative target {rel}.'
                            )
                    elif _is_maintainer_target(rel) or resolved.name == 'metadata.json':
                        findings.append(
                            f'{source_rel}: runtime skill must not link to maintainer/provenance target {rel or target}.'
                        )

    maintainers_dir = docs_dir / 'maintainers'
    if maintainers_dir.is_dir():
        for source in sorted(maintainers_dir.rglob('*.md')):
            source_rel = source.relative_to(root).as_posix()
            if not _has_scope_banner(source.read_text(encoding='utf-8')):
                findings.append(
                    f"{source_rel}: maintainer doc must include a '>' scope banner within its first 10 non-empty lines."
                )

    return findings


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    findings = validate()
    print('\n'.join(findings) if findings else 'Harness navigation links and boundaries passed.')
    raise SystemExit(bool(findings))
