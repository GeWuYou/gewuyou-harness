#!/usr/bin/env python3
"""Offline SPDX canonical license integrity and manifest consistency checker."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import difflib
import gzip
import json
from pathlib import Path
import re
import sys

from platform_support import utf8_entry

ROOT = Path(__file__).resolve().parents[1]

# Canonical SPDX texts fetched verbatim from GitHub /licenses/{key} API (gzip+base64).
CANONICAL_GZIP_B64: dict[str, str] = {
    'Apache-2.0': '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',
    'MIT': 'H4sIAAAAAAACA11SS2/bMAy+61cQObWA0d13U2ylEeYXZKVdUPTg2HKswbECS16Qfz/SSdd1QABDJL8XmUxqSG1jRm8Yi935OtljH+CheYS3q6mnd3jr5mEY65N5Z6w008l6b90I1kNvJnO4wnGqx2DaCLrJGHAdNH09HU0EwUE9XuFsJo8Adwi1He14hBoaFGI4GXqk8a4Ll3oyONxC7b1rbI180LpmPpkx1IH0OjsYDw+hN7Cq7ojV4yLSmnpgdgTqfbTgYkPv5gCT8WGyDXFEYMdmmFvy8NEe7MneFQi+pPcMSWePCchnBCfX2o6+Zol1ng+D9X0ErSXqwxyw6Km4rDGiHN/cBN4MA0MGi76XrJ/ulhmyfqaFhvuKPFUuvTt9TWI96+ZpREmzYFqHK1sUf5kmUIXGOzcM7kLRGje2lhL574xpbNUH99ssWW7HHV1AqzcLdIDz51XvLd/XwwAHc18Y6uJ663/iTCTvAx7e1gOc3bTo/R/zCfW3Aqpio1+5EiArKFXxIhORwIpX+F5F8Cr1tthpwAnFc72HYgM838MPmScRiJ+lElUFhWIyK1MpsCbzON0lMn+GNeLyAv/BMpMaSXUBJHinkqIiskyoeItPvpap1PuIbaTOiXNTKOBQcqVlvEu5gnKnyqISKJ8gbS7zjUIVkYlcP6Eq1kC84AOqLU9TkmJ8h+4V+YO4KPdKPm81bIs0EVhcC3TG16m4SWGoOOUyiyDhGX8WC6pAFsVo7OYOXreCSqTH8RdrWeQUIy5yrfAZYUql/0JfZSUi4EpWtJCNKrKI0ToRUSwkiMvFjYVWDV8ugiP03lXiLyEkgqfIVRGYIn4MP7E/q3awbC0EAAA=',
    'AGPL-3.0-only': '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',
}

SKIP_DIR_NAMES = {
    '.git',
    '.hg',
    '.svn',
    '.venv',
    '.worktrees',
    'node_modules',
    'dist',
    'build',
    'storybook-static',
    'target',
    'bin',
    'obj',
    'fixtures',
    'third-party-licenses',
    'licenses',
}

FORBIDDEN_COPYRIGHT_MARKERS = (
    '[year]',
    '[yyyy]',
    '[fullname]',
    '[name of copyright owner]',
    'agent foundry',
    '<year>',
    '<copyright holders>',
)

NOTICE_PLACEHOLDER_MARKERS = (
    '[yyyy]',
    '[year]',
    '[name of copyright owner]',
    '[fullname]',
)

APACHE_END_MARKER = 'END OF TERMS AND CONDITIONS'
MIT_COPYRIGHT_RE = re.compile(r'^Copyright\s+(?:\(c\)\s*)?\d{4}(?:\s*[-–]\s*\d{4})?\s+\S.*$')
PYPROJECT_LICENSE_STR_RE = re.compile(r'^\s*license\s*=\s*["\']([^"\']+)["\']\s*$', re.MULTILINE)
PYPROJECT_LICENSE_TBL_RE = re.compile(
    r'^\s*license\s*=\s*\{[^}]*text\s*=\s*["\']([^"\']+)["\'][^}]*\}\s*$',
    re.MULTILINE,
)


def load_canonical(spdx_id: str) -> str:
    if spdx_id not in CANONICAL_GZIP_B64:
        raise ValueError(f'Unsupported canonical license: {spdx_id}')
    raw = gzip.decompress(base64.b64decode(CANONICAL_GZIP_B64[spdx_id]))
    return raw.decode('utf-8')


def normalize_newlines(text: str) -> str:
    return text.replace('\r\n', '\n').replace('\r', '\n')


def strip_apache_appendix(text: str) -> str:
    idx = text.find(APACHE_END_MARKER)
    if idx != -1:
        return text[: idx + len(APACHE_END_MARKER)].strip()
    return text.strip()


def _words(text: str) -> list[str]:
    cleaned = re.sub(r'copyright\s+(?:\(c\)\s*)?[\d,\-\[\]a-zA-Z\s]+', '', text.lower(), count=1)
    return re.findall(r'[a-z0-9]+', cleaned)


def dice_similarity(text_a: str, text_b: str) -> float:
    words_a = _words(text_a)
    words_b = _words(text_b)
    if not words_a and not words_b:
        return 1.0
    if not words_a or not words_b:
        return 0.0
    overlap = sum((Counter(words_a) & Counter(words_b)).values())
    return (2.0 * overlap) / (len(words_a) + len(words_b))


def detect_best_spdx(text: str) -> tuple[str, float]:
    norm = normalize_newlines(text)
    best_id = 'Apache-2.0'
    best_score = -1.0
    for spdx_id in CANONICAL_GZIP_B64:
        canon = load_canonical(spdx_id)
        if spdx_id == 'Apache-2.0':
            score = dice_similarity(strip_apache_appendix(norm), strip_apache_appendix(canon))
        else:
            score = dice_similarity(norm, canon)
        if score > best_score:
            best_score = score
            best_id = spdx_id
    return best_id, best_score


def verify_license_text(
    text: str,
    *,
    expected: str | None = None,
    allow_custom_appendix: bool = False,
    label: str = 'LICENSE',
) -> dict[str, object]:
    norm = normalize_newlines(text)
    detected, score = detect_best_spdx(norm)
    target = expected or detected
    canon = load_canonical(target)
    errors: list[str] = []
    diff_excerpt: list[str] = []

    if target == 'Apache-2.0':
        dice = dice_similarity(strip_apache_appendix(norm), strip_apache_appendix(canon))
        canon_body = [line.rstrip() for line in strip_apache_appendix(canon).splitlines()]
        actual_body = [line.rstrip() for line in strip_apache_appendix(norm).splitlines()]
        if actual_body != canon_body:
            errors.append(
                f'{label}: Apache-2.0 terms body deviates from canonical SPDX text (dice={dice:.5f})'
            )
            diff_excerpt = list(
                difflib.unified_diff(
                    canon_body,
                    actual_body,
                    fromfile='canonical/Apache-2.0',
                    tofile=label,
                    lineterm='',
                    n=1,
                )
            )[:40]
        elif not allow_custom_appendix:
            canon_lines = [line.rstrip() for line in canon.splitlines()]
            actual_lines = [line.rstrip() for line in norm.splitlines()]
            if actual_lines != canon_lines:
                errors.append(
                    f'{label}: Apache-2.0 file differs from unmodified ASF LICENSE-2.0.txt '
                    '(keep LICENSE verbatim and put copyright/attribution in NOTICE)'
                )
                diff_excerpt = list(
                    difflib.unified_diff(
                        canon_lines,
                        actual_lines,
                        fromfile='canonical/Apache-2.0',
                        tofile=label,
                        lineterm='',
                        n=1,
                    )
                )[:40]
    elif target == 'MIT':
        dice = dice_similarity(norm, canon)
        canon_lines = [line.rstrip() for line in canon.splitlines()]
        actual_lines = [line.rstrip() for line in norm.splitlines()]
        copyright_lines = [line for line in actual_lines if line.startswith('Copyright')]
        if not copyright_lines:
            errors.append(f'{label}: MIT license is missing a Copyright line')
        else:
            cp = copyright_lines[0]
            cp_lower = cp.lower()
            for marker in FORBIDDEN_COPYRIGHT_MARKERS:
                if marker in cp_lower:
                    errors.append(f'{label}: forbidden placeholder/stale copyright holder ({marker!r}) in {cp!r}')
            if not MIT_COPYRIGHT_RE.match(cp):
                errors.append(f'{label}: malformed MIT Copyright line: {cp!r}')
        canon_non_cp = [line for line in canon_lines if not line.startswith('Copyright')]
        actual_non_cp = [line for line in actual_lines if not line.startswith('Copyright')]
        if actual_non_cp != canon_non_cp:
            errors.append(
                f'{label}: MIT body deviates from canonical SPDX text (dice={dice:.5f})'
            )
            diff_excerpt = list(
                difflib.unified_diff(
                    canon_lines,
                    actual_lines,
                    fromfile='canonical/MIT',
                    tofile=label,
                    lineterm='',
                    n=1,
                )
            )[:40]
    elif target == 'AGPL-3.0-only':
        dice = dice_similarity(norm, canon)
        canon_lines = [line.rstrip() for line in canon.splitlines()]
        actual_lines = [line.rstrip() for line in norm.splitlines()]
        if actual_lines != canon_lines:
            errors.append(
                f'{label}: AGPL-3.0-only file deviates from canonical FSF text (dice={dice:.5f})'
            )
            diff_excerpt = list(
                difflib.unified_diff(
                    canon_lines,
                    actual_lines,
                    fromfile='canonical/AGPL-3.0-only',
                    tofile=label,
                    lineterm='',
                    n=1,
                )
            )[:40]
    else:
        raise ValueError(f'Unsupported license target: {target}')

    return {
        'label': label,
        'expected': target,
        'detected': detected,
        'dice': round(dice, 5),
        'bytes': len(text.encode('utf-8')),
        'ok': not errors,
        'errors': errors,
        'diff': diff_excerpt,
    }


def _spdx_compatible(declared: str, expected: str) -> bool:
    norm_d = declared.strip()
    norm_e = expected.strip()
    if norm_d == norm_e:
        return True
    if norm_e == 'AGPL-3.0-only' and norm_d in {'AGPL-3.0', 'AGPL-3.0-only'}:
        return True
    return False


def verify_notice(repo: Path, *, require_notice: bool) -> list[str]:
    notice = repo / 'NOTICE'
    if not notice.is_file():
        return ['NOTICE: missing required root NOTICE file'] if require_notice else []
    text = normalize_newlines(notice.read_text(encoding='utf-8')).strip()
    errors: list[str] = []
    if not text:
        errors.append('NOTICE: file is empty')
        return errors
    if 'copyright' not in text.lower():
        errors.append('NOTICE: missing Copyright statement')
    lower = text.lower()
    for marker in NOTICE_PLACEHOLDER_MARKERS:
        if marker in lower:
            errors.append(f'NOTICE: contains unfilled placeholder {marker!r}')
    return errors


def _should_skip(rel_parts: tuple[str, ...]) -> bool:
    return any(part in SKIP_DIR_NAMES for part in rel_parts)


def verify_manifests(
    repo: Path,
    *,
    expected_spdx: str,
    require_manifest_license: bool = False,
) -> list[str]:
    errors: list[str] = []
    for path in sorted(repo.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(repo)
        if _should_skip(rel.parts[:-1]):
            continue
        if path.name == 'package.json':
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f'{rel.as_posix()}: failed to parse JSON ({exc})')
                continue
            declared = data.get('license')
            if declared is None:
                if require_manifest_license:
                    errors.append(f'{rel.as_posix()}: missing "license" field (expected {expected_spdx!r})')
            elif not isinstance(declared, str) or not _spdx_compatible(declared, expected_spdx):
                errors.append(
                    f'{rel.as_posix()}: license {declared!r} does not match expected {expected_spdx!r}'
                )
        elif path.name == 'pyproject.toml':
            text = path.read_text(encoding='utf-8')
            match = PYPROJECT_LICENSE_STR_RE.search(text) or PYPROJECT_LICENSE_TBL_RE.search(text)
            if match:
                declared = match.group(1)
                if not _spdx_compatible(declared, expected_spdx):
                    errors.append(
                        f'{rel.as_posix()}: license {declared!r} does not match expected {expected_spdx!r}'
                    )
    return errors


def check_repo(
    repo: Path,
    *,
    expected: str | None = None,
    require_notice: bool = False,
    allow_custom_appendix: bool = False,
    require_manifest_license: bool = False,
    extra_licenses: list[tuple[str, str]] | None = None,
) -> dict[str, object]:
    repo = repo.resolve()
    errors: list[str] = []
    license_path = repo / 'LICENSE'
    if not license_path.is_file():
        return {
            'repo': str(repo),
            'ok': False,
            'errors': ['LICENSE: missing root LICENSE file'],
            'checks': [],
        }

    root_result = verify_license_text(
        license_path.read_text(encoding='utf-8'),
        expected=expected,
        allow_custom_appendix=allow_custom_appendix,
        label='LICENSE',
    )
    checks = [root_result]
    errors.extend(root_result['errors'])
    resolved_spdx = str(root_result['expected'])

    errors.extend(verify_notice(repo, require_notice=require_notice))
    errors.extend(
        verify_manifests(
            repo,
            expected_spdx=resolved_spdx,
            require_manifest_license=require_manifest_license,
        )
    )

    for rel_path, extra_expected in extra_licenses or []:
        target = repo / rel_path
        if not target.is_file():
            errors.append(f'{rel_path}: missing extra license file')
            continue
        res = verify_license_text(
            target.read_text(encoding='utf-8'),
            expected=extra_expected,
            allow_custom_appendix=allow_custom_appendix,
            label=rel_path,
        )
        checks.append(res)
        errors.extend(res['errors'])

    return {
        'repo': str(repo),
        'spdx': resolved_spdx,
        'ok': not errors,
        'errors': errors,
        'checks': checks,
    }


def parse_extra(value: str) -> tuple[str, str]:
    if ':' not in value:
        raise argparse.ArgumentTypeError('expected RELPATH:SPDX (e.g. template/LICENSE:MIT)')
    rel, spdx = value.rsplit(':', 1)
    if spdx not in CANONICAL_GZIP_B64:
        raise argparse.ArgumentTypeError(f'unsupported SPDX id: {spdx}')
    return rel, spdx


def main(argv: list[str] | None = None) -> int:
    utf8_entry()
    parser = argparse.ArgumentParser(description='Verify canonical SPDX LICENSE integrity and manifest parity.')
    parser.add_argument('--repo', type=Path, default=ROOT, help='Repository root to validate (default: harness root)')
    parser.add_argument(
        '--expected',
        choices=sorted(CANONICAL_GZIP_B64),
        help='Expected SPDX license identifier',
    )
    parser.add_argument('--require-notice', action='store_true', help='Require a valid root NOTICE file')
    parser.add_argument(
        '--allow-custom-appendix',
        action='store_true',
        help='Allow customized Apache-2.0 Appendix while still requiring exact Terms & Conditions 1-9',
    )
    parser.add_argument(
        '--require-manifest-license',
        action='store_true',
        help='Fail if any non-fixture package.json omits "license"',
    )
    parser.add_argument(
        '--extra-license',
        action='append',
        type=parse_extra,
        default=[],
        help='Additional repo-relative license check in RELPATH:SPDX form (repeatable)',
    )
    parser.add_argument('--json', action='store_true', dest='as_json', help='Emit JSON report')
    args = parser.parse_args(argv)

    result = check_repo(
        args.repo,
        expected=args.expected,
        require_notice=args.require_notice,
        allow_custom_appendix=args.allow_custom_appendix,
        require_manifest_license=args.require_manifest_license,
        extra_licenses=args.extra_license,
    )
    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif result['ok']:
        root = result['checks'][0]
        print(
            f"OK: {result['repo']} ({result['spdx']}, {root['bytes']} B, dice={root['dice']:.5f})"
        )
    else:
        for err in result['errors']:
            print(f'ERROR: {err}', file=sys.stderr)
        for chk in result['checks']:
            for line in chk.get('diff', []):
                print(f'  {line}', file=sys.stderr)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
