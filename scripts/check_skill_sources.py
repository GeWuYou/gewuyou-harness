#!/usr/bin/env python3
"""Validate adopted skill sources offline and report public GitHub drift."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import fnmatch
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from platform_support import utf8_entry

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'skill-sources.json'
SHA = re.compile(r'[0-9a-f]{40}\Z')
REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z')


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def relative(value):
    require(isinstance(value, str) and value and '\\' not in value,
            'invalid relative source path')
    path = PurePosixPath(value)
    require(not path.is_absolute() and ':' not in value
            and all(part not in {'.', '..', ''} for part in value.split('/')),
            f'unsafe relative path: {value}')
    return value


def local_file(root, value):
    path = (root / relative(value)).resolve()
    require(path.is_relative_to(root.resolve()) and path.is_file(),
            f'missing or escaped local file: {value}')
    return path


def dated(value, label):
    require(isinstance(value, str), f'{label}: missing date')
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise Invalid(f'{label}: invalid date') from error
    latest = (datetime.now(timezone.utc) + timedelta(hours=14)).date()
    require(parsed <= latest, f'{label}: future date')


def covered(path, upstream):
    for pattern in upstream['tracked_patterns']:
        if pattern.endswith('/**'):
            if path.startswith(pattern[:-2]):
                return True
        else:
            actual, expected = path.split('/'), pattern.split('/')
            if len(actual) == len(expected) and all(
                    fnmatch.fnmatchcase(part, rule)
                    for part, rule in zip(actual, expected)):
                return True
    return False


def validate(root, manifest):
    require(isinstance(manifest, dict) and manifest.get('schema_version') == 1,
            'unsupported source schema')
    require(manifest.get('hash_algorithm') == 'git-blob-sha1',
            'hash algorithm must be git-blob-sha1')
    upstreams = manifest.get('upstreams')
    require(isinstance(upstreams, list) and upstreams, 'missing adopted sources')
    seen = set()
    for upstream in upstreams:
        require(isinstance(upstream, dict), 'source must be an object')
        name = upstream.get('id')
        require(isinstance(name, str) and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name)
                and name not in seen, 'invalid or duplicate source id')
        seen.add(name)
        require(isinstance(upstream.get('repository'), str)
                and REPOSITORY.fullmatch(upstream['repository']),
                f'{name}: invalid public GitHub repository')
        require(isinstance(upstream.get('revision'), str)
                and SHA.fullmatch(upstream['revision']), f'{name}: invalid revision')
        ref = upstream.get('candidate_ref')
        require(isinstance(ref, str) and ref and all(
            re.fullmatch(r'[A-Za-z0-9_.-]+', part) and part not in {'.', '..'}
            for part in ref.split('/')), f'{name}: invalid candidate ref')
        require(upstream.get('relationship') in {'direct-derivation', 'conceptual-reference'},
                f'{name}: invalid source relationship')
        require(isinstance(upstream.get('license'), str) and upstream['license'].strip(),
                f'{name}: missing license')
        for field in ('fetched_at', 'reviewed_at'):
            dated(upstream.get(field), f'{name}.{field}')
        licenses = upstream.get('license_files')
        require(isinstance(licenses, list) and licenses, f'{name}: missing retained license')
        for path in licenses:
            local_file(root, path)
        patterns = upstream.get('tracked_patterns')
        require(isinstance(patterns, list) and patterns
                and all(isinstance(pattern, str) for pattern in patterns)
                and len(set(patterns)) == len(patterns), f'{name}: invalid patterns')
        for pattern in patterns:
            relative(pattern)
        inventory = upstream.get('baseline_blobs')
        require(isinstance(inventory, dict) and inventory, f'{name}: missing baseline blobs')
        for source, blob in inventory.items():
            relative(source)
            require(covered(source, upstream) and isinstance(blob, str) and SHA.fullmatch(blob),
                    f'{name}: invalid baseline blob: {source}')
        mappings = upstream.get('mappings')
        require(isinstance(mappings, list) and mappings, f'{name}: missing local mappings')
        mapped = set()
        for mapping in mappings:
            require(isinstance(mapping, dict), f'{name}: invalid mapping')
            path = mapping.get('local')
            local_file(root, path)
            require(path not in mapped, f'{name}: duplicate local mapping: {path}')
            mapped.add(path)
            sources = mapping.get('sources')
            require(isinstance(sources, list) and sources
                    and all(isinstance(source, str) for source in sources)
                    and len(set(sources)) == len(sources)
                    and all(source in inventory for source in sources),
                    f'{path}: mapped source absent from baseline')
            companions = mapping.get('companion_sources', [])
            require(isinstance(companions, list) and all(
                isinstance(source, str) and source in inventory for source in companions),
                f'{path}: companion source absent from baseline')
        for path in licenses:
            require(path in mapped, f'{name}: retained license missing source mapping: {path}')
            data = local_file(root, path).read_bytes()
            blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
            mapping = next(item for item in mappings if item['local'] == path)
            require(blob in {inventory[source] for source in mapping['sources']},
                    f'{name}: retained license differs from fixed source: {path}')
        if upstream['relationship'] == 'direct-derivation':
            metadata_path = local_file(root, upstream.get('metadata'))
            metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
            require(isinstance(metadata, dict), f'{name}: invalid adaptation metadata')
            selected = metadata.get('selected_upstream')
            require(isinstance(selected, dict), f'{name}: missing selected upstream record')
            require(selected.get('revision') == upstream['revision'],
                    f'{name}: selected upstream revision differs from source baseline')
            comparison_base = selected.get('comparison_base')
            require(isinstance(comparison_base, str) and SHA.fullmatch(comparison_base),
                    f'{name}: missing comparison base')
            dated(selected.get('reviewed_at'), f'{name}.selected_upstream.reviewed_at')
            included = selected.get('included')
            require(isinstance(included, list), f'{name}: invalid selected changes')
            by_local = {mapping['local']: mapping['sources'] for mapping in mappings}
            for entry in included:
                require(isinstance(entry, dict), f'{name}: invalid selected change')
                path = metadata_path.parent / relative(entry.get('local'))
                local = path.relative_to(root.resolve()).as_posix()
                require(entry.get('upstream') in by_local.get(local, []),
                        f'{name}: selected upstream change is unmapped: {local}')


def fetch_json(url):
    headers = {'Accept': 'application/vnd.github+json',
               'User-Agent': 'gewuyou-harness-skill-sources'}
    token = os.environ.get('GITHUB_TOKEN')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        return json.load(response)


def get_tree(repository, revision, fetch):
    result = fetch(f'https://api.github.com/repos/{repository}/git/trees/{revision}?recursive=1')
    require(isinstance(result, dict) and result.get('truncated') is False
            and isinstance(result.get('tree'), list), 'invalid or truncated upstream tree')
    blobs, seen = {}, set()
    for entry in result['tree']:
        require(isinstance(entry, dict), 'invalid upstream tree entry')
        path = relative(entry.get('path'))
        require(path not in seen, 'duplicate upstream tree path')
        seen.add(path)
        require(isinstance(entry.get('sha'), str) and SHA.fullmatch(entry['sha'])
                and entry.get('type') in {'blob', 'tree', 'commit'}, 'invalid upstream object')
        if entry['type'] == 'blob':
            blobs[path] = entry['sha']
    return blobs


def compare(upstream, candidate, tree):
    changes = []
    baseline = upstream['baseline_blobs']
    selected = {path: blob for path, blob in tree.items() if covered(path, upstream)}
    for source in sorted(set(baseline) | set(selected)):
        old, new = baseline.get(source), selected.get(source)
        if old == new:
            continue
        affected = [mapping['local'] for mapping in upstream['mappings']
                    if source in mapping['sources'] or source in mapping.get('companion_sources', [])]
        kind = 'added-unmapped' if old is None else 'removed' if new is None else 'modified'
        changes.append({'source': source, 'kind': kind, 'baseline_blob': old,
                        'candidate_blob': new, 'affected_local': affected,
                        'candidate_url': f'https://github.com/{upstream["repository"]}/blob/{candidate}/{source}'
                        if new else None})
    return changes


def online(upstream, fetch=fetch_json):
    result = {'id': upstream['id'], 'status': 'unknown',
              'baseline_revision': upstream['revision'], 'changes': []}
    try:
        base = f'https://api.github.com/repos/{upstream["repository"]}'
        commit = fetch(f'{base}/commits/{upstream["candidate_ref"]}')
        require(isinstance(commit, dict), 'invalid candidate response')
        candidate = commit.get('sha')
        require(isinstance(candidate, str) and SHA.fullmatch(candidate), 'invalid candidate revision')
        result['candidate_revision'] = candidate
        baseline = get_tree(upstream['repository'], upstream['revision'], fetch)
        expected = {path: blob for path, blob in baseline.items() if covered(path, upstream)}
        require(expected == upstream['baseline_blobs'], 'recorded baseline differs from immutable tree')
        tree = baseline if candidate == upstream['revision'] else get_tree(
            upstream['repository'], candidate, fetch)
        result['changes'] = compare(upstream, candidate, tree)
        result['status'] = 'review-needed' if result['changes'] else 'unchanged'
        result['compare_url'] = f'https://github.com/{upstream["repository"]}/compare/{upstream["revision"]}...{candidate}'
    except HTTPError as error:
        result['error'] = f'upstream request failed (HTTP {error.code})'
    except (URLError, TimeoutError, OSError):
        result['error'] = 'upstream network request failed'
    except (ValueError, KeyError, TypeError):
        result['error'] = 'upstream evidence is invalid or incomplete'
    return result


def run(root, manifest, use_online=False, fetch=fetch_json):
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'mode': 'online' if use_online else 'offline', 'status': 'invalid', 'upstreams': []}
    try:
        validate(root, manifest)
    except (Invalid, OSError, ValueError, KeyError, TypeError) as error:
        report['error'] = str(error)
        return report, 1
    report['status'] = 'baseline-valid'
    if use_online:
        report['upstreams'] = [online(upstream, fetch) for upstream in manifest['upstreams']]
        statuses = {upstream['status'] for upstream in report['upstreams']}
        report['status'] = 'unknown' if 'unknown' in statuses else (
            'review-needed' if 'review-needed' in statuses else 'unchanged')
    code = 2 if report['status'] == 'unknown' else 3 if report['status'] == 'review-needed' else 0
    return report, code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--offline', action='store_true', help='validate local records (default)')
    mode.add_argument('--online', action='store_true', help='report public upstream changes')
    parser.add_argument('--json', action='store_true', help='print a machine-readable report')
    args = parser.parse_args()
    try:
        manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
        report, code = run(ROOT, manifest, args.online)
    except (OSError, ValueError):
        report, code = {'status': 'invalid', 'error': 'cannot read source manifest'}, 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'Skill sources: {report["status"]}')
        if 'error' in report:
            print(report['error'])
        for upstream in report.get('upstreams', []):
            print(f'{upstream["id"]}: {upstream["status"]}; {len(upstream["changes"])} changes')
            if 'error' in upstream:
                print(upstream['error'])
            for change in upstream['changes']:
                print(f'  {change["kind"]}: {change["source"]} -> {", ".join(change["affected_local"]) or "unmapped"}')
            if 'compare_url' in upstream:
                print(upstream['compare_url'])
    return code


if __name__ == '__main__':
    utf8_entry()
    raise SystemExit(main())
