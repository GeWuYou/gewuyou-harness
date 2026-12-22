import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uninstall_user_skills as uninstall
import workspace

class WorkspaceTests(unittest.TestCase):
    def test_hosting_context_reports_merge_queue_only_when_configured(self):
        member = type('Member', (), {'path': Path('/repo')})()
        base = {'provider': 'gitea', 'host': 'git.example', 'repository': 'team/app',
                'api_url': 'https://git.example/api', 'origin': 'x'}
        with patch('hosting.configuration', return_value={**base, 'merge_queue': True}):
            self.assertIs(workspace.hosting_context(member, {})['merge_queue'], True)
        with patch('hosting.configuration', return_value=base):
            self.assertNotIn('merge_queue', workspace.hosting_context(member, {}))
    def test_explicit_checkout_requires_registered_same_repository(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, worker, foreign = root / 'repo', root / 'worker', root / 'foreign'
            for path in (repo, foreign):
                subprocess.run(['git', 'init', '-q', str(path)], check=True)
                (path / 'AGENTS.md').write_text('instructions')
                subprocess.run(['git', '-C', str(path), 'add', '.'], check=True)
                subprocess.run(['git', '-C', str(path), '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                                'commit', '-qm', 'seed'], check=True)
            subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-q', '--detach', str(worker)], check=True)
            member = workspace.Member('fixture', 'app', 'app', repo)
            ws = workspace.Workspace('fixture', root / 'adapter', {'members': {'app': {'required_files': ['AGENTS.md']}}},
                                     {'app': member}, 'app')
            selected = workspace.select_checkout(ws, 'app', worker)
            self.assertEqual(selected.members['app'].path, worker)
            self.assertEqual(ws.members['app'].path, repo)
            with self.assertRaisesRegex(ValueError, 'registered worktree'):
                workspace.select_checkout(ws, 'app', foreign)
            (worker / 'AGENTS.md').unlink()
            with self.assertRaisesRegex(ValueError, 'missing'):
                workspace.select_checkout(ws, 'app', worker)

    def test_self_maintenance_requires_explicit_registered_harness_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, worker, foreign = root / 'harness', root / 'worker', root / 'foreign'
            for path in (repo, foreign):
                subprocess.run(['git', 'init', '-q', str(path)], check=True)
                (path / 'AGENTS.md').write_text('instructions')
                subprocess.run(['git', '-C', str(path), 'add', '.'], check=True)
                subprocess.run(['git', '-C', str(path), '-c', 'user.name=Test', '-c', 'user.email=test@example.com', 'commit', '-qm', 'seed'], check=True)
            subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-q', '--detach', str(worker)], check=True)
            with patch.object(workspace, 'ROOT', repo):
                self.assertEqual(workspace.resolve_harness_checkout(worker), worker)
                with self.assertRaises(ValueError): workspace.resolve_project(repo)
                with self.assertRaisesRegex(ValueError, 'explicit --harness'): workspace.resolve_project(worker)
                with self.assertRaises(ValueError): workspace.resolve_harness_checkout(foreign)
                with self.assertRaises(ValueError): workspace.resolve_harness_checkout(worker / 'AGENTS.md')

    def test_harness_context_clears_product_state_and_retains_only_its_own_hosting(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary)
            subprocess.run(['git', 'init', '-qb', 'main', str(repo)], check=True)
            subprocess.run(['git', '-C', str(repo), 'remote', 'add', 'origin', 'https://git.example/owner/harness.git'], check=True)
            subprocess.run(['git', '-C', str(repo), 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main'], check=True)
            polluted = {'PATH': os.environ['PATH'], 'GEWUYOU_TARGET_KIND': 'member', 'GEWUYOU_MARKER_PREFIX': 'product',
                        'GEWUYOU_POOL_BASE_REF': 'origin/product', 'GEWUYOU_DEFAULT_BASE_BRANCH': 'product',
                        'GEWUYOU_RUNTIME_CAPABILITIES': '{}', 'GEWUYOU_RUNTIME_CHECKOUT': 'foreign',
                        'GEWUYOU_HOSTING': '{"provider":"github","origin":"https://foreign.example/a/b"}',
                        'GEWUYOU_SHARED_LINKS': '[[".env",".env"]]', 'GEWUYOU_MAX_WORKTREE_SLOTS': '1',
                        'PREVIEW_TASK_ID': 'foreign'}
            with patch.object(workspace, 'ROOT', repo):
                env = workspace.harness_environment(repo, polluted)
                self.assertEqual(env['GEWUYOU_MARKER_PREFIX'], 'harness')
                self.assertEqual(env['GEWUYOU_DEFAULT_BASE_BRANCH'], 'main')
                self.assertEqual(env['GEWUYOU_POOL_BASE_REF'], 'origin/main')
                self.assertEqual(env['GEWUYOU_MAX_WORKTREE_SLOTS'], '8')
                self.assertEqual(env['GEWUYOU_SHARED_LINKS'], '[]')
                self.assertNotIn('GEWUYOU_RUNTIME_CAPABILITIES', env)
                self.assertNotIn('GEWUYOU_RUNTIME_CHECKOUT', env)
                self.assertNotIn('PREVIEW_TASK_ID', env)
                self.assertNotIn('provider', json.loads(env['GEWUYOU_HOSTING']))
                env['GEWUYOU_HOSTING'] = json.dumps({'provider': 'gitea', 'api_url': 'https://git.example/api/v1'})
                self.assertEqual(json.loads(workspace.harness_environment(repo, env)['GEWUYOU_HOSTING'])['provider'], 'gitea')
                env['GEWUYOU_HOSTING'] = json.dumps({'origin': 'https://foreign.example/a/b'})
                with self.assertRaisesRegex(ValueError, 'hosting identity changed'):
                    workspace.harness_environment(repo, env)
                subprocess.run(['git', '-C', str(repo), 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/heads/main'], check=True)
                with self.assertRaisesRegex(ValueError, 'origin remote'):
                    workspace.harness_environment(repo, polluted)

    def test_repo_identity_resolves_ssh_host_alias(self):
        resolved = subprocess.CompletedProcess(
            ['ssh', '-G', 'git-host'], 0, 'user git\nhostname 192.0.2.10\nport 2222\n', ''
        )
        with patch.object(workspace.subprocess, 'run', return_value=resolved) as run:
            self.assertEqual(
                workspace.repo_identity('git@git-host:team/example.git'),
                workspace.repo_identity('http://192.0.2.10:3001/team/example.git'),
            )
        run.assert_called_once_with(
            ['ssh', '-G', 'git-host'], capture_output=True, text=True, timeout=5,
        )

    def test_repo_identity_uses_literal_host_when_ssh_config_unavailable(self):
        with patch.object(workspace.subprocess, 'run', side_effect=OSError):
            self.assertEqual(
                workspace.repo_identity('git@unresolved-host:team/example.git'),
                'unresolved-host/team/example',
            )

    def test_explicit_project_and_harness_rejection(self):
        with self.assertRaises(ValueError): workspace.resolve_project(None)
        with self.assertRaises(ValueError): workspace.resolve_project(workspace.ROOT)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ValueError, 'not a Git checkout'):
                workspace.resolve_project(root)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            nested = root / 'nested'
            nested.mkdir()
            with self.assertRaisesRegex(ValueError, 'select the Git root'):
                workspace.resolve_project(nested)
            (root / 'Justfile').touch()
            (root / 'AGENTS.md').touch()
            self.assertEqual(workspace.resolve_project(root), root.resolve())
            (root / 'AGENTS.md').unlink()
            self.assertEqual(workspace.resolve_project(root), root.resolve())

    def test_workspace_manifest_resolves_independent_members(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            adapter = root / 'adapter'
            adapter.mkdir()
            (adapter / 'workspace.toml').write_text(
                '[workspace]\n' \
                'id = "fixture"\n' \
                'schema = 1\n' \
                'default_member = "service"\n' \
                'marker_prefix = "fixture"\n\n' \
                '[members.service]\n' \
                'role = "service"\n' \
                'required_files = ["AGENTS.md"]\n\n' \
                '[members.client]\n' \
                'role = "client"\n' \
                'required_files = ["AGENTS.md"]\n',
                encoding='utf-8',
            )
            subprocess.run(['git', 'init', '-q', str(adapter)], check=True)
            service = root / 'service'
            client = root / 'client'
            for checkout in (service, client):
                checkout.mkdir()
                subprocess.run(['git', 'init', '-q', str(checkout)], check=True)
                (checkout / 'AGENTS.md').touch()
            config = root / 'targets.toml'
            config.write_text(
                'default_workspace = "fixture"\n\n'
                '[workspaces.fixture]\n'
                f'adapter = "{adapter.as_posix()}"\n'
                'default_member = "service"\n\n'
                '[workspaces.fixture.members.service]\n'
                f'path = "{service.as_posix()}"\n\n'
                '[workspaces.fixture.members.client]\n'
                f'path = "{client.as_posix()}"\n',
                encoding='utf-8',
            )
            selected = workspace.load_workspace(config_path=config)
            self.assertEqual(selected.marker_prefix, 'fixture')
            self.assertEqual(workspace.member_for(selected).name, 'service')
            self.assertEqual(workspace.member_for(selected, 'client').role, 'client')

    def test_missing_and_malformed_configuration_are_distinguished(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / 'targets.toml'
            with self.assertRaisesRegex(ValueError, 'missing TOML configuration.*targets.toml.example'):
                workspace.load_workspace(config_path=config)
            config.write_text('default_workspace = "C:\\quiet"\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'invalid TOML configuration.*line 1'):
                workspace.load_workspace(config_path=config)

    def test_workspace_rejects_missing_member_and_harness_targets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / 'targets.toml'
            config.write_text(
                'default_workspace = "missing"\n'
                '[workspaces.missing]\n'
                'adapter = "."\n', encoding='utf-8'
            )
            with self.assertRaises(ValueError): workspace.load_workspace(config_path=config)

    def test_adapter_rejects_copied_project_knowledge(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            adapter = root / 'adapter'
            adapter.mkdir()
            (adapter / 'workspace.toml').write_text(
                '[workspace]\nid = "fixture"\nschema = 1\n\n'
                '[members.one]\nrole = "one"\nrequired_files = []\n',
                encoding='utf-8',
            )
            (adapter / 'AGENTS.md').touch()
            target = root / 'target'
            target.mkdir()
            subprocess.run(['git', 'init', '-q', str(adapter)], check=True)
            subprocess.run(['git', 'init', '-q', str(target)], check=True)
            (target / 'AGENTS.md').touch()
            config = root / 'targets.toml'
            config.write_text(
                'default_workspace = "fixture"\n'
                '[workspaces.fixture]\n'
                f'adapter = "{adapter.as_posix()}"\n'
                '[workspaces.fixture.members.one]\n'
                f'path = "{target.as_posix()}"\n',
                encoding='utf-8',
            )
            with self.assertRaisesRegex(ValueError, 'project knowledge'):
                workspace.load_workspace(config_path=config)
            (adapter / 'AGENTS.md').unlink()
            for vendor_file in ('CLAUDE.md', '.claude'):
                with self.subTest(vendor_file=vendor_file):
                    (adapter / vendor_file).touch()
                    with self.assertRaisesRegex(ValueError, 'project knowledge'):
                        workspace.load_workspace(config_path=config)
                    (adapter / vendor_file).unlink()

    def test_generic_example_adapter_contains_only_topology(self):
        manifest_path, manifest = workspace._manifest(
            workspace.ROOT / 'adapters' / 'gewuyou-example-adapter'
        )
        self.assertTrue(manifest_path.is_file())
        self.assertEqual(manifest['workspace']['schema'], 1)
        self.assertIn('service', manifest['members'])

    def test_uninstall_protects_local_edits_and_unrelated_skills(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'harness'
            skill = root / '.agents/skills/gewuyou-example'
            skill.mkdir(parents=True)
            target = Path(temp) / 'user'
            dest = target / skill.name
            dest.mkdir(parents=True)
            (dest / 'SKILL.md').write_text('original')
            (target / 'unrelated').mkdir()
            (target / '.gewuyou-harness-source.json').write_text(json.dumps({'posix': str(root)}))
            (target / '.gewuyou-harness-install.json').write_text(json.dumps({skill.name: uninstall.inventory(dest)}))
            with patch.object(uninstall, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(uninstall.uninstall(target), 1)
                (dest / 'SKILL.md').write_text('edited')
                with self.assertRaises(ValueError): uninstall.uninstall(target, True)
                self.assertTrue(dest.exists())
                (dest / 'SKILL.md').write_text('original')
                uninstall.uninstall(target, True)
                self.assertFalse(dest.exists())
                self.assertTrue((target / 'unrelated').exists())

    def test_old_owned_link_is_removed_without_touching_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'harness'
            skill = root / '.agents/skills/gewuyou-example'
            skill.mkdir(parents=True)
            target = Path(temp) / 'user'
            target.mkdir()
            dest = target / skill.name
            dest.symlink_to(root / 'skills' / skill.name)
            (target / '.gewuyou-harness-source.json').write_text(json.dumps({'posix': str(root)}))
            with patch.object(uninstall, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                uninstall.uninstall(target, True)
            self.assertFalse(dest.is_symlink())
            self.assertTrue(skill.exists())


class CentralAdapterDirectoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.ignore = (workspace.ROOT / '.gitignore').read_text(encoding='utf-8')
        self.enterContext(patch.dict(os.environ, {
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
            'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.com',
            'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.com',
        }))

    def git(self, root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True,
                                       stderr=subprocess.PIPE, timeout=15).strip()

    def fixture(self, name):
        directory = self.root / name
        primary = directory / 'harness'
        primary.mkdir(parents=True)
        self.git(directory, 'init', '-q', '--initial-branch=main', str(primary))
        (primary / '.gitignore').write_text(self.ignore, encoding='utf-8')
        self.git(primary, 'add', '.gitignore')
        self.git(primary, 'commit', '-qm', 'Fixture harness')
        member = directory / 'service'
        self.git(directory, 'init', '-q', str(member))
        self.git(member, 'remote', 'add', 'origin', 'https://git.example/team/service.git')
        (member / 'AGENTS.md').touch()
        adapter = primary / '.harness-adapter' / 'fixture'
        adapter.mkdir(parents=True)
        (adapter / 'workspace.toml').write_text(
            '[workspace]\nid = "fixture"\nschema = 1\n\n'
            '[members.service]\nrole = "service"\nrequired_files = ["AGENTS.md"]\n'
            'repository = "https://git.example/team/service.git"\n', encoding='utf-8')
        (adapter / 'README.md').write_text('Fixture workspace topology\n', encoding='utf-8')
        config = primary / '.local' / 'targets.toml'
        config.parent.mkdir()
        self.write_config(config, '../.harness-adapter/fixture', member)
        return primary, adapter, member, config

    def write_config(self, config, adapter, member):
        config.write_text(
            'default_workspace = "fixture"\n[workspaces.fixture]\n'
            f'adapter = {json.dumps(adapter)}\n'
            '[workspaces.fixture.members.service]\n'
            f'path = {json.dumps(member.as_posix())}\n', encoding='utf-8')

    def test_three_storage_modes_load_and_keep_parent_index_clean(self):
        manifests = []
        for mode in ('collection', 'independent', 'local'):
            with self.subTest(mode=mode):
                primary, adapter, member, config = self.fixture(mode)
                if mode != 'local':
                    git_root = adapter.parent if mode == 'collection' else adapter
                    self.git(git_root, 'init', '-q', '--initial-branch=main')
                    self.git(git_root, 'add', '.')
                    self.git(git_root, 'commit', '-qm', 'Fixture adapter')
                    tracked = self.git(git_root, 'ls-files').splitlines()
                    prefix = 'fixture/' if mode == 'collection' else ''
                    self.assertEqual(tracked, [prefix + 'README.md', prefix + 'workspace.toml'])
                    self.assertEqual(self.git(git_root, 'rev-list', '--count', 'HEAD'), '1')
                with patch.object(workspace, 'ROOT', primary):
                    selected = workspace.load_workspace('fixture', config_path=config)
                self.assertEqual(selected.adapter, adapter)
                self.assertEqual(workspace.member_for(selected).path, member)
                manifests.append(selected.data)
                self.assertEqual(self.git(primary, 'check-ignore', '.harness-adapter/fixture/workspace.toml'),
                                 '.harness-adapter/fixture/workspace.toml')
                self.git(primary, 'add', '-A')
                self.assertEqual(self.git(primary, 'diff', '--cached', '--name-only'), '')
        self.assertEqual(manifests[0], manifests[1])
        self.assertEqual(manifests[1], manifests[2])

    def test_evidence_upload_is_injected_only_when_declared(self):
        import harness
        primary, adapter, member, config = self.fixture('evidence')
        with patch.object(workspace, 'ROOT', primary):
            selected = workspace.load_workspace('fixture', config_path=config)
        self.assertNotIn('GEWUYOU_EVIDENCE_UPLOAD', harness.environment(selected, workspace.member_for(selected)))
        manifest = adapter / 'workspace.toml'
        manifest.write_text(manifest.read_text(encoding='utf-8') +
                            '\n[capabilities.evidence-upload]\nmember = "service"\neffect = "publish"\n'
                            'argv = ["tools/upload", "--json"]\n', encoding='utf-8')
        with patch.object(workspace, 'ROOT', primary):
            selected = workspace.load_workspace('fixture', config_path=config)
        env = harness.environment(selected, workspace.member_for(selected))
        self.assertEqual(json.loads(env['GEWUYOU_EVIDENCE_UPLOAD']),
                         {'argv': ['tools/upload', '--json'], 'cwd': str(member)})

    def test_collection_ignore_is_root_anchored(self):
        primary, adapter, _, _ = self.fixture('anchored')
        nested = primary / 'docs' / '.harness-adapter' / 'note.txt'
        nested.parent.mkdir(parents=True)
        nested.write_text('Fixture nested directory\n', encoding='utf-8')
        self.git(primary, 'add', '-A')
        self.assertEqual(self.git(primary, 'diff', '--cached', '--name-only'),
                         'docs/.harness-adapter/note.txt')
        self.assertTrue((adapter / 'workspace.toml').is_file())

    def test_external_path_and_identity_validation_remain_explicit(self):
        primary, adapter, member, config = self.fixture('external')
        external = primary.parent / 'external-adapter'
        adapter.rename(external)
        self.write_config(config, '../../external-adapter', member)
        with patch.object(workspace, 'ROOT', primary):
            selected = workspace.load_workspace('fixture', config_path=config)
            self.assertEqual(selected.adapter, external)
            self.git(member, 'remote', 'set-url', 'origin', 'https://git.example/team/other.git')
            with self.assertRaisesRegex(ValueError, 'repository identity mismatch'):
                workspace.load_workspace('fixture', config_path=config)
            self.git(member, 'remote', 'set-url', 'origin', 'https://git.example/team/service.git')
            manifest = external / 'workspace.toml'
            manifest.write_text(manifest.read_text().replace('id = "fixture"', 'id = "other"'),
                                encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'adapter id does not match'):
                workspace.load_workspace('fixture', config_path=config)

    def test_harness_worktree_shares_primary_targets_and_collection(self):
        primary, adapter, member, config = self.fixture('shared')
        worker = primary.parent / 'worker'
        self.git(primary, 'worktree', 'add', '-qb', 'task/fixture', str(worker))
        with patch.object(workspace, 'ROOT', worker), \
                patch.object(workspace, 'LOCAL_CONFIG', worker / '.local' / 'targets.toml'), \
                patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(config)}):
            selected = workspace.load_workspace('fixture')
        self.assertEqual(selected.adapter, adapter)
        self.assertEqual(workspace.member_for(selected).path, member)
        self.assertFalse((worker / '.harness-adapter').exists())
        self.assertFalse((worker / '.local').exists())

    def test_workspace_list_survives_broken_entry_and_empty_targets_and_unset_default(self):
        import harness
        primary, adapter, member, config = self.fixture('resilient')
        missing_member = primary.parent / 'missing-member'
        config.write_text(
            '[workspaces.broken]\n'
            f'adapter = {json.dumps(adapter.as_posix())}\n'
            '[workspaces.broken.members.service]\n'
            f'path = {json.dumps(missing_member.as_posix())}\n\n'
            '[workspaces.fixture]\n'
            f'adapter = {json.dumps(adapter.as_posix())}\n'
            '[workspaces.fixture.members.service]\n'
            f'path = {json.dumps(member.as_posix())}\n',
            encoding='utf-8',
        )
        with patch.object(workspace, 'ROOT', primary), \
                patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(config)}):
            os.environ.pop('GEWUYOU_WORKSPACE', None)
            with self.assertRaisesRegex(ValueError, 'no workspace selected'):
                workspace.load_workspace(config_path=config)
            buf = io.StringIO()
            with patch.object(harness.sys, 'argv', ['harness.py', 'workspace', 'list']), \
                    contextlib.redirect_stdout(buf):
                code = harness.main()
            self.assertEqual(code, 2)
            text = buf.getvalue()
            self.assertIn('"workspace": "broken"', text)
            self.assertIn('"status": "invalid"', text)
            self.assertIn('"workspace": "fixture"', text)
            self.assertIn('"checkout":', text)

        empty_cfg = primary / '.local' / 'empty.toml'
        empty_cfg.write_text('[workspaces]\n', encoding='utf-8')
        _, parsed = workspace.local_config(empty_cfg, allow_empty=True)
        self.assertEqual(parsed['workspaces'], {})
        with self.assertRaisesRegex(ValueError, 'must define workspaces'):
            workspace.local_config(empty_cfg)

    def test_reporting_enabled_defaults_true_and_allows_adapter_opt_out(self):
        import harness
        primary, adapter, _, config = self.fixture('reporting')
        manifest = adapter / 'workspace.toml'
        base_text = manifest.read_text(encoding='utf-8')
        with patch.object(workspace, 'ROOT', primary):
            selected = workspace.load_workspace('fixture', config_path=config)
        self.assertTrue(selected.reporting_enabled)
        self.assertEqual(workspace.instruction_context(selected)['reporting'], {'enabled': True})
        self.assertEqual(harness.environment(selected, workspace.member_for(selected))['GEWUYOU_REPORTING_ENABLED'], '1')

        manifest.write_text(base_text + '\n[reporting]\nenabled = false\n', encoding='utf-8')
        with patch.object(workspace, 'ROOT', primary):
            disabled = workspace.load_workspace('fixture', config_path=config)
        self.assertFalse(disabled.reporting_enabled)
        self.assertEqual(workspace.instruction_context(disabled)['reporting'], {'enabled': False})
        self.assertEqual(harness.environment(disabled, workspace.member_for(disabled))['GEWUYOU_REPORTING_ENABLED'], '0')

        for invalid, pattern in (
            ('\n[reporting]\nenabled = "false"\n', 'reporting.enabled must be a boolean'),
            ('\n[reporting]\nenabled = 0\n', 'reporting.enabled must be a boolean'),
            ('\n[reporting]\nformat = "html"\n', 'invalid or unknown fields in reporting'),
        ):
            with self.subTest(invalid=invalid):
                manifest.write_text(base_text + invalid, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, pattern):
                    workspace.validate_manifest(adapter)

    def test_validate_manifest_accepts_optional_runtime_bind_and_enforces_contract(self):
        _, adapter, _, _ = self.fixture('runtime-bind')
        manifest = adapter / 'workspace.toml'
        base = manifest.read_text(encoding='utf-8')
        valid_runtime = (
            '\n[members.other]\nrole = "other"\n'
            '[capabilities.rt-status]\nmember = "service"\nargv = ["rt", "status"]\neffect = "check"\n'
            '[capabilities.rt-destroy]\nmember = "service"\nargv = ["rt", "destroy"]\neffect = "service"\n'
            '[capabilities.rt-bind]\nmember = "service"\nargv = ["rt", "bind"]\neffect = "service"\n'
            '[worktree.runtime]\nstatus = "rt-status"\ndestroy = "rt-destroy"\nbind = "rt-bind"\n'
        )
        manifest.write_text(base + valid_runtime, encoding='utf-8')
        self.assertEqual(workspace.validate_manifest(adapter)['worktree']['runtime']['bind'], 'rt-bind')

        for override, pattern in (
            ('effect = "check"', 'effect mismatch'),
            ('cwd = "sub"', 'root capability'),
            ('member = "other"', 'one member'),
        ):
            with self.subTest(override=override):
                bad = valid_runtime.replace(
                    '[capabilities.rt-bind]\nmember = "service"\nargv = ["rt", "bind"]\neffect = "service"\n',
                    f'[capabilities.rt-bind]\nmember = "service"\nargv = ["rt", "bind"]\neffect = "service"\n{override}\n',
                )
                if override.startswith('member =') or override.startswith('effect ='):
                    bad = valid_runtime.replace(
                        '[capabilities.rt-bind]\nmember = "service"\nargv = ["rt", "bind"]\neffect = "service"\n',
                        f'[capabilities.rt-bind]\nargv = ["rt", "bind"]\n'
                        f'member = {"\"other\"" if override.startswith("member") else "\"service\""}\n'
                        f'effect = {"\"check\"" if override.startswith("effect") else "\"service\""}\n',
                    )
                manifest.write_text(base + bad, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, pattern):
                    workspace.validate_manifest(adapter)
