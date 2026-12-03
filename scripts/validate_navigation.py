"""Check maintained harness navigation without crawling member repositories."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# Fenced code blocks hold examples, not navigation.
FENCED = re.compile(r'^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[^\n]*$', re.MULTILINE | re.DOTALL)


def validate(root=ROOT):
    findings = []
    sources = [root / name for name in ('AGENTS.md', 'README.md', 'ARCHITECTURE.md', 'ADAPTERS.md')]
    sources += list((root / 'docs').rglob('*.md'))
    for source in sources:
        text = FENCED.sub('', source.read_text(encoding='utf-8'))
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text):
            target = target.split('#')[0]
            if target and ':' not in target and not (source.parent / target).is_file():
                findings.append(f'{source.relative_to(root).as_posix()}: broken link {target}; repair the link or restore its authority.')
    return findings


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    findings = validate()
    print('\n'.join(findings) if findings else 'Harness navigation links passed.')
    raise SystemExit(bool(findings))
