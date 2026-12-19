"""Repository hosting boundary. Workflow policy stays with callers and repositories."""
from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlsplit


class Blocked(RuntimeError):
    pass


class Unsupported(Blocked):
    pass


def command(argv, root, *, input=None, return_status=False):
    try:
        result = subprocess.run(argv, cwd=root, input=input, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        raise Blocked(f'{argv[0]} unavailable; inspect the selected repository tooling') from error
    if result.returncode:
        # CLI stderr and command bodies can contain credentials or private logs.
        raise Blocked(f'{argv[0]} operation failed (exit {result.returncode}); inspect the selected repository tooling.')
    if return_status:
        codes = re.findall(r'HTTP/[\d.]+\s+(\d{3})', result.stderr)
        return result.stdout.strip(), int(codes[-1]) if codes else None
    return result.stdout.strip()


def remote_identity(remote):
    """Parse transport without contacting a server or discarding its port."""
    if '://' not in remote:
        match = re.fullmatch(r'(?:[^/@:]+@)?([^/:]+):(.+)', remote)
        if not match:
            raise Blocked('Hosting requires an HTTPS/SSH origin, not a local path')
        host, path = match.groups()
        # Resolve local SSH aliases without executing a remote command.
        try:
            result = subprocess.run(['ssh', '-G', host], capture_output=True, text=True, timeout=5)
            fields = dict(line.split(None, 1) for line in result.stdout.splitlines() if ' ' in line)
            if result.returncode == 0:
                host = fields.get('hostname', host)
        except (OSError, subprocess.SubprocessError):
            pass
        path = path.rstrip('/').removesuffix('.git')
        parts = path.split('/')
        if len(parts) < 2 or any(p in {'', '.', '..'} for p in parts) or any(c.isspace() or c in '?#' for c in path):
            raise Blocked('Origin repository path is invalid')
        return host.casefold(), path
    parsed = urlsplit(remote)
    if (parsed.scheme not in {'http', 'https', 'ssh'} or not parsed.hostname or parsed.password
            or parsed.query or parsed.fragment or (parsed.scheme != 'ssh' and parsed.username)):
        raise Blocked('Use a credential-free HTTPS/SSH origin')
    host = parsed.hostname.casefold()
    if parsed.port and parsed.scheme != 'ssh':
        host += ':' + str(parsed.port)
    path = parsed.path.strip('/').removesuffix('.git')
    parts = path.split('/')
    if len(parts) < 2 or any(p in {'', '.', '..'} for p in parts) or any(c.isspace() for c in path):
        raise Blocked('Origin repository path is invalid')
    return host, path


def configuration(root, provider=None, api_url=None, merge_method=None, settings=None):
    try:
        config = dict(settings) if settings is not None else json.loads(os.environ.get('GEWUYOU_HOSTING', '{}'))
    except ValueError as error:
        raise Blocked('Invalid GEWUYOU_HOSTING configuration') from error
    if not isinstance(config, dict):
        raise Blocked('Invalid hosting configuration')
    for key, value in [('provider', provider), ('api_url', api_url), ('merge_method', merge_method)]:
        if value is not None:
            if config.get(key) not in (None, value):
                raise Blocked('Explicit hosting configuration conflicts with the selected adapter')
            config[key] = value
    # Read the configured URL, not Git's insteadOf transport rewrite.
    remote = command(['git', 'config', '--get', 'remote.origin.url'], root)
    host, repository = remote_identity(remote)
    if config.get('origin') and config['origin'] != remote:
        raise Blocked('Hosting origin differs from the selected adapter')
    detected = next((name for name, adapter in PROVIDERS.items() if host in adapter.public_hosts), None)
    kind = config.get('provider') or detected
    if kind not in PROVIDERS:
        raise Blocked('Unknown hosting provider; declare member hosting.provider or pass --provider')
    if detected and kind != detected:
        raise Blocked('Declared hosting provider conflicts with the origin server')
    adapter = PROVIDERS[kind]
    if not adapter.allow_subgroups and len(repository.split('/')) != 2:
        raise Blocked('Origin repository path is invalid')
    api = config.get('api_url')
    if api is not None and not isinstance(api, str):
        raise Blocked('hosting.api_url must be a credential-free HTTP API base')
    if not api:
        api = adapter.default_api_url(remote, host)
    parsed = urlsplit(api)
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise Blocked('hosting.api_url must be a credential-free HTTP API base')
    adapter.validate_api_url(api.rstrip('/'), host, explicit=bool(config.get('api_url')))
    return {**config, 'provider': kind, 'api_url': api.rstrip('/'), 'host': host,
            'repository': repository, 'origin': remote}


def for_repository(root, **options):
    config = configuration(root, **options)
    return PROVIDERS[config['provider']](root, config)


def add_arguments(parser):
    parser.add_argument('--provider', choices=sorted(PROVIDERS))
    parser.add_argument('--api-url', help='Credential-free API base for the selected origin')
    parser.add_argument('--merge-method', choices=['merge', 'squash', 'rebase'])


def configure_arguments(args):
    # Resolve once at the command's selected root; nested lifecycle calls inherit it.
    options = {k: v for k, v in [('provider', args.provider), ('api_url', args.api_url),
                                ('merge_method', args.merge_method)] if v is not None}
    current = json.loads(os.environ.get('GEWUYOU_HOSTING', '{}'))
    if any(k in current and current[k] != v for k, v in options.items()):
        raise Blocked('Explicit hosting configuration conflicts with the selected adapter')
    os.environ['GEWUYOU_HOSTING'] = json.dumps({**current, **options})


class Hosting:
    provider = ''
    public_hosts = ()
    page_size_parameter = 'limit'
    workflow_directory = None
    workflow_repair = None
    allow_subgroups = False
    label_field = 'id'

    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.repository = config['repository']
        self.prefix = '/repos/' + self.repository

    def identity(self):
        return {k: self.config[k] for k in ('provider', 'host', 'repository', 'api_url', 'origin')}

    @staticmethod
    def default_api_url(remote, host):
        raise Unsupported('Declare hosting.api_url for this provider')

    @staticmethod
    def validate_api_url(api, host, *, explicit):
        if urlsplit(api).netloc.casefold() != host:
            raise Blocked('Hosting API server does not match origin; resolve the server mapping first')

    def select_login(self, name):
        raise Unsupported('--login is unavailable for the selected provider')

    def pages(self, endpoint, key=None):
        values, seen = [], set()
        for page in range(1, 10001):
            response = self.request(endpoint + ('&' if '?' in endpoint else '?')
                                    + f'{self.page_size_parameter}=50&page={page}')
            items = response.get(key) if key and isinstance(response, dict) else response
            if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
                raise Blocked('Invalid paginated API response')
            if not items:
                return values
            signature = json.dumps(items, sort_keys=True)
            if signature in seen:
                raise Blocked('Remote pagination repeated a page; refusing an incomplete inventory')
            seen.add(signature)
            values.extend(items)
        raise Blocked('Remote pagination exceeded the bounded inventory limit')

    def repository_info(self):
        value = self.request(self.prefix)
        if not isinstance(value, dict) or not value.get('default_branch'):
            raise Blocked('Remote repository metadata is incomplete')
        full_name = value.get('full_name')
        if not full_name or full_name.casefold() != self.repository.casefold():
            raise Blocked('Remote repository identity does not match origin')
        return value

    def template_directory(self, root):
        if not self.workflow_directory:
            raise Unsupported('Issue templates are unavailable for the selected provider')
        return Path(root) / Path(self.workflow_directory).parent / 'ISSUE_TEMPLATE'

    def get_pull(self, number):
        value = self.request(f'{self.prefix}/pulls/{number}')
        if not isinstance(value, dict) or value.get('number') != number:
            raise Blocked('Invalid PR identity response')
        return value

    def list_pulls(self, branches=None):
        if branches is not None and not branches:
            return []
        pulls = self.pages(self.prefix + '/pulls?state=open') + self.pages(self.prefix + '/pulls?state=closed')
        return pulls if branches is None else [p for p in pulls if (p.get('head') or {}).get('ref') in branches
                                                or (p.get('head') or {}).get('label') in branches]

    def pulls(self, branch):
        pulls = self.pages(self.prefix + '/pulls?state=open')
        if any(not (p.get('head') or {}).get('ref') or
               not ((p.get('head') or {}).get('repo') or {}).get('full_name') for p in pulls):
            raise Blocked('An open PR source identity is unavailable; inspect the remote before publication')
        return [p for p in pulls if p['head']['ref'] == branch and
                p['head']['repo']['full_name'].casefold() == self.repository.casefold()]

    def create_pull(self, payload):
        return self.request(self.prefix + '/pulls', 'POST', payload)

    def update_pull(self, number, payload):
        return self.request(f'{self.prefix}/pulls/{number}', 'PATCH', payload)

    def issues(self):
        return [i for i in self.pages(self.prefix + '/issues?state=all') if not i.get('pull_request')]

    def labels(self):
        return self.pages(self.prefix + '/labels')

    def get_issue(self, number):
        return self.request(f'{self.prefix}/issues/{number}')

    def create_issue(self, payload):
        return self.request(self.prefix + '/issues', 'POST', payload)

    def assign_issue(self, number, assignees):
        return self.request(f'{self.prefix}/issues/{number}', 'PATCH', {'assignees': assignees})

    def assignees(self):
        return self.request(self.prefix + '/assignees')

    def user(self, login):
        return self.request('/users/' + quote(login, safe=''))

    def branch_head(self, base):
        value = self.request(self.prefix + '/branches/' + quote(base, safe=''))
        return value['commit'].get('sha') or value['commit']['id']

    def reviews(self, number):
        return self.pages(f'{self.prefix}/pulls/{number}/reviews')

    def checks(self, sha):
        latest = {}
        for s in sorted(self.pages(self.prefix + '/statuses/' + sha), key=lambda s: s['id'], reverse=True):
            latest.setdefault(s['context'], s)
        return list(latest.values())

    def runs(self, sha=None):
        runs = self.pages(self.prefix + '/actions/runs', 'workflow_runs')
        if any(not run.get('id') or not run.get('head_sha') for run in runs):
            raise Blocked('Workflow run inventory is incomplete')
        return [r for r in runs if not sha or r.get('head_sha') == sha]

    def get_run(self, number):
        run = self.request(f'{self.prefix}/actions/runs/{number}')
        if not isinstance(run, dict) or run.get('id') != number or not run.get('head_sha'):
            raise Blocked('Workflow run identity is incomplete or mismatched')
        return run

    def jobs(self, number):
        jobs = self.pages(f'{self.prefix}/actions/runs/{number}/jobs', 'jobs')
        for job in jobs:
            steps = job.get('steps') or []
            if not job.get('id') or not isinstance(steps, list) or any(not isinstance(step, dict) for step in steps):
                raise Blocked('Workflow job inventory is incomplete')
            job['steps'] = steps
        return jobs

    def merge_method(self, repo):
        method = self.config.get('merge_method') or repo.get('default_merge_style') or 'merge'
        allowed = {'merge': 'allow_merge_commits', 'squash': 'allow_squash_merge', 'rebase': 'allow_rebase',
                   'rebase-merge': 'allow_rebase_explicit', 'fast-forward-only': 'allow_fast_forward_only_merge'}
        if method not in allowed or repo.get(allowed[method]) is not True:
            raise Blocked('Configured/default merge method is unavailable; configure an allowed method')
        return method


class Gitea(Hosting):
    provider = 'gitea'
    workflow_directory = '.gitea/workflows'
    workflow_repair = 'bash-cache'

    @staticmethod
    def default_api_url(remote, host):
        if not remote.startswith(('http://', 'https://')):
            raise Blocked('Declare hosting.api_url for a Gitea SSH origin')
        parsed = urlsplit(remote)
        return parsed.scheme + '://' + parsed.netloc + '/api/v1'

    @staticmethod
    def validate_api_url(api, host, *, explicit):
        if not explicit:
            Hosting.validate_api_url(api, host, explicit=explicit)

    def select_login(self, name):
        os.environ['GEWUYOU_HOSTING_LOGIN'] = name

    def __init__(self, root, config=None):
        super().__init__(root, config or configuration(root, provider='gitea'))

    def login(self):
        if hasattr(self, '_login'):
            return self._login
        # Inspect only the existing CLI inventory, never print it or copy credentials.
        values = json.loads(command(['tea', 'logins', 'list', '--output', 'json'], self.root))
        if not isinstance(values, list):
            raise Blocked('Tea login inventory is unavailable')
        requested = os.environ.get('GEWUYOU_HOSTING_LOGIN')
        candidates = []
        for value in values:
            item = {k.casefold(): v for k, v in value.items()}
            base = str(item.get('url', '')).rstrip('/') + '/api/v1'
            if base == self.config['api_url'] and (not requested or item.get('name') == requested):
                candidates.append(item.get('name'))
        if len(candidates) != 1 or not candidates[0]:
            raise Blocked('No unique Tea login matches hosting.api_url; configure its explicit server mapping/login')
        self._login = candidates[0]
        return self._login

    def request(self, endpoint, method='GET', payload=None):
        if not endpoint.startswith('/') or endpoint.startswith('//'):
            raise Blocked('Invalid hosting endpoint')
        # Absolute URL prevents Tea from routing a foreign origin to its default server.
        argv = ['tea', 'api', '--repo', str(self.root), '--login', self.login(), '--include', '-X', method]
        if payload is not None:
            argv += ['-d', '@-']
        output, self.last_status = command([*argv, self.config['api_url'] + endpoint], self.root,
                                          input=json.dumps(payload) if payload is not None else None,
                                          return_status=True)
        try:
            return json.loads(output) if output else None
        except ValueError as error:
            raise Blocked('Hosting returned invalid JSON') from error

    def protections(self, base):
        values = self.request(self.prefix + '/branch_protections')
        if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
            raise Blocked('Branch protection inventory is unavailable')
        return [p for p in values if fnmatch.fnmatchcase(base, p.get('rule_name') or p.get('branch_name', ''))]

    def merge_pull(self, number, head, method, *, automatic=False, delete_branch=False):
        return self.request(f'{self.prefix}/pulls/{number}/merge', 'POST', {
            'do': method, 'head_commit_id': head, 'force_merge': False,
            'delete_branch_after_merge': bool(delete_branch), 'merge_when_checks_succeed': automatic})

    def auto_merge(self, number, head, method):
        repo = self.repository_info()
        if repo.get('allow_auto_merge') is False:
            raise Unsupported('Gitea automatic merge is unavailable on this repository/server')
        current = self.get_pull(number)
        if current['head']['sha'] != head or current['state'] != 'open':
            raise Blocked('Automatic merge source changed or closed')
        try:
            self.merge_pull(number, head, method, automatic=True)
        except Blocked:
            # Reconcile once after an uncertain write; never repeat the write.
            self.last_status = None
        scheduled = getattr(self, 'last_status', None) == 201
        pr = self.get_pull(number)
        if pr['head']['sha'] != head or (not pr.get('merged') and not (scheduled and pr['state'] == 'open')):
            raise Blocked('Automatic merge setup could not be verified; retain the PR and return')
        return 'merged' if pr.get('merged') else 'enabled'

    def job_log(self, run, job):
        return command(['tea', 'actions', 'runs', 'logs', str(run), '--job', str(job),
                        '--repo', self.repository, '--login', self.login()], self.root)


class GitHub(Hosting):
    provider = 'github'
    public_hosts = ('github.com',)
    page_size_parameter = 'per_page'
    workflow_directory = '.github/workflows'
    label_field = 'name'

    @staticmethod
    def default_api_url(remote, host):
        return 'https://api.github.com' if host == 'github.com' else 'https://' + host + '/api/v3'

    @staticmethod
    def validate_api_url(api, host, *, explicit):
        if api != GitHub.default_api_url(None, host):
            raise Unsupported('GitHub API base must match the selected gh server API')

    def request(self, endpoint, method='GET', payload=None):
        if not endpoint.startswith('/') or endpoint.startswith('//'):
            raise Blocked('Invalid hosting endpoint')
        argv = ['gh', 'api', '--hostname', self.config['host'], '-X', method]
        if payload is not None:
            argv += ['--input', '-']
        output = command([*argv, 'graphql' if endpoint == '/graphql' else endpoint], self.root,
                         input=json.dumps(payload) if payload is not None else None)
        try:
            return json.loads(output) if output else None
        except ValueError as error:
            raise Blocked('Hosting returned invalid JSON') from error

    def repository_info(self):
        repo = super().repository_info()
        return {**repo, 'allow_merge_commits': repo.get('allow_merge_commit'),
                'allow_rebase': repo.get('allow_rebase_merge')}

    def get_pull(self, number):
        pr = super().get_pull(number)
        return {**pr, 'requested_reviewers_teams': pr.get('requested_teams') or []}

    def list_pulls(self, branches=None):
        # GitHub list responses omit authoritative merged/mergeable information.
        if branches is not None and not branches:
            return []
        pulls = self.pages(self.prefix + '/pulls?state=all')
        return [self.get_pull(p['number']) for p in pulls if branches is None
                or (p.get('head') or {}).get('ref') in branches]

    def assignees(self):
        return self.pages(self.prefix + '/assignees')

    def reviews(self, number):
        latest = {}
        pending = []
        for review in sorted(super().reviews(number), key=lambda r: r['id']):
            if review['state'] == 'PENDING':
                pending.append(review)
            elif review['state'] in {'APPROVED','CHANGES_REQUESTED','DISMISSED'}:
                latest[review['user']['id']] = review
        return [{**r, 'state': 'REQUEST_CHANGES' if r['state'] == 'CHANGES_REQUESTED' else r['state']}
                for r in [*latest.values(), *pending] if r['state'] != 'DISMISSED']

    def create_issue(self, payload):
        # GitHub accepts label names, Gitea accepts numeric IDs.
        return super().create_issue({**payload, 'labels': [str(v) for v in payload.get('labels', [])]})

    def checks(self, sha):
        values = []
        latest_statuses = {}
        for s in sorted(self.pages(f'{self.prefix}/commits/{sha}/statuses'), key=lambda s: s['id'], reverse=True):
            latest_statuses.setdefault(s['context'], s)
        for s in latest_statuses.values():
            values.append({**s, 'status': s.get('state'), 'kind': 'status', 'app_id': None})
        latest = {}
        for c in sorted(self.pages(f'{self.prefix}/commits/{sha}/check-runs', 'check_runs'),
                        key=lambda c: c['id'], reverse=True):
            key = (c['name'], (c.get('app') or {}).get('id'))
            latest.setdefault(key, c)
        for (name, app), c in latest.items():
            conclusion = c.get('conclusion')
            state = 'pending' if c.get('status') != 'completed' else (
                'success' if conclusion in {'success', 'neutral', 'skipped'} else 'failure')
            values.append({'id': c['id'], 'context': name, 'app_id': app, 'kind': 'check',
                           'status': state, 'conclusion': conclusion, 'target_url': c.get('html_url')})
        return values

    def protections(self, base):
        # Classic protection is only queried when the branch advertises protection.
        branch = self.request(self.prefix + '/branches/' + quote(base, safe=''))
        rules = self.pages(self.prefix + '/rules/branches/' + quote(base, safe=''))
        classic = None
        if branch.get('protected'):
            # A ruleset-only branch may have no classic protection. GraphQL distinguishes
            # absence from a denied REST protection request without swallowing a 404.
            query = ('query($owner:String!,$name:String!,$ref:String!){repository(owner:$owner,name:$name)'
                     '{ref(qualifiedName:$ref){branchProtectionRule{requiresStatusChecks '
                     'requiresStrictStatusChecks requiredStatusCheckContexts requiresApprovingReviews '
                     'requiredApprovingReviewCount}}}}')
            data = self.graphql(query, {'owner': self.repository.split('/')[0],
                                      'name': self.repository.split('/')[1], 'ref': 'refs/heads/' + base})
            ref = data['repository']['ref']
            if ref is None:
                raise Blocked('Protected branch identity is unavailable')
            classic = ref['branchProtectionRule']
        contexts, required_checks, approvals = set(), [], 0
        strict = False
        if classic:
            contexts.update(classic['requiredStatusCheckContexts'] if classic['requiresStatusChecks'] else [])
            approvals = classic['requiredApprovingReviewCount'] if classic['requiresApprovingReviews'] else 0
            strict = classic['requiresStrictStatusChecks']
            details = self.request(self.prefix + '/branches/' + quote(base, safe='') + '/protection')
            status_policy = details.get('required_status_checks') or {}
            required_checks.extend((c['context'], c.get('app_id')) for c in status_policy.get('checks', []))
            # These require evidence beyond statuses/approvals. Server readiness below
            # includes them; permissions or unknown fields never become approval.
        for rule in rules:
            kind, params = rule.get('type'), rule.get('parameters') or {}
            if kind == 'required_status_checks':
                for check in params.get('required_status_checks', []):
                    contexts.add(check['context'])
                    required_checks.append((check['context'], check.get('integration_id')))
                strict |= params.get('strict_required_status_checks_policy', False)
            elif kind == 'pull_request':
                approvals = max(approvals, params.get('required_approving_review_count', 0))
            elif kind not in {'required_signatures', 'required_linear_history', 'required_deployments',
                              'merge_queue', 'required_workflows', 'code_scanning', 'code_quality', 'creation', 'deletion',
                              'non_fast_forward', 'update'}:
                raise Unsupported('Unknown active GitHub rule; cannot establish merge readiness: ' + str(kind))
        return [{'rule_name': base, 'enable_status_check': bool(contexts),
                 'status_check_contexts': sorted(contexts), 'required_checks': required_checks,
                 'required_approvals': approvals, 'strict': strict, 'classic': classic, 'rules': rules}]

    def graphql(self, query, variables):
        value = self.request('/graphql', 'POST', {'query': query, 'variables': variables})
        if not isinstance(value, dict) or value.get('errors') or not isinstance(value.get('data'), dict):
            raise Blocked('GitHub GraphQL evidence is incomplete')
        return value['data']

    def readiness_evidence(self, number, head):
        query = ('query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)'
                 '{pullRequest(number:$number){headRefOid mergeable mergeStateStatus reviewDecision}}}')
        pr = self.graphql(query, {'owner': self.repository.split('/')[0],
                                'name': self.repository.split('/')[1], 'number': number})['repository']['pullRequest']
        if not pr or pr['headRefOid'] != head or pr['mergeable'] != 'MERGEABLE':
            raise Blocked('GitHub mergeability is unknown, conflicting or changed')
        if pr['mergeStateStatus'] != 'CLEAN' or pr.get('reviewDecision') in {'CHANGES_REQUESTED', 'REVIEW_REQUIRED'}:
            raise Blocked('GitHub required checks, reviews, rules or merge queue remain outstanding')
        return pr

    def merge_pull(self, number, head, method, *, automatic=False, delete_branch=False):
        if automatic:
            return self.auto_merge(number, head, method)
        return self.request(f'{self.prefix}/pulls/{number}/merge', 'PUT', {'sha': head, 'merge_method': method})

    def auto_merge(self, number, head, method):
        if method not in {'merge', 'squash', 'rebase'}:
            raise Unsupported('Unsupported GitHub merge method')
        try:
            command(['gh', 'pr', 'merge', str(number), '--repo', self.config['host'] + '/' + self.repository,
                     '--auto', '--' + method, '--match-head-commit', head], self.root)
        except Blocked:
            pass  # One authoritative readback reconciles an uncertain setup.
        query = ('query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)'
                 '{pullRequest(number:$number){headRefOid merged autoMergeRequest{enabledAt} '
                 'mergeQueueEntry{id}}}}')
        pr = self.graphql(query, {'owner': self.repository.split('/')[0],
                                'name': self.repository.split('/')[1], 'number': number})['repository']['pullRequest']
        if not pr or pr['headRefOid'] != head:
            raise Blocked('Automatic merge head changed; retain the PR and return')
        if pr['merged']:
            return 'merged'
        if pr.get('mergeQueueEntry'):
            return 'queued'
        if pr.get('autoMergeRequest'):
            return 'enabled'
        raise Blocked('Automatic merge setup could not be verified; retain the PR and return')

    def job_log(self, run, job):
        return command(['gh', 'run', 'view', str(run), '--job', str(job), '--log-failed',
                        '--repo', self.config['host'] + '/' + self.repository], self.root)


def _gitlab_ci_state(status):
    mapping = {
        'success': ('completed', 'success'),
        'failed': ('completed', 'failure'),
        'canceled': ('completed', 'cancelled'),
        'skipped': ('completed', 'skipped'),
        'manual': ('completed', 'action_required'),
    }
    if status in mapping:
        return mapping[status]
    if status in {'running', 'pending', 'created', 'waiting_for_resource', 'preparing', 'scheduled'}:
        return ('in_progress', None)
    return ('completed', status)


class GitLab(Hosting):
    provider = 'gitlab'
    public_hosts = ('gitlab.com',)
    page_size_parameter = 'per_page'
    workflow_directory = '.gitlab'
    allow_subgroups = True
    label_field = 'name'

    @staticmethod
    def default_api_url(remote, host):
        if remote and remote.startswith(('http://', 'https://')):
            parsed = urlsplit(remote)
            return parsed.scheme + '://' + parsed.netloc + '/api/v4'
        return 'https://' + host + '/api/v4'

    @staticmethod
    def validate_api_url(api, host, *, explicit):
        parsed = urlsplit(api)
        if parsed.path.rstrip('/') != '/api/v4':
            raise Unsupported('GitLab API base must end with /api/v4')
        if not explicit and parsed.netloc.casefold() != host:
            raise Blocked('Hosting API server does not match origin; resolve the server mapping first')

    def __init__(self, root, config=None):
        super().__init__(root, config or configuration(root, provider='gitlab'))
        self.project_id = quote(self.repository, safe='')
        self.prefix = '/projects/' + self.project_id
        self.glab_host = urlsplit(self.config['api_url']).netloc

    def template_directory(self, root):
        return Path(root) / '.gitlab/issue_templates'

    def request(self, endpoint, method='GET', payload=None):
        if not endpoint.startswith('/') or endpoint.startswith('//'):
            raise Blocked('Invalid hosting endpoint')
        argv = ['glab', 'api', '--hostname', self.glab_host, '-X', method]
        if payload is not None:
            argv += ['--input', '-']
        output = command([*argv, endpoint.lstrip('/')], self.root,
                         input=json.dumps(payload) if payload is not None else None)
        try:
            return json.loads(output) if output else None
        except ValueError as error:
            raise Blocked('Hosting returned invalid JSON') from error

    def repository_info(self):
        value = self.request(self.prefix)
        if not isinstance(value, dict) or not value.get('default_branch'):
            raise Blocked('Remote repository metadata is incomplete')
        full_name = value.get('path_with_namespace')
        if not full_name or full_name.casefold() != self.repository.casefold():
            raise Blocked('Remote repository identity does not match origin')
        gitlab_method = value.get('merge_method')
        squash_opt = value.get('squash_option')
        allow_merge = (gitlab_method in (None, 'merge') and squash_opt != 'always')
        allow_rebase = (gitlab_method in {'rebase_merge', 'ff'} and squash_opt != 'always')
        allow_squash = squash_opt in {'always', 'default_on', 'default_off'}
        default_style = (
            'squash' if squash_opt in {'always', 'default_on'}
            else 'rebase' if gitlab_method in {'rebase_merge', 'ff'}
            else 'merge'
        )
        return {
            **value,
            'full_name': full_name,
            'html_url': value.get('web_url') or '',
            'allow_merge_commits': allow_merge,
            'allow_rebase': allow_rebase,
            'allow_squash_merge': allow_squash,
            'default_merge_style': default_style,
            'allow_auto_merge': True,
        }

    def _normalize_mr(self, mr):
        if not isinstance(mr, dict) or type(mr.get('iid')) is not int:
            raise Blocked('Invalid PR identity response')
        raw_state = mr.get('state')
        merged = raw_state == 'merged'
        state = 'open' if raw_state == 'opened' else 'closed'
        src_pid = mr.get('source_project_id')
        tgt_pid = mr.get('target_project_id')
        if src_pid is not None and tgt_pid is not None and src_pid == tgt_pid:
            head_repo = {'full_name': self.repository}
            base_repo = {'full_name': self.repository}
        else:
            head_repo = {'full_name': f'fork:{src_pid}'} if src_pid is not None else {}
            base_repo = {'full_name': self.repository} if tgt_pid is not None else {}
        diff_refs = mr.get('diff_refs') if isinstance(mr.get('diff_refs'), dict) else {}
        head_sha = diff_refs.get('head_sha') or mr.get('sha')
        base_sha = diff_refs.get('start_sha') or diff_refs.get('base_sha')
        merge_commit_sha = mr.get('merge_commit_sha') or mr.get('squash_commit_sha') or (head_sha if merged else None)
        detailed = mr.get('detailed_merge_status')
        blocking_ok = mr.get('blocking_discussions_resolved', True) is not False
        if detailed is not None:
            mergeable = detailed == 'mergeable' and not mr.get('has_conflicts') and blocking_ok
        elif mr.get('merge_status') is not None:
            mergeable = mr.get('merge_status') == 'can_be_merged' and not mr.get('has_conflicts') and blocking_ok
        else:
            mergeable = False
        author = mr.get('author') if isinstance(mr.get('author'), dict) else {}
        return {
            'number': mr['iid'],
            'title': mr.get('title') or '',
            'body': mr.get('description') or '',
            'html_url': mr.get('web_url') or '',
            'state': state,
            'merged': merged,
            'draft': bool(mr.get('draft') or mr.get('work_in_progress')),
            'mergeable': mergeable,
            'merge_commit_sha': merge_commit_sha,
            'head': {'ref': mr.get('source_branch'), 'sha': head_sha, 'repo': head_repo},
            'base': {'ref': mr.get('target_branch'), 'sha': base_sha, 'repo': base_repo},
            'user': {'id': author.get('id'), 'login': author.get('username')},
            'requested_reviewers': [],
            'requested_reviewers_teams': [],
            'gitlab_raw_state': raw_state,
            'gitlab_detailed_merge_status': detailed,
            'gitlab_blocking_discussions_resolved': mr.get('blocking_discussions_resolved'),
            'gitlab_has_conflicts': mr.get('has_conflicts'),
            'gitlab_auto_merge_enabled': bool(mr.get('auto_merge_enabled') or mr.get('merge_when_pipeline_succeeds')),
        }

    def get_pull(self, number):
        value = self.request(f'{self.prefix}/merge_requests/{number}')
        if not isinstance(value, dict) or value.get('iid') != number:
            raise Blocked('Invalid PR identity response')
        return self._normalize_mr(value)

    def list_pulls(self, branches=None):
        if branches is not None and not branches:
            return []
        mrs = self.pages(self.prefix + '/merge_requests?state=all')
        return [self.get_pull(mr['iid']) for mr in mrs
                if branches is None or mr.get('source_branch') in branches]

    def pulls(self, branch):
        mrs = self.pages(self.prefix + '/merge_requests?state=opened&source_branch=' + quote(branch, safe=''))
        normalized = []
        for mr in mrs:
            item = self._normalize_mr(mr)
            if not item['head'].get('ref') or not (item['head'].get('repo') or {}).get('full_name'):
                raise Blocked('An open PR source identity is unavailable; inspect the remote before publication')
            if (item['head']['ref'] == branch
                    and item['head']['repo']['full_name'].casefold() == self.repository.casefold()):
                normalized.append(item)
        return normalized

    def create_pull(self, payload):
        body = {
            'title': payload['title'],
            'description': payload.get('body', ''),
            'source_branch': payload['head'],
            'target_branch': payload['base'],
        }
        return self._normalize_mr(self.request(self.prefix + '/merge_requests', 'POST', body))

    def update_pull(self, number, payload):
        body = {}
        if 'title' in payload:
            body['title'] = payload['title']
        if 'body' in payload:
            body['description'] = payload['body']
        if 'base' in payload:
            body['target_branch'] = payload['base']
        return self._normalize_mr(self.request(f'{self.prefix}/merge_requests/{number}', 'PUT', body))

    def _normalize_issue(self, item):
        if not isinstance(item, dict) or type(item.get('iid')) is not int:
            raise Blocked('Invalid issue identity response')
        assignees = []
        for person in item.get('assignees') or []:
            if isinstance(person, dict) and person.get('username'):
                assignees.append({'id': person.get('id'), 'login': person['username']})
        return {
            'number': item['iid'],
            'title': item.get('title') or '',
            'body': item.get('description') or '',
            'html_url': item.get('web_url') or '',
            'state': 'open' if item.get('state') == 'opened' else item.get('state'),
            'assignees': assignees,
        }

    def issues(self):
        return [self._normalize_issue(i) for i in self.pages(self.prefix + '/issues?state=all')]

    def get_issue(self, number):
        return self._normalize_issue(self.request(f'{self.prefix}/issues/{number}'))

    def labels(self):
        return self.pages(self.prefix + '/labels')

    def create_issue(self, payload):
        body = {'title': payload['title'], 'description': payload.get('body', '')}
        if payload.get('labels'):
            body['labels'] = ','.join(str(v) for v in payload['labels'])
        return self._normalize_issue(self.request(self.prefix + '/issues', 'POST', body))

    def assignees(self):
        people = []
        for member in self.pages(self.prefix + '/members/all'):
            if member.get('username'):
                people.append({
                    'id': member.get('id'),
                    'login': member['username'],
                    'email': member.get('public_email') or member.get('email'),
                })
        return people

    def user(self, login):
        results = self.request('/users?username=' + quote(login, safe=''))
        if not isinstance(results, list):
            raise Blocked('Invalid user lookup response')
        matches = [u for u in results if isinstance(u, dict) and str(u.get('username', '')).casefold() == login.casefold()]
        if len(matches) != 1:
            raise Blocked('GitLab user identity could not be resolved uniquely')
        user = matches[0]
        return {'id': user.get('id'), 'login': user['username'],
                'email': user.get('public_email') or user.get('email')}

    def assign_issue(self, number, assignees):
        roster = {p['login'].casefold(): p.get('id') for p in self.assignees() if p.get('login') and p.get('id')}
        ids = []
        for login in assignees:
            uid = roster.get(login.casefold())
            if uid is None:
                uid = self.user(login).get('id')
            if type(uid) is not int:
                raise Blocked(f'Cannot resolve GitLab user id for {login}')
            ids.append(uid)
        return self._normalize_issue(self.request(f'{self.prefix}/issues/{number}', 'PUT', {'assignee_ids': ids}))

    def branch_head(self, base):
        value = self.request(self.prefix + '/repository/branches/' + quote(base, safe=''))
        return value['commit']['id']

    def protections(self, base):
        values = self.pages(self.prefix + '/protected_branches')
        repo = self.repository_info()
        require_pipeline = bool(repo.get('only_allow_merge_if_pipeline_succeeds'))
        return [
            {
                'rule_name': p.get('name', ''),
                'enable_status_check': require_pipeline,
                'status_check_contexts': [],
                'required_approvals': 0,
                'protected': True,
            }
            for p in values if fnmatch.fnmatchcase(base, p.get('name', ''))
        ]

    def checks(self, sha):
        latest = {}
        for item in sorted(self.pages(f'{self.prefix}/repository/commits/{sha}/statuses'),
                           key=lambda s: s['id'], reverse=True):
            latest.setdefault(item['name'], item)
        values = []
        for name, item in latest.items():
            raw = item.get('status')
            if raw == 'success':
                state = 'success'
            elif raw in {'pending', 'running', 'created', 'waiting_for_resource', 'preparing', 'scheduled'}:
                state = 'pending'
            else:
                state = 'failure'
            values.append({
                'id': item['id'],
                'context': name,
                'status': state,
                'kind': 'status',
                'app_id': None,
                'target_url': item.get('target_url'),
            })
        return values

    def reviews(self, number):
        approvals = self.request(f'{self.prefix}/merge_requests/{number}/approvals')
        if not isinstance(approvals, dict):
            raise Blocked('GitLab MR approval state is unavailable')
        items = []
        for entry in approvals.get('approved_by') or []:
            user = entry.get('user') if isinstance(entry, dict) else None
            if isinstance(user, dict) and user.get('id') is not None:
                items.append({
                    'user': {'id': user['id'], 'login': user.get('username')},
                    'state': 'APPROVED',
                    'official': True,
                    'stale': False,
                })
        return items

    def readiness_evidence(self, number, head):
        pr = self.get_pull(number)
        if pr['head']['sha'] != head or pr['state'] != 'open' or pr['draft']:
            raise Blocked('GitLab MR head changed, is draft, or is not open')
        if pr.get('gitlab_has_conflicts') or pr.get('gitlab_blocking_discussions_resolved') is False:
            raise Blocked('GitLab MR has conflicts or unresolved blocking discussions')
        detailed = pr.get('gitlab_detailed_merge_status')
        if detailed is not None and detailed != 'mergeable':
            raise Blocked(f'GitLab MR is not mergeable ({detailed})')
        approvals = self.request(f'{self.prefix}/merge_requests/{number}/approvals')
        if not isinstance(approvals, dict):
            raise Blocked('GitLab MR approval state is unavailable')
        if approvals.get('approved') is False or (approvals.get('approvals_left') or 0) > 0:
            raise Blocked('GitLab MR required approvals remain outstanding')
        return {'mr': pr, 'approvals': approvals}

    def merge_pull(self, number, head, method, *, automatic=False, delete_branch=False):
        if automatic:
            return self.auto_merge(number, head, method)
        if method not in {'merge', 'squash', 'rebase'}:
            raise Unsupported('Unsupported GitLab merge method')
        return self.request(f'{self.prefix}/merge_requests/{number}/merge', 'PUT', {
            'sha': head,
            'squash': method == 'squash',
            'should_remove_source_branch': bool(delete_branch),
        })

    def auto_merge(self, number, head, method):
        if method not in {'merge', 'squash', 'rebase'}:
            raise Unsupported('Unsupported GitLab merge method')
        current = self.get_pull(number)
        if current['head']['sha'] != head or current['state'] != 'open':
            raise Blocked('Automatic merge source changed or closed')
        try:
            self.request(f'{self.prefix}/merge_requests/{number}/merge', 'PUT', {
                'sha': head,
                'squash': method == 'squash',
                'should_remove_source_branch': False,
                'auto_merge': True,
                'merge_when_pipeline_succeeds': True,
            })
        except Blocked:
            pass  # Reconcile once after an uncertain write; never repeat the write.
        pr = self.get_pull(number)
        if pr['head']['sha'] != head:
            raise Blocked('Automatic merge head changed; retain the PR and return')
        if pr.get('merged'):
            return 'merged'
        if pr['state'] == 'open' and pr.get('gitlab_auto_merge_enabled'):
            return 'enabled'
        raise Blocked('Automatic merge setup could not be verified; retain the PR and return')

    def _normalize_run(self, pipeline):
        if not isinstance(pipeline, dict) or not pipeline.get('id') or not pipeline.get('sha'):
            raise Blocked('Workflow run identity is incomplete or mismatched')
        status, conclusion = _gitlab_ci_state(pipeline.get('status'))
        return {
            'id': pipeline['id'],
            'head_sha': pipeline['sha'],
            'head_branch': pipeline.get('ref'),
            'event': pipeline.get('source'),
            'status': status,
            'conclusion': conclusion,
            'html_url': pipeline.get('web_url'),
        }

    def runs(self, sha=None):
        query = f'?sha={quote(sha, safe="")}' if sha else ''
        pipelines = self.pages(self.prefix + '/pipelines' + query)
        normalized = [self._normalize_run(p) for p in pipelines]
        return [r for r in normalized if not sha or r['head_sha'] == sha]

    def get_run(self, number):
        pipeline = self.request(f'{self.prefix}/pipelines/{number}')
        if not isinstance(pipeline, dict) or pipeline.get('id') != number or not pipeline.get('sha'):
            raise Blocked('Workflow run identity is incomplete or mismatched')
        return self._normalize_run(pipeline)

    def jobs(self, number):
        items = self.pages(f'{self.prefix}/pipelines/{number}/jobs')
        normalized = []
        for job in items:
            if not isinstance(job, dict) or not job.get('id'):
                raise Blocked('Workflow job inventory is incomplete')
            status, conclusion = _gitlab_ci_state(job.get('status'))
            normalized.append({
                'id': job['id'],
                'name': job.get('name'),
                'status': status,
                'conclusion': conclusion,
                'steps': [],
            })
        return normalized

    def job_log(self, run, job):
        return command(['glab', 'api', '--hostname', self.glab_host, '-X', 'GET',
                        f'projects/{self.project_id}/jobs/{job}/trace'], self.root)


# Register built-in adapters once. CLI discovery and workspace validation use this map.
PROVIDERS = {'gitea': Gitea, 'github': GitHub, 'gitlab': GitLab}
