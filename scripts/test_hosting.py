"""Hosting contract tests use only local fixtures and fake transports."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import hosting
import merge_pr
import task_state
import workspace


class SelectionTests(unittest.TestCase):
    def config(self, remote, **kwargs):
        with patch.object(hosting, 'command', return_value=remote), patch.dict(os.environ, {'GEWUYOU_HOSTING':'{}'}):
            return hosting.configuration(Path('/fixture'), **kwargs)

    def test_github_is_detected_without_contacting_a_platform(self):
        c = self.config('https://github.com/team/app.git')
        self.assertEqual((c['provider'], c['repository'], c['api_url']), ('github','team/app','https://api.github.com'))

    def test_unknown_host_does_not_fall_back_to_gitea(self):
        with self.assertRaisesRegex(hosting.Blocked, 'Unknown hosting'):
            self.config('https://other.example/team/app.git')

    def test_explicit_gitea_preserves_api_port_and_rejects_foreign_server(self):
        c = self.config('https://git.example:8443/team/app.git', provider='gitea')
        self.assertEqual(c['api_url'], 'https://git.example:8443/api/v1')
        mapped = self.config('https://git.example:8443/team/app.git', provider='gitea', api_url='https://api.example/api/v1')
        self.assertEqual(mapped['api_url'],'https://api.example/api/v1')

    def test_ssh_alias_uses_existing_local_resolution(self):
        resolved = subprocess.CompletedProcess([], 0, 'hostname github.com\nport 22\n', '')
        with patch.object(hosting.subprocess, 'run', return_value=resolved):
            self.assertEqual(self.config('git@work-github:team/app.git')['provider'], 'github')

    def test_ssh_gitea_requires_api_mapping(self):
        with patch.object(hosting.subprocess, 'run', side_effect=OSError):
            with self.assertRaisesRegex(hosting.Blocked, 'api_url'):
                self.config('git@git.example:team/app.git', provider='gitea')

    def test_credentials_and_local_remotes_are_not_forge_identities(self):
        for remote in ('https://token:secret@github.com/team/app', '/tmp/team/app.git'):
            with self.subTest(remote=remote), self.assertRaises(hosting.Blocked):
                self.config(remote, provider='github')

    def test_explicit_provider_cannot_override_adapter(self):
        with patch.dict(os.environ, {'GEWUYOU_HOSTING':'{"provider":"github"}'}):
            with self.assertRaisesRegex(hosting.Blocked, 'conflicts'):
                hosting.configuration(Path('/fixture'), provider='gitea')

    def test_api_cannot_route_a_github_origin_into_gitea(self):
        with self.assertRaises(hosting.Blocked):
            self.config('https://github.com/team/app', provider='gitea')

    def test_gitlab_detection_subgroups_and_gitea_github_subgroup_rejection(self):
        c = self.config('https://gitlab.com/org/sub/app.git')
        self.assertEqual((c['provider'], c['repository'], c['api_url']),
                         ('gitlab', 'org/sub/app', 'https://gitlab.com/api/v4'))
        self_hosted = self.config('git@gitlab.example:org/sub/app.git', provider='gitlab')
        self.assertEqual((self_hosted['provider'], self_hosted['repository'], self_hosted['api_url']),
                         ('gitlab', 'org/sub/app', 'https://gitlab.example/api/v4'))
        with self.assertRaises(hosting.Unsupported):
            self.config('https://gitlab.example/org/app.git', provider='gitlab', api_url='https://gitlab.example/api/v1')
        for bad_provider in ('github', 'gitea'):
            with self.subTest(provider=bad_provider), self.assertRaisesRegex(hosting.Blocked, 'path is invalid'):
                self.config('https://git.example/org/sub/app.git', provider=bad_provider)


def api_for(kind):
    if kind == 'gitlab':
        return hosting.GitLab(Path('/fixture'), dict(
            provider='gitlab', host='gitlab.example', repository='org/sub/app',
            api_url='https://gitlab.example/api/v4', origin='https://gitlab.example/org/sub/app.git',
        ))
    cls = hosting.Gitea if kind == 'gitea' else hosting.GitHub
    return cls(Path('/fixture'), dict(provider=kind, host='github.com' if kind=='github' else 'git.example',
        repository='team/app', api_url='https://api.github.com' if kind=='github' else 'https://git.example/api/v1',
        origin='https://github.com/team/app.git' if kind=='github' else 'https://git.example/team/app.git'))


class ProviderContractTests(unittest.TestCase):
    def test_pagination_obeys_server_caps_and_detects_repeated_pages(self):
        for kind in ('gitea','github'):
            api = api_for(kind)
            if kind == 'gitea':
                api._login = 'selected-server'
            with self.subTest(kind=kind), patch.object(api, 'request', side_effect=[[{'id':1}], [{'id':2}], []]):
                self.assertEqual(api.pages('/items'), [{'id':1},{'id':2}])
            with self.subTest(kind=kind), patch.object(api, 'request', return_value=[{'id':1}]):
                with self.assertRaisesRegex(hosting.Blocked, 'repeated'):
                    api.pages('/items')

    def test_transport_pins_host_and_does_not_put_payload_in_argv(self):
        for kind in ('gitea','github'):
            api = api_for(kind)
            if kind == 'gitea':
                api._login = 'selected-server'
            with self.subTest(kind=kind), patch.object(hosting, 'command', return_value=('{}',200) if kind=='gitea' else '{}') as run:
                api.create_pull({'title':'literal $() ` body', 'body':'actual\nnewlines'})
                argv = run.call_args.args[0]
                self.assertEqual(argv[0], 'tea' if kind=='gitea' else 'gh')
                self.assertNotIn('literal $() ` body', ' '.join(argv))
                self.assertEqual(json.loads(run.call_args.kwargs['input'])['body'], 'actual\nnewlines')
                if kind == 'github':
                    self.assertEqual(argv[argv.index('--hostname')+1], 'github.com')
                else:
                    self.assertTrue(argv[-1].startswith('https://git.example/api/v1/'))

    def test_repository_mismatch_and_missing_pr_identity_block(self):
        for kind in ('gitea','github'):
            api = api_for(kind)
            with self.subTest(kind=kind), patch.object(api, 'request', return_value={'full_name':'other/app','default_branch':'main'}):
                with self.assertRaises(hosting.Blocked): api.repository_info()
            with patch.object(api, 'request', return_value={}):
                with self.assertRaises(hosting.Blocked): api.get_pull(1)

    def test_github_native_merge_permission_is_normalized_and_fails_closed(self):
        api = api_for('github')
        for allowed in (True, False, None):
            repo = {'full_name':'team/app','default_branch':'main', 'allow_rebase_merge':True,
                    'allow_squash_merge':True}
            if allowed is not True:
                repo['allow_merge_commits'] = True  # A foreign field cannot override native denial/absence.
            if allowed is not None:
                repo['allow_merge_commit'] = allowed
            with self.subTest(allowed=allowed):
                with patch.object(api,'request',return_value=repo):
                    info = api.repository_info()
                self.assertIs(info['allow_merge_commits'],allowed)
                self.assertIs(info['allow_rebase'],True)
                if allowed is True:
                    self.assertEqual(api.merge_method(info),'merge')
                else:
                    with self.assertRaises(hosting.Blocked): api.merge_method(info)

    def test_github_audit_fetches_merged_details_not_list_inferences(self):
        api = api_for('github')
        with patch.object(api, 'pages', return_value=[{'number':3}]), patch.object(api, 'get_pull', return_value={'number':3,'merged':True}) as get:
            self.assertTrue(api.list_pulls()[0]['merged'])
            get.assert_called_once_with(3)
        with patch.object(api,'pages',return_value=[{'number':3,'head':{'ref':'active'}},
                                                   {'number':4,'head':{'ref':'unrelated'}}]), patch.object(api,'get_pull',return_value={'number':3}) as get:
            api.list_pulls({'active'})
            get.assert_called_once_with(3)

    def test_github_combines_statuses_and_app_bound_check_runs(self):
        api = api_for('github')
        def pages(path, key=None):
            if key:
                return [{'id':4,'name':'build','app':{'id':9},'status':'completed','conclusion':'failure'},
                        {'id':3,'name':'build','app':{'id':9},'status':'completed','conclusion':'success'},
                        {'id':5,'name':'build','app':{'id':10},'status':'completed','conclusion':'success'}]
            self.assertIn('/commits/head/statuses', path)
            return [{'id':2,'context':'legacy','state':'pending'}, {'id':1,'context':'legacy','state':'success'}]
        with patch.object(api,'pages',side_effect=pages):
            checks = api.checks('head')
        self.assertEqual(len(checks),3)
        self.assertEqual({(c['context'],c.get('app_id')):c['status'] for c in checks},
                         {('legacy',None):'pending', ('build',9):'failure', ('build',10):'success'})

    def test_github_review_latest_decision_replaces_old_request(self):
        api = api_for('github')
        with patch.object(api,'pages',return_value=[
                {'id':1,'user':{'id':7},'state':'CHANGES_REQUESTED'},
                {'id':2,'user':{'id':7},'state':'APPROVED'}]):
            self.assertEqual(api.reviews(1)[0]['state'],'APPROVED')
        with patch.object(api,'pages',return_value=[
                {'id':1,'user':{'id':7},'state':'CHANGES_REQUESTED'},
                {'id':2,'user':{'id':7},'state':'COMMENTED'}]):
            self.assertEqual(api.reviews(1)[0]['state'],'REQUEST_CHANGES')
        with patch.object(api,'request',return_value={'number':1,'requested_teams':[{'id':7}]}):
            self.assertEqual(api.get_pull(1)['requested_reviewers_teams'],[{'id':7}])

    def test_unknown_active_rule_blocks_merge(self):
        api = api_for('github')
        with patch.object(api,'request',return_value={'protected':False}), patch.object(api,'pages',return_value=[{'type':'future_rule'}]):
            with self.assertRaises(hosting.Unsupported): api.protections('main')

    def test_github_rule_normalization_preserves_required_app(self):
        api = api_for('github')
        rules = [{'type':'required_status_checks','parameters':{'required_status_checks':[{'context':'build','integration_id':9}]}}]
        with patch.object(api,'request',return_value={'protected':False}), patch.object(api,'pages',return_value=rules):
            self.assertEqual(api.protections('main')[0]['required_checks'],[('build',9)])

    def test_auto_merge_has_exact_head_one_readback_and_no_admin(self):
        api = api_for('github')
        value = {'repository':{'pullRequest':{'headRefOid':'head','merged':False,'autoMergeRequest':{'enabledAt':'now'},'mergeQueueEntry':None}}}
        with patch.object(hosting,'command',return_value='') as run, patch.object(api,'graphql',return_value=value) as read:
            self.assertEqual(api.auto_merge(3,'head','merge'),'enabled')
            argv = run.call_args.args[0]
            self.assertIn('--match-head-commit',argv)
            self.assertNotIn('--admin',argv)
            self.assertNotIn('--delete-branch',argv)
            self.assertEqual(read.call_count,1)
        value['repository']['pullRequest']['headRefOid']='other'
        with patch.object(hosting,'command',return_value=''), patch.object(api,'graphql',return_value=value):
            with self.assertRaises(hosting.Blocked): api.auto_merge(3,'head','merge')
        value['repository']['pullRequest']['headRefOid']='head'
        with patch.object(hosting,'command',side_effect=hosting.Blocked('write response lost')) as write, patch.object(api,'graphql',return_value=value) as read:
            self.assertEqual(api.auto_merge(3,'head','merge'),'enabled')
            self.assertEqual((write.call_count,read.call_count),(1,1))

    def test_gitea_unsupported_auto_merge_never_writes(self):
        api = api_for('gitea')
        with patch.object(api,'repository_info',return_value={'allow_auto_merge':False}), patch.object(api,'merge_pull') as merge:
            with self.assertRaises(hosting.Unsupported): api.auto_merge(1,'head','merge')
            merge.assert_not_called()

    def test_gitea_login_never_falls_back_to_another_server(self):
        api = api_for('gitea')
        values = [{'name':'foreign','url':'https://other.example'}, {'name':'selected','url':'https://git.example'}]
        with patch.object(hosting,'command',return_value=json.dumps(values)):
            self.assertEqual(api.login(),'selected')
        api = api_for('gitea')
        with patch.object(hosting,'command',return_value=json.dumps(values[:1])):
            with self.assertRaisesRegex(hosting.Blocked,'No unique Tea login'): api.login()

    def test_gitea_auto_merge_needs_scheduling_receipt_and_exact_head_readback(self):
        api = api_for('gitea')
        pr = {'number':1,'state':'open','head':{'sha':'head'},'merged':False}
        def scheduled(*args,**kwargs):
            api.last_status = 201
        with patch.object(api,'repository_info',return_value={}), patch.object(api,'get_pull',return_value=pr) as read, patch.object(api,'merge_pull',side_effect=scheduled) as write:
            self.assertEqual(api.auto_merge(1,'head','merge'),'enabled')
            self.assertEqual(read.call_count,2)
            self.assertEqual(write.call_count,1)
        api.last_status = None
        with patch.object(api,'repository_info',return_value={}), patch.object(api,'get_pull',return_value=pr), patch.object(api,'merge_pull'):
            with self.assertRaisesRegex(hosting.Blocked,'could not be verified'): api.auto_merge(1,'head','merge')

    def test_both_merge_transports_bind_exact_source(self):
        for kind in ('gitea','github','gitlab'):
            api = api_for(kind)
            with self.subTest(kind=kind), patch.object(api,'request',return_value={}) as write:
                api.merge_pull(1,'exact-head','merge')
                self.assertEqual(write.call_args.args[1], 'POST' if kind=='gitea' else 'PUT')
                payload = write.call_args.args[2]
                self.assertEqual(payload['head_commit_id' if kind=='gitea' else 'sha'], 'exact-head')
                self.assertNotIn('admin',payload)

    def test_gitlab_transport_mr_normalization_fork_guard_and_auto_merge(self):
        api = api_for('gitlab')
        with patch.object(hosting, 'command', return_value=json.dumps({'iid': 7, 'state': 'opened', 'source_project_id': 1, 'target_project_id': 1})) as run:
            created = api.create_pull({'title': 'literal $() ` body', 'body': 'desc\nline', 'head': 'feat/x', 'base': 'main'})
            argv = run.call_args.args[0]
            self.assertEqual(argv[:4], ['glab', 'api', '--hostname', 'gitlab.example'])
            self.assertFalse(argv[-1].startswith('/'))
            self.assertIn('org%2Fsub%2Fapp', argv[-1])
            self.assertEqual(json.loads(run.call_args.kwargs['input'])['description'], 'desc\nline')
            self.assertEqual(created['number'], 7)

        # Fork MR is rejected by same-repo matching in pulls().
        fork_mr = {'iid': 9, 'state': 'opened', 'source_branch': 'feat/x', 'target_branch': 'main',
                   'source_project_id': 99, 'target_project_id': 1}
        same_mr = {'iid': 10, 'state': 'opened', 'source_branch': 'feat/x', 'target_branch': 'main',
                   'source_project_id': 1, 'target_project_id': 1, 'diff_refs': {'head_sha': 'abc', 'start_sha': 'base'}}
        with patch.object(api, 'pages', return_value=[fork_mr, same_mr]):
            matched = api.pulls('feat/x')
        self.assertEqual([m['number'] for m in matched], [10])
        self.assertEqual(matched[0]['base']['sha'], 'base')

        # GitLab auto_merge pins exact head and reconciles once.
        open_mr = {**same_mr, 'auto_merge_enabled': False}
        enabled_mr = {**same_mr, 'auto_merge_enabled': True}
        with patch.object(api, 'request', side_effect=[open_mr, hosting.Blocked('lost write'), enabled_mr]) as req:
            self.assertEqual(api.auto_merge(10, 'abc', 'squash'), 'enabled')
            self.assertEqual(req.call_count, 3)
            merge_payload = req.call_args_list[1].args[2]
            self.assertEqual(merge_payload['sha'], 'abc')
            self.assertTrue(merge_payload['squash'])
            self.assertFalse(merge_payload['should_remove_source_branch'])

    def test_gitlab_readiness_evidence_blocks_on_conflicts_discussions_or_missing_approvals(self):
        api = api_for('gitlab')
        base_mr = {
            'iid': 3, 'state': 'opened', 'draft': False, 'has_conflicts': False,
            'blocking_discussions_resolved': True, 'detailed_merge_status': 'mergeable',
            'source_project_id': 1, 'target_project_id': 1, 'source_branch': 'feat/x', 'target_branch': 'main',
            'diff_refs': {'head_sha': 'head', 'start_sha': 'base'},
        }
        for label, mr_patch, approvals in [
            ('discussions', {'blocking_discussions_resolved': False}, {'approved': True, 'approvals_left': 0}),
            ('status', {'detailed_merge_status': 'not_approved'}, {'approved': True, 'approvals_left': 0}),
            ('approvals_left', {}, {'approved': False, 'approvals_left': 1}),
        ]:
            with self.subTest(label=label), patch.object(api, 'request', side_effect=[{**base_mr, **mr_patch}, approvals]):
                with self.assertRaises(hosting.Blocked):
                    api.readiness_evidence(3, 'head')

        with patch.object(api, 'request', side_effect=[base_mr, {'approved': True, 'approvals_left': 0}]):
            evidence = api.readiness_evidence(3, 'head')
            self.assertEqual(evidence['mr']['number'], 3)


class DeliveryContractTests(unittest.TestCase):
    def test_all_platforms_use_the_same_guarded_merge_and_proof_flow(self):
        for provider in ('gitea', 'github', 'gitlab'):
            with self.subTest(provider=provider):
                api = api_for(provider)
                repo_slug = api.repository
                pr = {'number':1,'state':'open','merged':False,'draft':False,'mergeable':True,
                      'head':{'ref':'feature/task','sha':'head','repo':{'full_name':repo_slug}},
                      'base':{'ref':'main','sha':'base','repo':{'full_name':repo_slug}},
                      'html_url':f'https://example.invalid/{repo_slug}/pulls/1','user':{'id':1}}
                gitlab_mr = {
                    'iid': 1, 'state': 'opened', 'draft': False, 'has_conflicts': False,
                    'blocking_discussions_resolved': True, 'detailed_merge_status': 'mergeable',
                    'source_project_id': 1, 'target_project_id': 1,
                    'source_branch': 'feature/task', 'target_branch': 'main',
                    'diff_refs': {'head_sha': 'head', 'start_sha': 'base'},
                    'web_url': f'https://example.invalid/{repo_slug}/-/merge_requests/1',
                    'author': {'id': 1, 'username': 'dev'},
                }
                writes = []
                def request(endpoint,method='GET',payload=None):
                    if method != 'GET':
                        writes.append((method,payload))
                        pr.update(state='closed',merged=True,merge_commit_sha='merged')
                        gitlab_mr.update(state='merged', merge_commit_sha='merged')
                        return {}
                    if provider == 'gitlab':
                        if '/merge_requests/1/approvals' in endpoint:
                            return {'approved': True, 'approvals_left': 0, 'approved_by': []}
                        if '/merge_requests/1' in endpoint:
                            return deepcopy(gitlab_mr)
                        if '/repository/branches/' in endpoint:
                            return {'commit': {'id': 'base'}}
                        return {'path_with_namespace': repo_slug, 'default_branch': 'main', 'merge_method': 'merge', 'squash_option': 'default_off'}
                    if '/pulls/' in endpoint: return deepcopy(pr)
                    if '/branches/' in endpoint: return {'commit':{'sha':'base'},'protected':False}
                    if endpoint.endswith('/branch_protections'): return []
                    # Use the native response field for each hosting platform.
                    permission = 'allow_merge_commit' if provider=='github' else 'allow_merge_commits'
                    return {'full_name':repo_slug,'default_branch':'main',permission:True}
                def pages(endpoint,key=None):
                    if provider == 'gitlab':
                        if '/commits/head/statuses' in endpoint:
                            return [{'id': 1, 'name': 'required', 'status': 'success'}]
                        return []
                    if '/statuses/' in endpoint:
                        return [{'id':1,'context':'required','status':'success'}]
                    if endpoint.endswith('/statuses'):
                        return [{'id':1,'context':'required','state':'success'}]
                    return []
                def local(argv,root):
                    if argv[1:3] == ['branch','--show-current']: return 'feature/task'
                    if argv[1:3] == ['rev-parse','HEAD']: return 'head'
                    if argv[1:3] == ['rev-parse','FETCH_HEAD']: return 'base'
                    return ''
                evidence={'repository':{'pullRequest':{'headRefOid':'head','mergeable':'MERGEABLE',
                                                       'mergeStateStatus':'CLEAN','reviewDecision':'APPROVED'}}}
                with patch.object(api,'request',side_effect=request), patch.object(api,'pages',side_effect=pages), \
                     patch.object(merge_pr,'command',side_effect=local), patch.object(merge_pr,'contains',return_value=True), \
                     patch.object(task_state,'current',return_value=(None,None)):
                    if provider=='github':
                        with patch.object(api,'graphql',return_value=evidence):
                            report=merge_pr.merge(Path('/fixture'),api,1,'main',['required'],True)
                    else:
                        report=merge_pr.merge(Path('/fixture'),api,1,'main',['required'],True)
                self.assertEqual(report['status'],'merged')
                self.assertEqual(report['hosting']['provider'],provider)
                self.assertEqual(report['head'],'head')
                self.assertEqual(len(writes),1)


class ManifestTests(unittest.TestCase):
    def test_optional_hosting_preserves_schema_one_and_rejects_unknown_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = root/'workspace.toml'
            base = '[workspace]\nschema=1\nid="fixture"\n[members.app]\nrole="app"\n'
            manifest.write_text(base)
            self.assertEqual(workspace.validate_manifest(root)['workspace']['schema'],1)
            manifest.write_text(base+'[members.app.hosting]\nprovider="github"\nmerge_method="merge"\nmerge_queue=true\n')
            parsed = workspace.validate_manifest(root)['members']['app']['hosting']
            self.assertEqual(parsed['provider'],'github')
            self.assertIs(parsed['merge_queue'], True)
            for config in ('provider="unknown"','provider="github"\nsecret="no"',
                           'provider="gitea"\nmerge_queue="yes"',
                           'provider="gitea"\napi_url="https://token:secret@git.example/api/v1"'):
                manifest.write_text(base+'[members.app.hosting]\n'+config+'\n')
                with self.subTest(config=config), self.assertRaises(ValueError):
                    workspace.validate_manifest(root)

    def test_local_api_mapping_does_not_rewrite_or_override_adapter_policy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, adapter = root/'repo', root/'adapter'
            repo.mkdir(); adapter.mkdir()
            subprocess.run(['git','init','-q',str(repo)],check=True)
            text = '[workspace]\nschema=1\nid="fixture"\n[members.app]\nrole="app"\n[members.app.hosting]\nprovider="gitea"\nmerge_method="merge"\n'
            (adapter/'workspace.toml').write_text(text)
            config = root/'targets.toml'
            base = ('default_workspace="fixture"\n[workspaces.fixture]\nadapter='+json.dumps(str(adapter))+
                    '\n[workspaces.fixture.members.app]\npath='+json.dumps(str(repo))+'\n')
            config.write_text(base+'[workspaces.fixture.members.app.hosting]\napi_url="https://api.example/api/v1"\n')
            ws = workspace.load_workspace(config_path=config)
            self.assertEqual(ws.data['members']['app']['hosting'],
                             {'provider':'gitea','merge_method':'merge','api_url':'https://api.example/api/v1'})
            self.assertEqual((adapter/'workspace.toml').read_text(),text)
            for override in ('provider="github"','merge_method="squash"','token="secret"'):
                config.write_text(base+'[workspaces.fixture.members.app.hosting]\n'+override+'\n')
                with self.subTest(override=override), self.assertRaises(ValueError):
                    workspace.load_workspace(config_path=config)


if __name__ == '__main__':
    unittest.main()
