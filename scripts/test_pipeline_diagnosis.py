"""Exercise shared pipeline diagnosis with local repositories and fake providers."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import hosting
import workspace

ROOT = Path(__file__).resolve().parents[1]


class RepoFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._template = tempfile.TemporaryDirectory()
        repo = Path(cls._template.name) / 'repo'
        repo.mkdir()
        subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=repo, check=True)
        subprocess.run(['git', 'config', 'user.name', 'Fixture'], cwd=repo, check=True)
        subprocess.run(['git', 'config', 'user.email', 'fixture@example.invalid'], cwd=repo, check=True)
        (repo / 'README.md').write_text('fixture', newline='\n')
        subprocess.run(['git', 'add', 'README.md'], cwd=repo, check=True)
        subprocess.run(['git', 'commit', '-qm', 'seed'], cwd=repo, check=True)
        cls._sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip()

    @classmethod
    def tearDownClass(cls):
        cls._template.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        shutil.copytree(Path(self._template.name) / 'repo', self.repo, symlinks=True)
        self.sha = self._sha

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.repo, stderr=subprocess.PIPE, text=True).strip()


class DiagnosisFixture(RepoFixture):
    def setUp(self):
        super().setUp()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.calls = self.root / 'calls.jsonl'
        transport = '''#!PYTHON
import json,os,sys
a=sys.argv[1:]
with open(os.environ['FAKE_CALLS'],'a') as f: f.write(json.dumps(a)+'\\n')
if a[0] == 'logins': print(json.dumps([{'name':'fixture','url':'https://git.example'}])); raise SystemExit(0)
if a[0] != 'api': raise SystemExit('unexpected non-API call')
if a[a.index('-X')+1] != 'GET': raise SystemExit('unexpected remote write')
p=a[-1]
if 'page=2' in p: value=[]
elif '/actions/runs/4/jobs' in p: value={'jobs':[{'id':9,'name':'test','conclusion':'failure','steps':[{'name':'test fixture','conclusion':'failure'}]}]}
elif '/actions/runs/4' in p: value={'id':4,'head_sha':os.environ['FAKE_SHA'],'conclusion':'failure','status':'completed'}
elif '/actions/runs' in p: value={'workflow_runs':[{'id':4,'head_sha':os.environ['FAKE_SHA']}]}
else: raise SystemExit('unexpected endpoint')
if 'page=2' in p: value={'jobs':[]} if '/jobs' in p else {'workflow_runs':[]}
print(json.dumps(value))
'''.replace('PYTHON', sys.executable)
        for name in ('gh', 'tea'):
            path = self.bin / name
            path.write_text(transport)
            path.chmod(0o755)

    def invoke(self, provider, extra=()):
        host = 'github.com' if provider == 'github' else 'git.example'
        if self.git('remote'):
            self.git('remote', 'remove', 'origin')
        self.git('remote', 'add', 'origin', f'https://{host}/team/app.git')
        script = ROOT / '.agents/skills/gewuyou-pipeline-diagnosis/scripts/diagnose_pipeline.py'
        env = {**os.environ, 'GEWUYOU_PROJECT_ROOT': str(self.repo), 'GEWUYOU_HOSTING': json.dumps({'provider': provider}),
               'FAKE_CALLS': str(self.calls), 'FAKE_SHA': self.sha, 'PATH': str(self.bin) + os.pathsep + os.environ['PATH']}
        env.pop('GEWUYOU_CI_REPORT_ARGV', None)
        result = subprocess.run([sys.executable, str(script), '--read-only', *extra], cwd=self.repo, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)


class DiagnosisTests(DiagnosisFixture):
    @unittest.skipIf(os.name == 'nt', 'fake CLI fixture needs POSIX shebang execution')
    def test_missing_ci_policy_does_not_prevent_remote_diagnosis_on_either_platform(self):
        for provider in ('gitea', 'github'):
            with self.subTest(provider=provider):
                report = self.invoke(provider)
                self.assertEqual(report['local']['status'], 'unavailable')
                self.assertEqual(report['remote']['status'], 'ok')
                failure = report['remote']['matching_runs'][0]['failed_jobs'][0]
                self.assertEqual(failure['failed_steps'][0]['name'], 'test fixture')
                self.assertEqual(self.git('status', '--porcelain'), '')

    def test_no_remote_mode_never_invokes_a_platform_tool(self):
        report = self.invoke('github', extra=('--no-remote',))
        self.assertEqual(report['remote']['status'], 'skipped')
        self.assertFalse(self.calls.exists())


class EvidenceTests(RepoFixture):
    def setUp(self):
        super().setUp()
        script = ROOT/'.agents/skills/gewuyou-pipeline-diagnosis/scripts/diagnose_pipeline.py'
        spec = importlib.util.spec_from_file_location('diagnosis_under_test', script)
        self.diagnosis = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {'GEWUYOU_PROJECT_ROOT': str(self.repo)}):
            spec.loader.exec_module(self.diagnosis)

    def api(self, provider):
        return hosting.PROVIDERS[provider](self.repo, {
            'provider': provider, 'host': 'git.example', 'repository': 'team/app',
            'api_url': 'https://git.example/api', 'origin': 'https://git.example/team/app.git'})

    def run_data(self):
        return {'id': 4, 'head_sha': self.sha, 'head_branch': 'main', 'event': 'push',
                'status': 'completed', 'conclusion': 'failure'}

    def job_data(self):
        return {'id': 9, 'name': 'test', 'status': 'completed', 'conclusion': 'failure',
                'steps': [{'name': 'test fixture', 'conclusion': 'failure'}]}

    def call_main(self, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['diagnose_pipeline.py', *args]), redirect_stdout(output):
            code = self.diagnosis.main()
        return code, json.loads(output.getvalue())

    def test_both_providers_paginate_and_return_the_same_failure_evidence(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            pages = [{'workflow_runs': [self.run_data()]}, {'workflow_runs': []}, self.run_data(),
                     {'jobs': [self.job_data()]}, {'jobs': []}]
            with self.subTest(provider=provider), patch.object(api, 'request', side_effect=pages) as request:
                result = self.diagnosis.remote_evidence(api, self.sha)
                self.assertEqual(result['matching_runs'][0]['failed_jobs'][0]['failed_steps'],
                                 [{'name': 'test fixture', 'conclusion': 'failure'}])
                self.assertEqual(len(request.call_args_list), 5)
                self.assertTrue(all(len(call.args) == 1 for call in request.call_args_list))
                self.assertIn(api.page_size_parameter + '=50&page=2', request.call_args_list[1].args[0])

    def test_run_readback_rejects_different_source_and_identity(self):
        for provider in ('gitea', 'github'):
            for change in ({'head_sha': 'different'}, {'id': 5}, {'head_sha': None}):
                api = self.api(provider)
                responses = [{'workflow_runs': [self.run_data()]}, {'workflow_runs': []},
                             {**self.run_data(), **change}]
                with self.subTest(provider=provider, change=change), patch.object(api, 'request', side_effect=responses):
                    with self.assertRaises(hosting.Blocked):
                        self.diagnosis.remote_evidence(api, self.sha)

    def test_no_runs_and_other_commits_produce_empty_evidence(self):
        for provider in ('gitea', 'github'):
            for runs in ([], [{**self.run_data(), 'head_sha': 'different'}]):
                api = self.api(provider)
                responses = [{'workflow_runs': runs}, {'workflow_runs': []}] if runs else [{'workflow_runs': []}]
                with self.subTest(provider=provider, runs=runs), patch.object(api, 'request', side_effect=responses):
                    self.assertEqual(self.diagnosis.remote_evidence(api, self.sha)['matching_runs'], [])

    def test_optional_job_steps_are_normalized_and_malformed_evidence_is_rejected(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            for steps in (None, [], 'bad steps', [None]):
                responses = [{'jobs': [{**self.job_data(), 'steps': steps}]}, {'jobs': []}]
                with self.subTest(provider=provider, steps=steps), patch.object(api, 'request', side_effect=responses):
                    if steps is None or steps == []:
                        self.assertEqual(api.jobs(4)[0]['steps'], [])
                    else:
                        with self.assertRaises(hosting.Blocked):
                            api.jobs(4)

    def test_authentication_failure_is_reported_as_unavailable(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            with self.subTest(provider=provider), patch.object(api, 'request', side_effect=hosting.Blocked('CLI authentication unavailable')), \
                    patch.object(self.diagnosis, 'for_repository', return_value=api), \
                    patch.dict(os.environ, {'GEWUYOU_CI_REPORT_ARGV': ''}):
                code, report = self.call_main('--read-only')
                self.assertEqual(code, 0)
                self.assertEqual(report['remote']['status'], 'unavailable')
                self.assertNotIn('matching_runs', report['remote'])

    def test_missing_job_log_retains_run_and_step_evidence(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            with self.subTest(provider=provider), patch.object(api, 'runs', return_value=[self.run_data()]), \
                    patch.object(api, 'get_run', return_value=self.run_data()), \
                    patch.object(api, 'jobs', return_value=[self.job_data()]), \
                    patch.object(api, 'job_log', side_effect=hosting.Blocked('raw secret must stay private')):
                result = self.diagnosis.remote_evidence(api, self.sha, include_logs=True)
                failure = result['matching_runs'][0]['failed_jobs'][0]
                self.assertEqual(failure['log_status'], 'unavailable')
                self.assertTrue(failure['failed_steps'])
                self.assertNotIn('raw secret', json.dumps(result))

    def test_logs_are_bounded_and_redact_credentials_on_both_providers(self):
        log = ('x' * 13000 + '\nAuthorization: Bearer bearer-value\nAuthorization: Basic basic-value\n'
               'TOKEN=token-value\npassword: password-value\nAPI_KEY=key-value\n'
               'https://user:url-value@example.invalid/path\nfixture test failed')
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            with self.subTest(provider=provider), patch.object(api, 'runs', return_value=[self.run_data()]), \
                    patch.object(api, 'get_run', return_value=self.run_data()), \
                    patch.object(api, 'jobs', return_value=[self.job_data()]), \
                    patch.object(api, 'job_log', return_value=log):
                failure = self.diagnosis.remote_evidence(api, self.sha, True)['matching_runs'][0]['failed_jobs'][0]
                self.assertEqual(len(failure['log_excerpt']), 12000)
                self.assertTrue(failure['log_truncated'])
                for secret in ('bearer-value', 'basic-value', 'token-value', 'password-value', 'key-value', 'url-value'):
                    self.assertNotIn(secret, failure['log_excerpt'])
                self.assertIn('fixture test failed', failure['log_excerpt'])

    def test_read_only_preserves_dirty_workflows_and_never_calls_repair(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            path = self.repo / api.workflow_directory / 'ci.yml'
            path.parent.mkdir(parents=True)
            path.write_text('task-owned uncommitted workflow\n', encoding='utf-8')
            before = self.git('status', '--porcelain')
            with self.subTest(provider=provider), patch.object(api, 'runs', return_value=[]), \
                    patch.object(self.diagnosis, 'for_repository', return_value=api), \
                    patch.object(self.diagnosis, 'workflow_repair', side_effect=AssertionError('unexpected repair')), \
                    patch.dict(os.environ, {'GEWUYOU_CI_REPORT_ARGV': ''}):
                code, report = self.call_main('--read-only')
                self.assertEqual(code, 0)
                self.assertNotIn('repair', report)
                self.assertEqual(path.read_text(), 'task-owned uncommitted workflow\n')
                self.assertEqual(self.git('status', '--porcelain'), before)

    def test_repair_strategy_is_opt_in_and_requires_member_policy(self):
        for provider in ('gitea', 'github'):
            api = self.api(provider)
            with self.subTest(provider=provider), patch.dict(os.environ, {'GEWUYOU_CI_REPORT_ARGV': ''}), \
                    patch.object(self.diagnosis, 'repair_current_checkout') as repair:
                self.assertEqual(self.diagnosis.workflow_repair(api, self.sha, False)['status'], 'not_applicable')
                repair.assert_not_called()
        api = self.api('gitea')
        for snapshot in (False, True):
            function = 'repair_snapshot' if snapshot else 'repair_current_checkout'
            with self.subTest(snapshot=snapshot), patch.dict(os.environ, {'GEWUYOU_CI_REPORT_ARGV': '["member-check"]'}), \
                    patch.object(self.diagnosis, function, return_value={'status': 'applied'}) as repair:
                self.assertEqual(self.diagnosis.workflow_repair(api, self.sha, snapshot)['status'], 'applied')
                repair.assert_called_once_with(self.sha)

    def test_guarded_repair_rejects_old_commits_and_dirty_workflows(self):
        self.diagnosis.WORKFLOW_DIRECTORY = '.gitea/workflows'
        path = self.repo / '.gitea/workflows/ci.yml'
        path.parent.mkdir(parents=True)
        path.write_text('uncommitted workflow\n', encoding='utf-8')
        for sha in ('different', self.sha):
            with self.subTest(sha=sha), patch.object(self.diagnosis, 'repair_workflow') as repair:
                result = self.diagnosis.repair_current_checkout(sha)
                self.assertEqual(result['status'], 'blocked')
                self.assertEqual(result['changed_files'], [])
                repair.assert_not_called()
                self.assertEqual(path.read_text(), 'uncommitted workflow\n')

    def test_registered_provider_reuses_cli_validation_and_diagnosis(self):
        sha = self.sha

        class FixtureProvider(hosting.Hosting):
            provider = 'fixture'
            public_hosts = ('fixture.example',)
            workflow_directory = 'ci/workflows'

            @staticmethod
            def default_api_url(remote, host):
                return 'https://' + host + '/api'

            def runs(self, requested_sha=None):
                return [{'id': 7, 'head_sha': sha}]

            def get_run(self, number):
                return {'id': number, 'head_sha': sha, 'status': 'completed', 'conclusion': 'failure'}

            def jobs(self, number):
                return [{'id': 8, 'name': 'fixture build', 'conclusion': 'failure'}]

            def job_log(self, run, job):
                return 'fixture compiler error'

        self.git('remote', 'add', 'origin', 'https://fixture.example/team/app.git')
        with patch.dict(hosting.PROVIDERS, {'fixture': FixtureProvider}), \
                patch.dict(os.environ, {'GEWUYOU_HOSTING': '{}', 'GEWUYOU_CI_REPORT_ARGV': ''}):
            workspace.validate_hosting({'provider': 'fixture'})
            code, report = self.call_main('--provider', 'fixture', '--read-only', '--logs')
            self.assertEqual(code, 0)
            self.assertEqual(self.diagnosis.WORKFLOW_DIRECTORY, 'ci/workflows')
            self.assertEqual(report['remote']['hosting']['provider'], 'fixture')
            self.assertEqual(report['remote']['matching_runs'][0]['failed_jobs'][0]['log_excerpt'], 'fixture compiler error')
            api = hosting.for_repository(self.repo)
            self.assertEqual(self.diagnosis.workflow_repair(api, sha, False)['status'], 'not_applicable')


if __name__=='__main__':
    unittest.main()
