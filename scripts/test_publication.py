import json
from pathlib import Path
import tempfile
import subprocess
import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import publication as pub
from hosting import Gitea, GitHub


class FakeAPI(Gitea):
    config = dict(provider="gitea", host="example.invalid", repository="team/app", api_url="https://example.invalid/api/v1", origin="https://example.invalid/team/app.git")
    repository = 'team/app'
    prefix = '/repos/team/app'

    def __init__(self):
        self.items = []
        self.writes = []
        self.lose_create_response = False

    def pages(self, endpoint):
        return []

    def issues(self):
        return list(self.items)

    def request(self, endpoint, method='GET', payload=None):
        if method == 'POST':
            self.writes.append((method, payload))
            issue = {'number': len(self.items) + 1, 'title': payload['title'], 'body': payload['body'],
                     'html_url': 'https://example.invalid/issue/1', 'assignees': []}
            self.items.append(issue)
            if self.lose_create_response:
                raise pub.Blocked('response lost')
            return issue
        if method == 'PATCH':
            self.writes.append((method, payload))
            return {}
        return self.items[0]


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        self.root.mkdir()
        self.journal = Path(self.temp.name) / 'result.json'
        self.api = FakeAPI()
        self.plan = {'repository': 'team/app', 'head': 'abc', 'base_sha': 'def',
                     'issues': [{'key': 'task-one', 'resolution': 'full', 'title': 'Task', 'body': 'Facts'}]}
        self.preflight = patch.object(pub, 'preflight', return_value={'repository': 'team/app', 'head': 'abc', 'base_sha': 'def'})
        self.preflight.start()
        self.addCleanup(self.preflight.stop)
        self.identity = patch.object(pub, 'resolve_assignee', return_value=(None, 'not uniquely resolved'))
        self.identity.start()
        self.addCleanup(self.identity.stop)

    def reconcile(self, dry=False):
        return pub.reconcile(self.root, self.api, self.plan, dry, self.journal)

    def test_dry_run_has_no_mutations_or_journal(self):
        result = self.reconcile(True)
        self.assertEqual(result['status'], 'planned')
        self.assertEqual(self.api.writes, [])
        self.assertFalse(self.journal.exists())

    def test_retry_reuses_issue_and_partial_reference(self):
        self.reconcile()
        self.plan['issues'][0]['resolution'] = 'partial'
        result = self.reconcile()
        self.assertEqual(len(self.api.writes), 1)
        self.assertEqual(result['issues'][0]['reference'], 'Refs #1')

    def test_uncertain_response_is_reconciled_before_retry(self):
        self.api.lose_create_response = True
        result = self.reconcile()
        self.assertEqual(result['issues'][0]['number'], 1)
        self.assertEqual(len(self.api.writes), 1)

    def test_pending_missing_remote_result_blocks_duplicate(self):
        pub.save(self.journal, {'issues': [{'key': 'task-one', 'action': 'pending'}]})
        with self.assertRaisesRegex(pub.Blocked, 'uncertain'):
            self.reconcile()
        self.assertEqual(self.api.writes, [])

    def test_retry_keeps_later_pending_item_durable(self):
        self.reconcile()
        self.plan['issues'].append({'key': 'task-two', 'resolution': 'full', 'title': 'Second', 'body': 'Facts'})
        prior = json.loads(self.journal.read_text())
        prior['issues'].append({'key': 'task-two', 'action': 'pending'})
        pub.save(self.journal, prior)
        for _ in range(2):
            with self.assertRaisesRegex(pub.Blocked, 'uncertain'):
                self.reconcile()
            saved = json.loads(self.journal.read_text())
            self.assertEqual(saved['issues'][-1]['action'], 'pending')
        self.assertEqual(len(self.api.writes), 1)

    def test_plan_cannot_drop_unresolved_journal_items(self):
        pub.save(self.journal, {'issues': [{'key': 'outside-plan', 'action': 'pending'}]})
        with self.assertRaisesRegex(pub.Blocked, 'outside this plan'):
            self.reconcile()
        self.assertEqual(self.api.writes, [])

    def test_lookup_failure_is_not_an_empty_inventory(self):
        with patch.object(self.api, 'issues', side_effect=pub.Blocked('lookup failed')):
            with self.assertRaisesRegex(pub.Blocked, 'lookup failed'):
                self.reconcile()
        self.assertEqual(self.api.writes, [])

    def test_same_title_requires_semantic_reuse_decision(self):
        self.api.items = [{'number': 9, 'title': 'Task', 'body': 'Different requirement'}]
        with self.assertRaisesRegex(pub.Blocked, 'same title'):
            self.reconcile()
        self.assertEqual(self.api.writes, [])

    def test_changed_plan_head_is_rejected(self):
        self.plan['head'] = 'changed'
        with self.assertRaisesRegex(pub.Blocked, 'head'):
            self.reconcile()

    def test_required_template_sections_are_checked_before_writes(self):
        template = self.root / '.gitea/ISSUE_TEMPLATE/task.yaml'
        template.parent.mkdir(parents=True)
        template.write_text('title: "[Task]"\nbody:\n  - type: textarea\n    attributes:\n      label: Evidence\n    validations:\n      required: true\n')
        self.plan['issues'][0].update(template='.gitea/ISSUE_TEMPLATE/task.yaml', title='[Task] Work')
        with self.assertRaisesRegex(pub.Blocked, 'required issue section'):
            self.reconcile()
        self.assertEqual(self.api.writes, [])

    def test_assignment_preserves_existing_people_and_is_nonblocking(self):
        self.reconcile()
        self.api.items[0]['assignees'] = [{'login': 'existing'}]
        with patch.object(pub, 'resolve_assignee', return_value=('selected', 'exact email')):
            result = self.reconcile()
        self.assertEqual(self.api.writes[-1][1]['assignees'], ['existing', 'selected'])
        self.assertEqual(result['issues'][0]['assignment'], 'assigned')


class AssigneeTests(unittest.TestCase):
    def github_api(self, host='github.com'):
        return GitHub(Path('/fixture'), dict(provider='github', host=host,
            repository='team/app', api_url='https://' + host, origin='https://' + host + '/team/app.git'))

    def resolve_github(self, email, people, host='github.com'):
        api = self.github_api(host)
        profiles = {p['login']: p for p in people}
        with patch.object(pub, 'command', side_effect=[email, 'Local User']), \
                patch.object(api, 'assignees', return_value=[{'login': p['login']} for p in people]), \
                patch.object(api, 'user', side_effect=profiles.__getitem__):
            return pub.resolve_assignee(Path('/fixture'), api)

    def test_github_id_noreply_matches_without_public_email(self):
        login, reason = self.resolve_github('12345+Remote-User@users.noreply.github.com',
            [{'id': 12345, 'login': 'Remote-User', 'email': None}])
        self.assertEqual(login, 'Remote-User')
        self.assertIn('GitHub noreply identity match', reason)

    def test_github_id_noreply_survives_username_change(self):
        self.assertEqual(self.resolve_github('12345+old-name@users.noreply.github.com',
            [{'id': 12345, 'login': 'new-name', 'email': None}])[0], 'new-name')

    def test_github_legacy_noreply_matches_case_insensitive_login(self):
        self.assertEqual(self.resolve_github('remote-user@USERS.NOREPLY.GITHUB.COM',
            [{'id': 12345, 'login': 'Remote-User', 'email': None}])[0], 'Remote-User')

    def test_github_public_email_match_is_preserved(self):
        self.assertEqual(self.resolve_github('Exact@Example.invalid',
            [{'id': 12345, 'login': 'remote-user', 'email': 'exact@example.invalid'}])[0], 'remote-user')

    def test_github_noreply_rejects_wrong_id_or_address(self):
        for email in ('999+remote-user@users.noreply.github.com',
                      '12345+remote-user@users.noreply.github.com.evil.invalid',
                      'not-remote@users.noreply.github.com',
                      '12345+@users.noreply.github.com'):
            with self.subTest(email=email):
                self.assertIsNone(self.resolve_github(email,
                    [{'id': 12345, 'login': 'remote-user', 'email': None}])[0])

    def test_github_noreply_does_not_cross_host_boundary(self):
        self.assertIsNone(self.resolve_github('12345+remote-user@users.noreply.github.com',
            [{'id': 12345, 'login': 'remote-user', 'email': None}], host='github.example.invalid')[0])

    def test_gitea_does_not_infer_github_noreply_identity(self):
        api = FakeAPI()
        with patch.object(pub, 'command', side_effect=['12345+remote-user@users.noreply.github.com', 'Local User']), \
                patch.object(api, 'assignees', return_value=[{'id': 12345, 'login': 'remote-user', 'email': None}]):
            self.assertIsNone(pub.resolve_assignee(Path('/fixture'), api)[0])

    def test_github_only_queries_assignable_users(self):
        api = self.github_api()
        with patch.object(pub, 'command', side_effect=['12345+remote-user@users.noreply.github.com', 'Local User']), \
                patch.object(api, 'assignees', return_value=[]), patch.object(api, 'user') as user:
            self.assertIsNone(pub.resolve_assignee(Path('/fixture'), api)[0])
        user.assert_not_called()

    def test_github_conflicting_email_and_noreply_matches_do_not_guess(self):
        email = '12345+remote-user@users.noreply.github.com'
        self.assertIsNone(self.resolve_github(email, [
            {'id': 12345, 'login': 'remote-user', 'email': None},
            {'id': 999, 'login': 'another-user', 'email': email}])[0])

    def test_github_lookup_failure_or_malformed_profile_is_nonblocking(self):
        for response in (pub.Blocked('lookup failed'), None, {'id': 12345}):
            api = self.github_api()
            kwargs = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
            with self.subTest(response=response), \
                    patch.object(pub, 'command', side_effect=['12345+remote-user@users.noreply.github.com', 'Local User']), \
                    patch.object(api, 'assignees', return_value=[{'login': 'remote-user'}]), \
                    patch.object(api, 'user', **kwargs):
                login, reason = pub.resolve_assignee(Path('/fixture'), api)
            self.assertIsNone(login)
            self.assertIn('lookup unavailable', reason)

    def test_complete_nonpaginated_inventory_matches_git_email(self):
        api = FakeAPI()
        with patch.object(pub, 'command', side_effect=['Exact@Example.invalid', 'Local User']), \
                patch.object(api, 'request', return_value=[{'login': 'remote-user', 'email': 'exact@example.invalid'}]) as request, \
                patch.object(api, 'pages') as pages:
            login, reason = pub.resolve_assignee(Path('/fixture'), api)
        self.assertEqual(login, 'remote-user')
        self.assertIn('Exact Git email match', reason)
        request.assert_called_once_with('/repos/team/app/assignees')
        pages.assert_not_called()

    def test_ambiguous_identity_does_not_guess(self):
        api = FakeAPI()
        with patch.object(pub, 'command', side_effect=['same@example.invalid', 'Local User']), \
                patch.object(api, 'request', return_value=[{'login': name, 'email': 'same@example.invalid'} for name in ('a','b')]):
            self.assertIsNone(pub.resolve_assignee(Path('/fixture'), api)[0])


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.root = base / 'source'
        self.remote = base / 'remote.git'
        subprocess.run(['git', 'init', '-q', '--bare', str(self.remote)], check=True)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.root)], check=True)
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.root / 'source.txt').write_text('base\n', newline='\n')
        self.git('add', 'source.txt')
        self.git('commit', '-qm', 'base')
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('push', '-q', 'origin', 'main')
        self.git('checkout', '-qb', 'fix/old-topic')
        (self.root / 'source.txt').write_text('new task\n', newline='\n')
        self.git('commit', '-qam', 'current requirement')
        self.api = SimpleNamespace(repository='team/app', prefix='/repos/team/app',
            repository_info=lambda: {'default_branch': 'main'}, pulls=lambda branch: [])

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], stderr=subprocess.PIPE).decode().strip()

    def test_whole_scope_is_reported_without_renaming_or_pushing(self):
        result = pub.preflight(self.root, self.api, 'main')
        self.assertEqual(result['files'], ['source.txt'])
        self.assertEqual(result['action'], 'review_branch_name_against_complete_scope')
        self.assertEqual(self.git('branch', '--show-current'), 'fix/old-topic')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/fix/old-topic'), '')

    def test_pool_markers_cannot_be_published(self):
        for branch in ('main-01', 'pool/01'):
            with self.subTest(branch=branch):
                self.git('branch', '-m', branch)
                with self.assertRaisesRegex(pub.Blocked, 'Pool marker branch'):
                    pub.preflight(self.root, None, 'main')

    def test_existing_pr_preserves_source_branch(self):
        self.api.pulls = lambda branch: [{'number': 5, 'base': {'ref': 'main'}, 'html_url': 'https://example.invalid/5'}]
        self.assertEqual(pub.preflight(self.root, self.api)['action'], 'keep_existing_pr_branch')

    def test_query_failure_and_multiple_prs_block(self):
        def fail(branch):
            raise pub.Blocked('remote unavailable')
        self.api.pulls = fail
        with self.assertRaisesRegex(pub.Blocked, 'unavailable'):
            pub.preflight(self.root, self.api)
        self.api.pulls = lambda branch: [{}, {}]
        with self.assertRaisesRegex(pub.Blocked, 'Multiple'):
            pub.preflight(self.root, self.api)

    @unittest.skipIf(os.name == 'nt', 'fake CLI fixture needs POSIX shebang execution')
    def test_unified_pr_dry_run_performs_only_remote_reads(self):
        # A local bare remote and fake tea ensure this test cannot publish externally.
        remote = Path(self.temp.name) / 'team/app.git'
        remote.parent.mkdir()
        subprocess.run(['git', 'clone', '-q', '--bare', str(self.remote), str(remote)], check=True)
        self.git('remote', 'set-url', 'origin', 'https://example.invalid/team/app.git')
        self.git('config', 'url.' + str(remote) + '.insteadOf', 'https://example.invalid/team/app.git')
        self.git('push', '-qu', 'origin', 'fix/old-topic')
        tools = Path(self.temp.name) / 'bin'
        tools.mkdir()
        tea = tools / 'tea'
        calls = Path(self.temp.name) / 'calls.jsonl'
        tea.write_text('#!' + sys.executable + '\nimport sys,json,os\n'
            'with open(os.environ["FAKE_CALLS"],"a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
            'if sys.argv[1] == "logins": print(json.dumps([{"name":"fixture","url":"https://example.invalid"}])); raise SystemExit(0)\n'
            'method=sys.argv[sys.argv.index("-X")+1]\n'
            'if method != "GET": raise SystemExit(77)\n'
            'endpoint=sys.argv[-1].split("/api/v1")[-1]\n'
            'print(json.dumps({"default_branch":"main","full_name":"team/app","allow_merge_commits":True} if endpoint == "/repos/team/app" else []))\n')
        tea.chmod(0o755)
        plan = Path(self.temp.name) / 'plan.json'
        plan.write_text(json.dumps({'repository': 'team/app', 'head': self.git('rev-parse', 'HEAD'),
            'base': 'main', 'base_sha': self.git('rev-parse', 'main'), 'issues': [
                {'key': 'fixture', 'resolution': 'full', 'title': 'Fixture', 'body': 'Factual requirement'}]}))
        description = Path(self.temp.name) / 'description.md'
        description.write_text('Fix the fixture.\n')
        journal = Path(self.temp.name) / 'journal.json'
        helper = Path(pub.__file__).resolve().parents[1] / '.agents/skills/gewuyou-pr-create/scripts/ensure_pr.py'
        result = subprocess.run([sys.executable, str(helper), '--dry-run', '--format', 'json', '--base', 'main',
            '--issue-plan', str(plan), '--issue-result', str(journal), '--description-file', str(description)],
            cwd=self.root, capture_output=True, text=True,
            env={**os.environ, 'PATH': str(tools) + os.pathsep + os.environ['PATH'], 'FAKE_CALLS': str(calls),
                 'GEWUYOU_PROJECT_ROOT': str(self.root), 'GEWUYOU_MARKER_PREFIX': 'fixture',
                 'GEWUYOU_HOSTING': json.dumps({'provider':'gitea'})})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['issues']['status'], 'planned')
        self.assertFalse(journal.exists())
        self.assertTrue(all(json.loads(line)[json.loads(line).index('-X') + 1] == 'GET'
                            for line in calls.read_text().splitlines() if json.loads(line)[0] == 'api'))

    def test_gitlab_issue_templates_label_names_and_assignment_ids(self):
        from hosting import GitLab
        api = GitLab(self.root, dict(
            provider='gitlab', host='gitlab.example', repository='org/app',
            api_url='https://gitlab.example/api/v4', origin='https://gitlab.example/org/app.git',
        ))
        tmpl = self.root / '.gitlab/issue_templates/bug.md'
        tmpl.parent.mkdir(parents=True, exist_ok=True)
        tmpl.write_text('---\ntitle: "[Bug]"\nlabels: bug, triage\n---\nDetails\n', encoding='utf-8')
        found = pub.templates(self.root, api)
        self.assertIn('.gitlab/issue_templates/bug.md', found)

        writes = []
        created = []
        def fake_request(endpoint, method='GET', payload=None):
            if method == 'POST' and endpoint.endswith('/issues'):
                writes.append((method, payload))
                issue = {'iid': 12, 'title': payload['title'], 'description': payload['description'],
                         'web_url': 'https://gitlab.example/org/app/-/issues/12', 'state': 'opened', 'assignees': []}
                created.append(issue)
                return issue
            if method == 'PUT' and endpoint.endswith('/issues/12'):
                writes.append((method, payload))
                return {**created[0], 'assignees': [{'id': 77, 'username': 'alice'}]}
            if endpoint.endswith('/issues/12'):
                return created[0]
            return []

        def fake_pages(endpoint, key=None):
            if '/labels' in endpoint:
                return [{'id': 1, 'name': 'bug'}, {'id': 2, 'name': 'triage'}]
            if '/members/all' in endpoint:
                return [{'id': 77, 'username': 'alice', 'public_email': 'alice@example.invalid'}]
            if '/issues' in endpoint:
                return list(created)
            return []

        plan = {
            'repository': 'org/app', 'head': 'abc', 'base_sha': 'def',
            'issues': [{'key': 'fix-1', 'resolution': 'full', 'template': '.gitlab/issue_templates/bug.md',
                        'title': '[Bug] Crash', 'body': 'Repro facts'}],
        }
        journal = Path(self.temp.name) / 'gl-journal.json'
        with patch.object(pub, 'preflight', return_value={'repository': 'org/app', 'head': 'abc', 'base_sha': 'def'}), \
                patch.object(pub, 'command', side_effect=['alice@example.invalid', 'Alice']), \
                patch.object(api, 'request', side_effect=fake_request), \
                patch.object(api, 'pages', side_effect=fake_pages):
            result = pub.reconcile(self.root, api, plan, False, journal)
        self.assertEqual(result['issues'][0]['action'], 'created')
        self.assertEqual(result['issues'][0]['assignment'], 'assigned')
        self.assertEqual(writes[0][1]['labels'], 'bug,triage')
        self.assertEqual(writes[1][1]['assignee_ids'], [77])
if __name__ == '__main__':
    unittest.main()
