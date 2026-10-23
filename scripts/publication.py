#!/usr/bin/env python3
"""Read-only publication preflight and explicit, reconciled issue operations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from workspace import resolve_project, resolve_harness_checkout


class Blocked(RuntimeError):
    pass


def command(argv, root):
    result = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise Blocked(f'{argv[0]} operation failed (exit {result.returncode}); inspect the selected repository tooling.')
    return result.stdout.strip()


class Gitea:
    def __init__(self, root):
        self.root = root
        remote = command(['git', 'remote', 'get-url', 'origin'], root)
        match = re.search(r'[:/]([^/:]+/[^/]+?)(?:\.git)?$', remote)
        if not match:
            raise Blocked('Cannot resolve the origin repository')
        self.repository = match[1]
        self.prefix = '/repos/' + self.repository

    def request(self, endpoint, method='GET', payload=None):
        argv = ['tea', 'api', '--repo', str(self.root), '--remote', 'origin', '-X', method]
        if payload is not None:
            argv += ['-d', json.dumps(payload)]
        output = command([*argv, endpoint], self.root)
        return json.loads(output) if output else None

    def pages(self, endpoint):
        values, seen = [], set()
        for page in range(1, 10001):
            items = self.request(endpoint + ('&' if '?' in endpoint else '?') + f'limit=50&page={page}')
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise Blocked('Invalid paginated API response')
            if not items:
                return values
            signature = json.dumps(items, sort_keys=True)
            if signature in seen:
                raise Blocked('Remote pagination repeated a page; refusing an incomplete inventory')
            seen.add(signature)
            values.extend(items)
        raise Blocked('Remote pagination exceeded the bounded inventory limit')

    def issues(self):
        return [i for i in self.pages(self.prefix + '/issues?state=all&type=issues') if not i.get('pull_request')]

    def pulls(self, branch):
        pulls = self.pages(self.prefix + '/pulls?state=open')
        if any(not (p.get('head') or {}).get('ref') or
               not ((p.get('head') or {}).get('repo') or {}).get('full_name') for p in pulls):
            raise Blocked('An open PR source identity is unavailable; inspect the remote before publication')
        return [p for p in pulls
                if p.get('head', {}).get('ref') == branch
                and p.get('head', {}).get('repo', {}).get('full_name', '').casefold() == self.repository.casefold()]


def preflight(root, api, base=None):
    branch = command(['git', 'branch', '--show-current'], root)
    if not branch:
        raise Blocked('Detached HEAD cannot be published')
    repo = api.request(api.prefix)
    if not isinstance(repo, dict) or not isinstance(repo.get('default_branch'), str):
        raise Blocked('Remote repository metadata is incomplete')
    pulls = api.pulls(branch)
    if len(pulls) > 1:
        raise Blocked('Multiple open PRs match this source repository and branch')
    base = base or (pulls[0]['base']['ref'] if pulls else os.environ.get('GEWUYOU_DEFAULT_BASE_BRANCH')) or repo['default_branch']
    command(['git', 'check-ref-format', 'refs/heads/' + base], root)
    if branch in {repo['default_branch'], base}:
        raise Blocked('Default/base branch cannot be used as a task publication branch')
    refs = command(['git', 'ls-remote', '--exit-code', 'origin', 'refs/heads/' + base], root).splitlines()
    if len(refs) != 1:
        raise Blocked('Remote base cannot be resolved uniquely')
    base_sha = refs[0].split()[0]
    try:
        command(['git', 'cat-file', '-e', base_sha + '^{commit}'], root)
    except Blocked:
        raise Blocked('Remote base object is missing locally; fetch the intended base, then repeat preflight') from None
    head = command(['git', 'rev-parse', 'HEAD'], root)
    source_refs = command(['git', 'ls-remote', 'origin', 'refs/heads/' + branch], root).splitlines()
    if len(source_refs) > 1:
        raise Blocked('Remote source branch cannot be resolved uniquely')
    source_sha = source_refs[0].split()[0] if source_refs else None
    merge_base = command(['git', 'merge-base', base_sha, head], root)
    commits = command(['git', 'log', '--format=%H %s', base_sha + '..' + head], root).splitlines()
    files = command(['git', 'diff', '--name-only', '-z', merge_base, head], root).split('\0')
    files = [p for p in files if p]
    if not commits or not files:
        raise Blocked('Publication scope is empty')
    return {'schema': 1, 'repository': api.repository, 'head': head, 'branch': branch,
            'base': base, 'base_sha': base_sha, 'source_remote_sha': source_sha,
            'merge_base': merge_base, 'commits': commits, 'files': files,
            'working_tree_dirty': bool(command(['git', 'status', '--porcelain'], root)),
            'open_pr': {'number': pulls[0]['number'], 'url': pulls[0].get('html_url')} if pulls else None,
            'action': 'keep_existing_pr_branch' if pulls else 'review_branch_name_against_complete_scope',
            'notice': 'Read-only facts; no rename, fetch, push, issue write or CI acceptance is implied.'}


def templates(root):
    directory = root / '.gitea/ISSUE_TEMPLATE'
    if not directory.is_dir():
        directory = root / '.github/ISSUE_TEMPLATE'
    return {str(p.relative_to(root)): p.read_text() for p in sorted(directory.glob('*'))
            if p.is_file() and p.suffix in {'.md', '.yaml', '.yml'} and p.stem != 'config'}


def validate_template(item, available):
    if not available:
        return []
    selected = item.get('template')
    if selected not in available:
        raise Blocked('Select an existing issue template from the repository inventory')
    import yaml
    text = available[selected]
    if selected.endswith('.md'):
        metadata = yaml.safe_load(text.split('---', 2)[1]) if text.startswith('---') else {}
    else:
        metadata = yaml.safe_load(text)
        for field in metadata.get('body', []):
            if field.get('validations', {}).get('required'):
                label = field.get('attributes', {}).get('label')
                match = re.search(r'^### ' + re.escape(label or '') + r'\s*\n(.*?)(?=^### |\Z)', item['body'], re.M | re.S)
                if not match or not match[1].strip():
                    raise Blocked(f'Missing required issue section: {label}')
    title = (metadata or {}).get('title', '')
    if title and not item['title'].startswith(title.strip()):
        raise Blocked('Issue title does not preserve its template prefix')
    labels = (metadata or {}).get('labels', [])
    return [s.strip() for s in labels.split(',')] if isinstance(labels, str) else labels


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def resolve_assignee(root, api):
    try:
        email = command(['git', 'config', 'user.email'], root).casefold()
        name = command(['git', 'config', 'user.name'], root)
        if not email:
            return None, 'Git email is unavailable'
        # Gitea repoGetAssignees returns the complete list and has no page parameter.
        people = api.request(api.prefix + '/assignees')
        if not isinstance(people, list) or any(not isinstance(p, dict) for p in people):
            raise Blocked('Invalid assignable-user inventory')
        matches = [p for p in people if (p.get('email') or '').casefold() == email]
        if len(matches) == 1:
            return matches[0]['login'], f'Exact Git email match; local name: {name}'
        return None, 'No unique assignable account matches the effective Git email'
    except (Blocked, OSError, ValueError, subprocess.SubprocessError):
        return None, 'Identity lookup unavailable; assignment skipped'


def reconcile(root, api, plan, dry_run, result_path=None):
    current = preflight(root, api, plan.get('base'))
    for key in ('repository', 'head', 'base_sha'):
        if plan.get(key) != current[key]:
            raise Blocked(f'Issue plan {key} no longer matches publication scope')
    available = templates(root)
    items = plan.get('issues')
    if not isinstance(items, list) or not items:
        raise Blocked('An explicit nonempty issue plan is required')
    keys = [item.get('key') for item in items]
    if any(not isinstance(key, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', key) for key in keys) or len(set(keys)) != len(keys):
        raise Blocked('Issue plan keys must be unique stable task identifiers')
    # Validate every proposed write before the first mutation.
    labels = api.pages(api.prefix + '/labels') if any(not i.get('number') for i in items) else []
    payloads = {}
    for item in items:
        if item.get('resolution') not in {'full', 'partial'}:
            raise Blocked('Each issue needs an explicit full/partial resolution judgment')
        if item.get('number'):
            if type(item['number']) is not int or item['number'] <= 0:
                raise Blocked('Invalid issue number')
            continue
        if not item.get('title', '').strip() or not item.get('body', '').strip():
            raise Blocked('New issues require a factual title and body')
        required_labels = validate_template(item, available)
        mapping = {label['name']: label['id'] for label in labels}
        if any(label not in mapping for label in required_labels):
            raise Blocked('A template label is missing remotely; resolve repository metadata first')
        payloads[item['key']] = {'title': item['title'], 'body': item['body'],
                                 'labels': [mapping[label] for label in required_labels]}
    prior = json.loads(Path(result_path).read_text()) if result_path and Path(result_path).exists() else {}
    if prior.get('repository', api.repository) != api.repository:
        raise Blocked('Issue journal belongs to another repository')
    pending = [i for i in prior.get('issues', []) if i.get('action') == 'pending']
    if any(i.get('key') not in keys for i in pending):
        raise Blocked('The journal has unresolved creates outside this plan; reconcile them first')
    assignee, assignment_reason = resolve_assignee(root, api)
    result = {'schema': 1, 'repository': api.repository, 'head': current['head'],
              'dry_run': dry_run, 'status': 'incomplete', 'issues': [], 'assignment': assignment_reason}
    def record():
        if result_path and not dry_run:
            recorded = {i['key'] for i in result['issues']}
            # Retrying an earlier item must not erase a later uncertain create.
            remaining = [i for i in pending if i['key'] not in recorded]
            save(result_path, {**result, 'issues': [*result['issues'], *remaining]})
    for item in items:
        marker = '<!-- harness-issue:' + hashlib.sha256((api.repository + ':' + item['key']).encode()).hexdigest() + ' -->'
        inventory = api.issues()  # Reconcile immediately before every possible create.
        matches = [i for i in inventory if (i['number'] == item.get('number') if item.get('number')
                                             else marker in (i.get('body') or ''))]
        if len(matches) > 1 or (item.get('number') and not matches):
            raise Blocked('Issue identity is ambiguous or unavailable')
        issue = matches[0] if matches else None
        outcome = {'key': item['key'], 'action': 'reused' if issue else 'would_create',
                   'number': issue['number'] if issue else None, 'url': issue.get('html_url') if issue else None}
        result['issues'].append(outcome)
        if not issue:
            if any(i.get('key') == item['key'] and i.get('action') == 'pending' for i in prior.get('issues', [])):
                raise Blocked('Earlier create outcome is uncertain and absent from inventory; reconcile manually before retrying')
            if any(i.get('title') == item['title'] for i in inventory):
                raise Blocked('An existing issue has the same title; review it and supply its number instead of duplicating it')
            if not dry_run:
                outcome['action'] = 'pending'
                record()
                try:
                    issue = api.request(api.prefix + '/issues', 'POST',
                                        {**payloads[item['key']], 'body': item['body'] + '\n\n' + marker})
                    if not isinstance(issue, dict) or type(issue.get('number')) is not int:
                        raise Blocked('Create response lacks an issue identity')
                except (Blocked, OSError, ValueError, subprocess.SubprocessError):
                    found = [i for i in api.issues() if marker in (i.get('body') or '')]
                    if len(found) != 1:
                        raise Blocked('Create outcome uncertain; pending operation recorded; no blind retry') from None
                    issue = found[0]
                outcome.update(action='created', number=issue['number'], url=issue.get('html_url'))
                record()
        if issue:
            outcome['reference'] = ('Closes #' if item['resolution'] == 'full' else 'Refs #') + str(issue['number'])
            outcome['assignment'] = 'skipped' if not assignee else 'would_assign'
            if assignee and not dry_run:
                try:
                    # Re-read to preserve current assignments; never replace human issue content.
                    live = api.request(api.prefix + '/issues/' + str(issue['number']))
                    assigned = {p['login'] for p in live.get('assignees') or []}
                    if assignee not in assigned:
                        api.request(api.prefix + '/issues/' + str(issue['number']), 'PATCH',
                                    {'assignees': sorted(assigned | {assignee})})
                    outcome['assignment'] = 'assigned'
                except (Blocked, OSError, ValueError, subprocess.SubprocessError):
                    outcome['assignment'] = 'failed_nonblocking'
        record()
    result['status'] = 'planned' if dry_run else 'complete'
    record()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'inventory', 'issues'))
    parser.add_argument('--harness', action='store_true', help='Explicit self-maintenance target, never a product member')
    parser.add_argument('--base')
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--result', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        resolver = resolve_harness_checkout if args.harness else resolve_project
        root = resolver(os.environ.get('GEWUYOU_PROJECT_ROOT'))
        api = Gitea(root)
        if args.action == 'preflight':
            result = preflight(root, api, args.base)
        elif args.action == 'inventory':
            result = {'repository': api.repository, 'issues': api.issues(), 'templates': templates(root)}
        else:
            if not args.plan or (not args.dry_run and not args.result):
                raise Blocked('issues requires --plan and, for writes, --result outside the repository')
            if args.result and args.result.resolve().is_relative_to(root):
                raise Blocked('Issue journals must be outside the member repository')
            result = reconcile(root, api, json.loads(args.plan.read_text()), args.dry_run, args.result)
        print(json.dumps(result, indent=2))
        return 0
    except (Blocked, OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
