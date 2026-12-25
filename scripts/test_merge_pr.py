import copy
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import merge_pr
import task_state
from publication import Blocked
from hosting import Gitea


class Remote(Gitea):
    config = dict(provider="gitea", host="example.invalid", repository="owner/repo", api_url="https://example.invalid/api/v1", origin="https://example.invalid/owner/repo.git")
    prefix = '/repos/owner/repo'
    repository = 'owner/repo'

    def __init__(self):
        self.pr = {'number': 1, 'state': 'open', 'draft': False, 'mergeable': True, 'merged': False,
                   'head': {'sha': 'head', 'ref': 'feature/task', 'repo': {'full_name': self.repository}},
                   'base': {'sha': 'base', 'ref': 'test', 'repo': {'full_name': self.repository}},
                   'user': {'id': 1}, 'html_url': 'https://example.invalid/pulls/1'}
        self.statuses = [{'id': 1, 'context': 'acceptance', 'status': 'success'}]
        self.review_items = []
        self.protection_items = []
        self.writes = []

    def request(self, endpoint, method='GET', payload=None):
        if method != 'GET':
            self.writes.append(payload)
            self.pr.update(merged=True, state='closed', merge_commit_sha='merged')
            return None
        if '/pulls/' in endpoint:
            return copy.deepcopy(self.pr)
        if '/branches/' in endpoint:
            return {'commit': {'id': 'base'}}
        if endpoint.endswith('/branch_protections'):
            return self.protection_items
        return {'default_branch':'test', 'full_name':self.repository, 'default_merge_style': 'squash', 'allow_squash_merge': True}

    def pages(self, endpoint):
        if '/statuses/' in endpoint:
            return self.statuses
        if '/reviews' in endpoint:
            return self.review_items
        return self.protection_items


def local(argv, root):
    if argv[1:3] == ['rev-parse', 'FETCH_HEAD']:
        return 'base'
    if argv[1:3] == ['rev-parse', 'HEAD']:
        return 'head'
    if argv[1] == 'branch':
        return 'feature/task'
    return ''


class WatchProbeTests(unittest.TestCase):
    def probe(self, failure=('merge-queue:failed',), **pr):
        api = Remote()
        api.pr.update(pr)
        result = merge_pr.watch_probe(api, 1, 'test', failure)
        self.assertEqual(result['target'], {'repository': 'owner/repo', 'number': 1, 'base': 'test'})
        self.assertEqual(api.writes, [])
        return result['status'], result['reason']

    def test_open_queued_pr_is_pending_even_after_queue_updates_head(self):
        self.assertEqual(self.probe(head={'sha': 'queue-merge-commit', 'ref': 'feature/task'}), ('pending', 'open'))

    def test_terminal_states(self):
        self.assertEqual(self.probe(merged=True, state='closed'), ('completed', 'merged'))
        self.assertEqual(self.probe(state='closed'), ('cancelled', 'closed_without_merge'))
        self.assertEqual(self.probe(base={'ref': 'main'}), ('superseded', 'base_changed'))
        self.assertEqual(self.probe(mergeable=False), ('failed', 'conflict'))

    def test_failure_label_marks_ejection_only_when_configured(self):
        labelled = {'labels': [{'name': 'merge-queue:failed'}, {'name': 'feature'}]}
        self.assertEqual(self.probe(**labelled), ('failed', 'label:merge-queue:failed'))
        self.assertEqual(self.probe(failure=(), **labelled), ('pending', 'open'))


class WaitMergeQueueTests(unittest.TestCase):
    def setUp(self):
        self.api = Remote()
        self.api.config = {**self.api.config, 'merge_queue': True}

    def test_requires_merge_queue_config(self):
        self.api.config = {**self.api.config, 'merge_queue': False}
        with self.assertRaisesRegex(Blocked, 'merge_queue'):
            merge_pr.wait_merge_queue(self.api, 1, 'main')

    def test_missing_cli_returns_watch_probe_fallback(self):
        with patch.object(merge_pr.shutil, 'which', return_value=None):
            result = merge_pr.wait_merge_queue(self.api, 7, 'main', timeout_sec=300)
        self.assertEqual(result['status'], 'fallback')
        self.assertEqual(result['reason'], 'cli_unavailable')
        self.assertEqual(result['fallback'], 'watch-probe')

    def test_completed_failed_timeout_and_error_exit_codes(self):
        merged_json = '{"state":"MERGED","pr_number":7,"merge_commit":"abc"}'
        ejected_json = ('{"state":"EJECTED","failure_reason":"ci_failed",'
                        '"diagnostics":{"summary":"unit test failed"},'
                        '"failed_jobs":[{"name":"test"}]}')
        cases = [
            (0, merged_json, '', 'completed', 'merged'),
            (2, ejected_json, '', 'failed', 'ci_failed'),
            (124, '{"state":"PENDING"}', '', 'timeout', 'timeout'),
            (1, '', 'unauthorized', 'fallback', 'cli_error_1'),
        ]
        for code, stdout, stderr, expected_status, expected_reason in cases:
            with self.subTest(code=code), \
                    patch.object(merge_pr.shutil, 'which', return_value='/usr/bin/mergerail'), \
                    patch.object(merge_pr.subprocess, 'run',
                                 return_value=subprocess.CompletedProcess([], code, stdout, stderr)) as run:
                result = merge_pr.wait_merge_queue(self.api, 7, 'main', timeout_sec=600)
            run.assert_called_once_with(
                ['/usr/bin/mergerail', 'queues', 'wait', 'owner/repo', '7', '--timeout', '600s', '--json'],
                capture_output=True, text=True, timeout=630,
            )
            self.assertEqual(result['status'], expected_status)
            self.assertEqual(result['reason'], expected_reason)
            if code == 2:
                self.assertEqual(result['diagnostics'], {'summary': 'unit test failed'})
                self.assertEqual(result['failed_jobs'], [{'name': 'test'}])
            if code == 1:
                self.assertEqual(result['fallback'], 'watch-probe')
                self.assertIn('unauthorized', result['error'])

    def test_main_wait_merge_queue_exit_codes(self):
        import contextlib, io, json
        for status, expected_exit in [('completed', 0), ('failed', 2), ('timeout', 124), ('fallback', 1)]:
            stdout = io.StringIO()
            with self.subTest(status=status), \
                    patch.object(merge_pr, 'resolve_project', return_value=Path('/fixture')), \
                    patch.object(merge_pr, 'configure_arguments'), \
                    patch.object(merge_pr, 'for_repository', return_value=self.api), \
                    patch.object(merge_pr, 'wait_merge_queue', return_value={'status': status, 'reason': status}), \
                    patch('sys.argv', ['merge_pr.py', '7', '--base', 'main', '--wait-merge-queue', '--timeout', '120']), \
                    contextlib.redirect_stdout(stdout):
                self.assertEqual(merge_pr.main(), expected_exit)
            self.assertEqual(json.loads(stdout.getvalue())['status'], status)


class MergedProofCommandTests(unittest.TestCase):
    def output(self, lease):
        import contextlib, io, json
        stdout = io.StringIO()
        with patch.object(merge_pr, 'resolve_project', return_value=Path('/fixture')), \
                patch.object(merge_pr, 'configure_arguments'), patch.object(merge_pr, 'for_repository'), \
                patch.object(merge_pr, 'merged_proof', return_value={'status': 'merged'}), \
                patch.object(task_state, 'current', return_value=lease), \
                patch('sys.argv', ['merge_pr.py', '7', '--base', 'main', '--merged-proof']), \
                contextlib.redirect_stdout(stdout):
            self.assertEqual(merge_pr.main(), 0)
        return json.loads(stdout.getvalue())

    def test_merged_proof_names_the_release_command_for_pooled_tasks_only(self):
        self.assertIn('recover 3 --execute', self.output(('3', {'branch': 'feature/task'}))['next_command'])
        self.assertNotIn('next_command', self.output((None, None)))


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.api = Remote()
        self.patch = patch.object(merge_pr, 'command', side_effect=local)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        task_patch=patch.object(task_state,'current',return_value=(None,None))
        task_patch.start()
        self.addCleanup(task_patch.stop)
        self.contains = patch.object(merge_pr, 'contains', return_value=True).start()
        self.addCleanup(patch.stopall)

    def run_merge(self, execute=False, contexts=('acceptance',)):
        return merge_pr.merge(Path('/fixture'), self.api, 1, 'test', contexts, execute)

    def test_preflight_never_writes(self):
        self.assertEqual(self.run_merge()['status'], 'ready')
        self.assertEqual(self.api.writes, [])

    def test_queue_namespace_is_used_for_binding_checks(self):
        with patch.object(task_state, 'current', return_value=(None, None)) as current:
            merge_pr.readiness(Path('/fixture'), self.api, 1, 'test', ('acceptance',), namespace='harness')
        current.assert_called_with(Path('/fixture'), namespace='harness')

    def test_merge_reads_back_actual_state_without_force_or_branch_deletion(self):
        self.assertEqual(self.run_merge(True)['status'], 'merged')
        self.assertEqual(self.api.writes[0]['head_commit_id'], 'head')
        for key in ('force_merge', 'delete_branch_after_merge', 'merge_when_checks_succeed'):
            self.assertIs(self.api.writes[0][key], False)

    def test_empty_expected_checks_never_pass(self):
        with self.assertRaisesRegex(Blocked, 'empty inventory'):
            self.run_merge(contexts=())

    def test_missing_skipped_pending_and_failed_checks_block(self):
        for status in ('pending', 'failure', 'skipped', 'error'):
            with self.subTest(status=status):
                self.api.statuses[0]['status'] = status
                with self.assertRaises(Blocked):
                    self.run_merge(True)
        self.api.statuses = []
        with self.assertRaises(Blocked):
            self.run_merge(True)
        self.assertEqual(self.api.writes, [])

    def test_newer_failed_result_does_not_reuse_old_success(self):
        self.api.statuses.append({'id': 2, 'context': 'acceptance', 'status': 'failure'})
        with self.assertRaises(Blocked):
            self.run_merge(True)

    def test_unresolved_or_missing_review_blocks(self):
        self.api.review_items = [{'state': 'REQUEST_CHANGES'}]
        with self.assertRaises(Blocked):
            self.run_merge(True)
        self.api.review_items = []
        self.api.protection_items = [{'rule_name': 'test', 'required_approvals': 1}]
        with self.assertRaises(Blocked):
            self.run_merge(True)

    def test_source_and_base_changes_block(self):
        for field, value in [('sha', 'new'), ('ref', 'other')]:
            original = self.api.pr['head'][field]
            self.api.pr['head'][field] = value
            with self.assertRaises(Blocked):
                self.run_merge(True)
            self.api.pr['head'][field] = original
        self.api.pr['base']['sha'] = 'changed'
        with self.assertRaises(Blocked):
            self.run_merge(True)

    def test_query_error_is_not_permission_to_merge(self):
        with patch.object(self.api, 'pages', side_effect=Blocked('remote unavailable')):
            with self.assertRaises(Blocked):
                self.run_merge(True)
        self.assertEqual(self.api.writes, [])

    def test_uncertain_write_reconciles_once(self):
        original = self.api.request
        def uncertain(endpoint, method='GET', payload=None):
            result = original(endpoint, method, payload)
            if method == 'POST':
                raise Blocked('connection lost after write')
            return result
        with patch.object(self.api, 'request', side_effect=uncertain):
            self.assertEqual(self.run_merge(True)['status'], 'merged')
        self.assertEqual(len(self.api.writes), 1)

    def test_closed_without_merge_is_not_release_proof(self):
        self.api.pr['state'] = 'closed'
        with self.assertRaises(Blocked):
            merge_pr.merged_proof(Path('/fixture'), self.api, 1, 'test')

    def test_api_target_must_equal_fetched_origin(self):
        self.api.pr.update(merged=True,state='closed',merge_commit_sha='merged')
        original = local
        def moved(argv,root):
            return 'different-server-target' if argv[1:3] == ['rev-parse','FETCH_HEAD'] else original(argv,root)
        with patch.object(merge_pr,'command',side_effect=moved):
            with self.assertRaisesRegex(Blocked,'differs from fetched origin'):
                merge_pr.merged_proof(Path('/fixture'),self.api,1,'test')

    def test_deleted_source_uses_retained_ref_and_exact_label(self):
        self.api.pr.update(merged=True,state='closed',merge_commit_sha='merged')
        self.api.pr['head'].update(ref='refs/pull/1/head',label='feature/task')
        self.assertEqual(merge_pr.merged_proof(Path('/fixture'),self.api,1,'test')['branch'],'feature/task')
        for field,value in [('label','another-task'),('ref','refs/pull/2/head'),('sha','different')]:
            original=self.api.pr['head'][field]
            self.api.pr['head'][field]=value
            with self.assertRaises(Blocked):
                merge_pr.merged_proof(Path('/fixture'),self.api,1,'test')
            self.api.pr['head'][field]=original

    def test_deleted_open_source_is_not_accepted(self):
        self.api.pr['head'].update(ref='refs/pull/1/head',label='feature/task')
        with self.assertRaises(Blocked):
            self.run_merge(True)

    def test_head_behind_base_names_the_required_integration(self):
        self.contains.return_value = False
        with self.assertRaisesRegex(Blocked, 'PR head head does not contain the current test head base; merge test '
                                             'into the PR branch without force-pushing'):
            self.run_merge(True)
        self.contains.assert_called_with(Path('/fixture'), 'base', 'head')
        self.assertEqual(self.api.writes, [])

    def test_merge_commit_outside_fetched_base_is_not_release_proof(self):
        self.api.pr.update(merged=True, state='closed', merge_commit_sha='merged')
        self.contains.return_value = False
        with self.assertRaisesRegex(Blocked, 'Merge commit merged is not contained in fetched test'):
            merge_pr.merged_proof(Path('/fixture'), self.api, 1, 'test')

    def test_contains_separates_a_negative_answer_from_git_failure(self):
        patch.stopall()
        for code, expected in [(0, True), (1, False)]:
            with self.subTest(code=code), patch.object(merge_pr.subprocess, 'run',
                                                       return_value=subprocess.CompletedProcess([], code, '', '')):
                self.assertIs(merge_pr.contains(Path('/fixture'), 'base', 'head'), expected)
        with patch.object(merge_pr.subprocess, 'run', return_value=subprocess.CompletedProcess([], 128, '', 'bad')):
            with self.assertRaisesRegex(Blocked, 'git exit 128.*fetch the base branch and the PR head'):
                merge_pr.contains(Path('/fixture'), 'base', 'head')

    def test_task_hold_blocks_remote_merge(self):
        with patch.object(task_state,'current',return_value=('1',{'hold':'required device operation'})):
            with self.assertRaisesRegex(Blocked,'handoff'):
                self.run_merge(True)
        self.assertEqual(self.api.writes,[])

    def test_readiness_calls_provider_readiness_evidence_for_gitlab(self):
        from hosting import GitLab
        gl = GitLab(Path('/fixture'), dict(
            provider='gitlab', host='gitlab.example', repository='owner/repo',
            api_url='https://gitlab.example/api/v4', origin='https://gitlab.example/owner/repo.git',
        ))
        mr = {
            'iid': 1, 'state': 'opened', 'draft': False, 'has_conflicts': False,
            'blocking_discussions_resolved': True, 'detailed_merge_status': 'mergeable',
            'source_project_id': 1, 'target_project_id': 1,
            'source_branch': 'feature/task', 'target_branch': 'test',
            'diff_refs': {'head_sha': 'head', 'start_sha': 'base'},
            'web_url': 'https://gitlab.example/owner/repo/-/merge_requests/1',
            'author': {'id': 1, 'username': 'dev'},
        }
        def req(endpoint, method='GET', payload=None):
            if '/merge_requests/1/approvals' in endpoint:
                return {'approved': False, 'approvals_left': 1, 'approved_by': []}
            if '/merge_requests/1' in endpoint:
                return copy.deepcopy(mr)
            if '/repository/branches/' in endpoint:
                return {'commit': {'id': 'base'}}
            return {'path_with_namespace': 'owner/repo', 'default_branch': 'test', 'merge_method': 'merge'}

        def pg(endpoint, key=None):
            if '/commits/head/statuses' in endpoint:
                return [{'id': 1, 'name': 'acceptance', 'status': 'success'}]
            return []

        with patch.object(gl, 'request', side_effect=req), patch.object(gl, 'pages', side_effect=pg):
            with self.assertRaisesRegex(Blocked, 'required approvals'):
                merge_pr.readiness(Path('/fixture'), gl, 1, 'test', ('acceptance',))

    def test_merge_queue_blocks_direct_merge_unless_bypassed_or_already_merged(self):
        self.api.config = {**self.api.config, 'merge_queue': True}
        with self.assertRaisesRegex(Blocked, 'managed by a merge queue'):
            self.run_merge(True)
        self.assertEqual(self.api.writes, [])

        # Explicit bypass allows emergency direct merge.
        report = merge_pr.merge(Path('/fixture'), self.api, 1, 'test', ('acceptance',), True, bypass_merge_queue=True)
        self.assertEqual(report['status'], 'merged')
        self.assertEqual(len(self.api.writes), 1)

        # Already-merged PR still releases cleanly without bypass flag.
        self.api.writes = []
        report2 = merge_pr.merge(Path('/fixture'), self.api, 1, 'test', ('acceptance',), True)
        self.assertEqual(report2['status'], 'merged')
        self.assertEqual(self.api.writes, [])

    def test_merge_respects_repo_default_delete_branch_after_merge(self):
        orig_request = self.api.request
        def request_with_delete(endpoint, method='GET', payload=None):
            res = orig_request(endpoint, method, payload)
            if method == 'GET' and isinstance(res, dict) and 'default_merge_style' in res:
                res['default_delete_branch_after_merge'] = True
            return res
        with patch.object(self.api, 'request', side_effect=request_with_delete):
            report = self.run_merge(True)
        self.assertEqual(report['status'], 'merged')
        self.assertIs(self.api.writes[0]['delete_branch_after_merge'], True)


if __name__ == '__main__':
    unittest.main()
