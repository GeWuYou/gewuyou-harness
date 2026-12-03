#!/usr/bin/env python3
"""Keep local evidence images out of remote descriptions.

A description (for example a PR body) may embed local screenshots from the task's
evidence directory. Remote readers cannot open those paths, and the paths reveal
the local machine. With an adapter `evidence-upload` capability each image is
published through that project-owned command and its link replaced by the
returned URL; without one the image becomes a short text note. Upload is off by
default. See docs/reporting.md.

    evidence.py <description.md> [--dry-run] [--output FILE]
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

from task_state import atomic_json

ENVIRONMENT = 'GEWUYOU_EVIDENCE_UPLOAD'
MARKDOWN_IMAGE = re.compile(r'!\[(?P<alt>[^\]]*)\]\(\s*(?:<(?P<angle>[^>]+)>|(?P<plain>[^)\s]+))'
                            r'(?P<title>\s+"[^"]*")?\s*\)')
HTML_IMAGE = re.compile(r'<img\b[^>]*>', re.IGNORECASE)
HTML_ATTRIBUTE = r'\b{}\s*=\s*(?P<quote>["\'])(?P<value>.*?)(?P=quote)'
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')
INLINE_CODE = re.compile(r'(`+)(?!`).*?(?<!`)\1(?!`)', re.DOTALL)
REMOTE = re.compile(r'^(?:[a-z][a-z0-9+.-]*:|//)', re.IGNORECASE)
CACHE = 'uploads.json'
TIMEOUT = 300


class EvidenceError(RuntimeError):
    pass


def capability(environ=None):
    """The adapter's upload command, or None when the project has not enabled upload."""
    raw = (os.environ if environ is None else environ).get(ENVIRONMENT)
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise EvidenceError('Invalid evidence-upload capability') from error
    argv, cwd = value.get('argv') if isinstance(value, dict) else None, value.get('cwd')
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv) \
            or not isinstance(cwd, str) or not cwd:
        raise EvidenceError('Invalid evidence-upload capability')
    return {'argv': argv, 'cwd': cwd}


def segments(text):
    """Split into (is_code, chunk) so fenced code blocks are left untouched."""
    chunk, fence, inside, parts = [], None, False, []
    for line in text.splitlines(keepends=True):
        match = FENCE.match(line)
        if match and (not inside or match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence)):
            if not inside:
                parts.append((False, ''.join(chunk)))
                chunk, fence, inside = [line], match.group(1), True
            else:
                parts.append((True, ''.join(chunk + [line])))
                chunk, fence, inside = [], None, False
            continue
        chunk.append(line)
    parts.append((inside, ''.join(chunk)))
    return parts


def local_path(target, base):
    if REMOTE.match(target) and not re.match(r'^[A-Za-z]:[\\/]', target):
        return None
    path = Path(unquote(target))
    return (path if path.is_absolute() else Path(base) / path).resolve()


class Publisher:
    def __init__(self, base, upload, dry_run):
        self.base, self.upload, self.dry_run = Path(base), upload, dry_run
        self.summary = {'uploaded': [], 'reused': [], 'planned': [], 'local_only': []}

    def note(self, alt, path):
        label = alt.strip() or path.stem
        return f'`{label}`（本地证据，未发布：{path.name}）'

    def url(self, path):
        """The published URL, or None when this run only plans the upload."""
        if not path.is_file():
            raise EvidenceError(f'Referenced evidence image is missing: {path.name}')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        cache_path = path.parent / CACHE
        try:
            cache = json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.is_file() else {}
        except ValueError:
            cache = {}
        if isinstance(cache.get(digest), dict) and valid_url(cache[digest].get('url')):
            self.summary['reused'].append(path.name)
            return cache[digest]['url']
        if self.dry_run:
            self.summary['planned'].append(path.name)
            return None
        try:
            result = subprocess.run([*self.upload['argv'], str(path)], cwd=self.upload['cwd'], capture_output=True,
                                    text=True, encoding='utf-8', timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError) as error:
            raise EvidenceError(f'Evidence upload could not run for {path.name}: {error}') from error
        if result.returncode != 0:
            raise EvidenceError(f'Evidence upload failed for {path.name}: '
                                + (result.stderr.strip() or result.stdout.strip())[-400:])
        try:
            url = json.loads(result.stdout).get('url')
        except (ValueError, AttributeError):
            url = None
        if not valid_url(url):
            raise EvidenceError(f'Evidence upload returned no http(s) URL for {path.name}')
        cache[digest] = {'url': url, 'name': path.name}
        atomic_json(cache_path, cache)
        self.summary['uploaded'].append(path.name)
        return url

    def replace(self, alt, target, rebuild):
        path = local_path(target, self.base)
        if path is None:
            return None
        if self.upload is None:
            if not path.is_file():
                raise EvidenceError(f'Referenced evidence image is missing: {path.name}')
            self.summary['local_only'].append(path.name)
            return self.note(alt, path)
        url = self.url(path)
        return rebuild(url) if url else self.note(alt, path)

    def markdown(self, match):
        target = match.group('angle') or match.group('plain')
        alt, title = match.group('alt'), match.group('title') or ''
        value = self.replace(alt, target, lambda url: f'![{alt}]({url}{title})')
        return match.group(0) if value is None else value

    def html(self, match):
        tag = match.group(0)
        source = re.search(HTML_ATTRIBUTE.format('src'), tag, re.IGNORECASE | re.DOTALL)
        if not source:
            return tag
        alt = re.search(HTML_ATTRIBUTE.format('alt'), tag, re.IGNORECASE | re.DOTALL)
        rebuild = lambda url: tag[:source.start('value')] + url + tag[source.end('value'):]
        value = self.replace(alt.group('value') if alt else '', source.group('value'), rebuild)
        return tag if value is None else value


def valid_url(value):
    return isinstance(value, str) and re.fullmatch(r'https?://\S+', value) is not None


def publish(text, base, upload=None, dry_run=False):
    """Return the description with local images published or replaced, and a summary of file names."""
    publisher = Publisher(base, upload, dry_run)
    parts = []
    rewrite = lambda prose: HTML_IMAGE.sub(publisher.html, MARKDOWN_IMAGE.sub(publisher.markdown, prose))
    for code, chunk in segments(text):
        if not code:
            # Inline code spans are examples too; only the prose between them is rewritten.
            pieces, start = [], 0
            for span in INLINE_CODE.finditer(chunk):
                pieces += [rewrite(chunk[start:span.start()]), span.group(0)]
                start = span.end()
            chunk = ''.join(pieces) + rewrite(chunk[start:])
        parts.append(chunk)
    summary = {k: v for k, v in publisher.summary.items() if v}
    return ''.join(parts), summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('description')
    parser.add_argument('--dry-run', action='store_true', help='plan uploads without running the capability')
    parser.add_argument('--output', help='write the rewritten description here instead of stdout')
    args = parser.parse_args(argv)
    try:
        source = Path(args.description).resolve()
        text, summary = publish(source.read_text(encoding='utf-8'), source.parent, capability(), args.dry_run)
    except (EvidenceError, OSError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    if args.output:
        Path(args.output).write_text(text, encoding='utf-8', newline='\n')
        print(json.dumps({'status': 'ok', 'evidence': summary}, ensure_ascii=False))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    sys.exit(main())
