"""Sandboxed unit tests for targets_toml, workspace add/default, adapter status, and workspace bootstrap."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import targets_toml as tt
import workspace as ws_mod
import workspace_bootstrap as wb
import workspace_onboarding as wo

GIT_ENV = {
    'GIT_CONFIG_NOSYSTEM': '1',
    'GIT_CONFIG_GLOBAL': os.devnull,
    'GIT_AUTHOR_NAME': 'Test User',
    'GIT_AUTHOR_EMAIL': 'test@example.invalid',
    'GIT_COMMITTER_NAME': 'Test User',
    'GIT_COMMITTER_EMAIL': 'test@example.invalid',
}


def _git(path: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.check_output(
        ['git', '-C', str(path), *args],
        text=True, stderr=subprocess.PIPE, env=env,
    ).strip()


def _init_repo(path: Path, *, branch: str = 'main', remote: str | None = None, files: dict[str, str] | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, 'init', '-q', '-b', branch)
    for rel, content in (files or {'README.md': '# fixture\n'}).items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'seed')
    if remote:
        _git(path, 'remote', 'add', 'origin', remote)
    return path


def _init_bare_remote(root: Path, name: str, files: dict[str, str] | None = None) -> Path:
    bare = root / f'{name}.git'
    seed = root / f'{name}-seed'
    bare.mkdir(parents=True, exist_ok=True)
    _git(bare, 'init', '--bare', '-q', '-b', 'main')
    _init_repo(seed, branch='main', remote=bare.as_posix(), files=files or {'AGENTS.md': 'rules\n', 'Justfile': 'check:\n\techo ok\n'})
    _git(seed, 'push', '-q', 'origin', 'main')
    return bare


class TargetsTomlTests(unittest.TestCase):
    def test_set_and_clear_default_preserves_comments(self):
        original = (
            '# Header comment\n'
            'default_workspace = "alpha"\n\n'
            '[workspaces.alpha]\n'
            'adapter = "../.harness-adapter/alpha"\n\n'
            '# Beta comment\n'
            '[workspaces.beta]\n'
            'adapter = "../.harness-adapter/beta"\n'
        )
        switched = tt.set_default_workspace_in_toml(original, 'beta')
        self.assertIn('# Header comment', switched)
        self.assertIn('# Beta comment', switched)
        self.assertEqual(tomllib.loads(switched)['default_workspace'], 'beta')

        cleared = tt.set_default_workspace_in_toml(switched, None)
        self.assertIn('# Beta comment', cleared)
        self.assertNotIn('default_workspace', tomllib.loads(cleared))

        with self.assertRaises(tt.TargetsTomlError):
            tt.set_default_workspace_in_toml(original, 'missing')

    def test_upsert_into_empty_and_existing_preserves_comments_and_roundtrips(self):
        spec_a = {'adapter': '../.harness-adapter/alpha', 'members': {'app': {'path': '/tmp/alpha'}}}
        first = tt.upsert_workspace_in_toml('', 'alpha', spec_a, set_default=True)
        self.assertEqual(tomllib.loads(first), {'default_workspace': 'alpha', 'workspaces': {'alpha': spec_a}})

        commented = '# keep me\n' + first
        spec_b = {'adapter': '../.harness-adapter/beta', 'members': {'api': {'path': '/tmp/beta'}}}
        second = tt.upsert_workspace_in_toml(commented, 'beta', spec_b)
        self.assertIn('# keep me', second)
        self.assertEqual(tomllib.loads(second)['workspaces']['beta'], spec_b)

        with self.assertRaises(tt.TargetsTomlError):
            tt.upsert_workspace_in_toml(second, 'beta', spec_b, replace=False)

        replaced = tt.upsert_workspace_in_toml(
            second, 'beta', {**spec_b, 'default_member': 'api'}, replace=True,
        )
        self.assertEqual(tomllib.loads(replaced)['workspaces']['beta']['default_member'], 'api')

        # Inline workspaces = {} triggers canonical fallback safely.
        fallback = tt.upsert_workspace_in_toml('workspaces = {}\n', 'alpha', spec_a)
        self.assertEqual(tomllib.loads(fallback)['workspaces']['alpha'], spec_a)

    def test_dump_manifest_toml_roundtrips_schema_one(self):
        manifest = {
            'workspace': {'id': 'demo', 'schema': 1, 'default_member': 'app', 'marker_prefix': 'demo', 'default_base_branch': 'main'},
            'members': {'app': {'role': 'primary', 'required_files': ['AGENTS.md'], 'hosting': {'provider': 'gitlab'}}},
            'capabilities': {'check': {'member': 'app', 'argv': ['just', 'check'], 'effect': 'check'}},
        }
        text = tt.dump_manifest_toml(manifest)
        self.assertEqual(tomllib.loads(text), manifest)


class WorkspaceOnboardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.harness = _init_repo(self.root / 'harness', files={'AGENTS.md': 'harness\n'})
        self.local_dir = self.harness / '.local'
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self.config = self.local_dir / 'targets.toml'

    def test_workspace_default_query_set_and_clear(self):
        self.config.write_text(
            'default_workspace = "alpha"\n'
            '[workspaces.alpha]\nadapter = "a"\n'
            '[workspaces.beta]\nadapter = "b"\n',
            encoding='utf-8',
        )
        info = wo.workspace_default(config_path=self.config, harness_root=self.harness)
        self.assertEqual(info['default_workspace'], 'alpha')
        self.assertEqual(info['workspaces'], ['alpha', 'beta'])

        updated = wo.workspace_default('beta', config_path=self.config, harness_root=self.harness)
        self.assertEqual((updated['previous'], updated['default_workspace']), ('alpha', 'beta'))

        cleared = wo.workspace_default(clear=True, config_path=self.config, harness_root=self.harness)
        self.assertIsNone(cleared['default_workspace'])
        self.assertNotIn('default_workspace', tomllib.loads(self.config.read_text(encoding='utf-8')))

        with self.assertRaises(wo.WorkspaceOnboardingError):
            wo.workspace_default('beta', clear=True, config_path=self.config, harness_root=self.harness)
        with self.assertRaises(wo.WorkspaceOnboardingError):
            wo.workspace_default('unknown', config_path=self.config, harness_root=self.harness)

    def test_workspace_add_sniffs_entrypoints_hosting_writes_adapter_syncs_claude_and_runs_doctor(self):
        repo = _init_repo(
            self.root / 'demo-app',
            branch='main',
            remote='https://github.com/team/demo-app.git',
            files={
                'AGENTS.md': 'repo rules\n',
                'Justfile': 'check:\n\techo check\ntest:\n\techo test\n',
                'package.json': json.dumps({'scripts': {'lint': 'eslint .', 'build': 'tsc'}}),
                'pnpm-lock.yaml': 'lockfileVersion: 9\n',
                'pyproject.toml': '[tool.ruff]\nline-length = 100\n',
            },
        )
        dry = wo.workspace_add(
            'demo', [str(repo)], set_default=True, dry_run=True,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(dry['status'], 'planned')
        self.assertFalse((self.harness / '.harness-adapter/demo/workspace.toml').exists())
        self.assertFalse(self.config.exists())
        self.assertIn('check', dry['capabilities'])
        self.assertIn('lint', dry['capabilities'])

        added = wo.workspace_add(
            'demo', [str(repo)], set_default=True, claude_setup=True,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(added['status'], 'added')
        self.assertEqual(added['members'][0]['hosting']['provider'], 'github')
        self.assertEqual(added['members'][0]['base_branch'], 'main')
        self.assertEqual(added['claude_setup']['status'], 'updated')
        self.assertTrue((self.harness / '.harness-adapter/demo/workspace.toml').is_file())
        self.assertTrue((self.harness / '.harness-adapter/demo/README.md').is_file())

        manifest = ws_mod.validate_manifest(self.harness / '.harness-adapter/demo')
        self.assertEqual(manifest['capabilities']['check']['argv'], ['just', 'check'])
        self.assertEqual(manifest['capabilities']['lint']['argv'], ['pnpm', 'run', 'lint'])
        self.assertEqual(manifest['capabilities']['build']['argv'], ['pnpm', 'run', 'build'])

        settings = json.loads((self.harness / '.claude/settings.local.json').read_text(encoding='utf-8'))
        self.assertIn(repo.as_posix(), settings['permissions']['additionalDirectories'])

        # Duplicate add fails closed.
        with self.assertRaisesRegex(wo.WorkspaceOnboardingError, 'already exists'):
            wo.workspace_add('demo', [str(repo)], config_path=self.config, harness_root=self.harness)

    def test_workspace_add_multi_repo_gitlab_and_linked_worktree_rejection(self):
        api = _init_repo(
            self.root / 'svc-api',
            branch='dev',
            remote='https://gitlab.com/org/sub/svc-api.git',
            files={'AGENTS.md': 'api\n', 'go.mod': 'module example.invalid/api\n'},
        )
        web = _init_repo(
            self.root / 'svc-web',
            branch='dev',
            remote='https://gitlab.com/org/sub/svc-web.git',
            files={'AGENTS.md': 'web\n', 'Cargo.toml': '[package]\nname = "web"\n'},
        )
        wt = self.root / 'svc-api-wt'
        _git(api, 'worktree', 'add', '-q', '-b', 'feat/x', str(wt))
        with self.assertRaisesRegex(wo.WorkspaceOnboardingError, 'linked worktree'):
            wo.workspace_add('bad', [str(wt)], claude_setup=False, config_path=self.config, harness_root=self.harness)

        added = wo.workspace_add(
            'suite', [f'api={api}', f'web={web}'], claude_setup=False,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(added['status'], 'added')
        self.assertEqual(sorted(m['name'] for m in added['members']), ['api', 'web'])
        self.assertEqual(added['members'][0]['hosting']['provider'], 'gitlab')
        self.assertIn('api-test', added['capabilities'])
        self.assertIn('web-test', added['capabilities'])

    def test_workspace_add_clones_remote_url_and_supports_existing_adapter(self):
        bare = _init_bare_remote(self.root, 'remote-app')
        remote_url = 'file://' + bare.as_posix()
        clone_parent = self.root / 'clones'

        dry = wo.workspace_add(
            'remote-ws', [remote_url], clone_dir=clone_parent, claude_setup=False, dry_run=True,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(dry['status'], 'planned')
        self.assertEqual(len(dry['clones']), 1)
        self.assertFalse((clone_parent / 'remote-app').exists())

        added = wo.workspace_add(
            'remote-ws', [remote_url], clone_dir=clone_parent, claude_setup=False,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(added['status'], 'added')
        self.assertTrue((clone_parent / 'remote-app/.git').exists())
        self.assertIn('check', added['capabilities'])

        # Reuse existing adapter for a fresh targets.toml.
        other_cfg = self.root / 'other-targets.toml'
        reused = wo.workspace_add(
            'remote-ws', [str(clone_parent / 'remote-app')], use_existing_adapter=True,
            claude_setup=False, config_path=other_cfg, harness_root=self.harness,
        )
        self.assertTrue(reused['use_existing_adapter'])
        self.assertEqual(tomllib.loads(other_cfg.read_text(encoding='utf-8'))['workspaces']['remote-ws']['default_member'], 'remote-app')


class AdapterStatusAndBootstrapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.harness = _init_repo(self.root / 'harness', files={'AGENTS.md': 'harness\n'})
        (self.harness / '.agents/skills').mkdir(parents=True, exist_ok=True)
        self.local_dir = self.harness / '.local'
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self.config = self.local_dir / 'targets.toml'
        self.collection = self.harness / '.harness-adapter'

    def _write_adapter(self, ws_id: str, repo_url: str, *, valid: bool = True) -> Path:
        adir = self.collection / ws_id
        adir.mkdir(parents=True, exist_ok=True)
        if valid:
            (adir / 'workspace.toml').write_text(
                f'[workspace]\nid = "{ws_id}"\nschema = 1\ndefault_member = "app"\n\n'
                f'[members.app]\nrole = "app"\nrequired_files = ["AGENTS.md"]\nrepository = "{repo_url}"\n',
                encoding='utf-8',
            )
            (adir / 'README.md').write_text(f'# {ws_id}\n', encoding='utf-8')
        else:
            (adir / 'workspace.toml').write_text('[workspace]\nschema = 99\n', encoding='utf-8')
        return adir

    def test_adapter_status_reports_collection_git_unregistered_and_broken(self):
        absent = wb.adapter_status(self.harness, self.config)
        self.assertEqual(absent['mode'], 'absent')

        self._write_adapter('alpha', 'https://github.com/team/alpha.git')
        self._write_adapter('broken', 'https://github.com/team/broken.git', valid=False)
        _git(self.collection, 'init', '-q', '-b', 'main')
        _git(self.collection, 'add', '.')
        _git(self.collection, 'commit', '-qm', 'init adapters')
        (self.collection / 'alpha/notes.tmp').write_text('untracked\n', encoding='utf-8')

        report = wb.adapter_status(self.harness, self.config)
        self.assertEqual(report['mode'], 'collection-git')
        self.assertEqual(report['status'], 'invalid')
        self.assertTrue(report['dirty'])
        self.assertEqual(report['git']['untracked_count'], 1)
        self.assertEqual(report['unregistered_adapters'], ['alpha'])
        self.assertEqual([b['name'] for b in report['broken_adapters']], ['broken'])

    def test_bootstrap_binds_existing_clones_missing_and_supports_dry_run_and_interactive(self):
        bare_a = _init_bare_remote(self.root, 'alpha')
        bare_b = _init_bare_remote(self.root, 'beta')
        projects = self.root / 'projects'
        projects.mkdir()
        # alpha already exists locally, beta needs cloning.
        existing_a = projects / 'alpha'
        subprocess.run(['git', 'clone', '-q', 'file://' + bare_a.as_posix(), str(existing_a)], check=True)

        self._write_adapter('alpha', 'file://' + bare_a.as_posix())
        self._write_adapter('beta', 'file://' + bare_b.as_posix())

        dry = wb.bootstrap_workspaces(
            projects_dir=projects, apply=False, config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(dry['status'], 'planned')
        actions = {w['workspace']: w['members'][0]['action'] for w in dry['workspaces']}
        self.assertEqual(actions, {'alpha': 'bind_existing', 'beta': 'clone'})
        self.assertFalse((projects / 'beta').exists())
        self.assertFalse(self.config.exists())

        # --no-clone binds alpha only and skips beta cleanly.
        no_clone = wb.bootstrap_workspaces(
            projects_dir=projects, no_clone=True, apply=True, client_setup=False,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(no_clone['status'], 'applied')
        self.assertEqual(no_clone['bound_workspaces'], ['alpha'])
        self.assertFalse((projects / 'beta').exists())

        # Full --apply keeps alpha, clones beta, sets default, updates Claude settings, runs doctor.
        applied = wb.bootstrap_workspaces(
            projects_dir=projects, default_workspace='beta', apply=True, client_setup=True,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(applied['status'], 'applied')
        self.assertTrue((projects / 'beta/.git').exists())
        self.assertEqual(tomllib.loads(self.config.read_text(encoding='utf-8'))['default_workspace'], 'beta')
        self.assertEqual(applied['client_setup']['claude']['status'], 'updated')
        self.assertEqual(applied['doctors']['beta']['status'], 'ready')

    def test_bootstrap_detects_destination_conflict_and_interactive_skips(self):
        bare = _init_bare_remote(self.root, 'gamma')
        projects = self.root / 'projects'
        conflict_dir = _init_repo(projects / 'gamma', remote='https://github.com/other/wrong.git')
        self._write_adapter('gamma', 'file://' + bare.as_posix())

        blocked = wb.bootstrap_workspaces(
            projects_dir=projects, apply=True, client_setup=False,
            config_path=self.config, harness_root=self.harness,
        )
        self.assertEqual(blocked['status'], 'blocked')
        self.assertEqual(blocked['blockers'][0]['code'], 'TARGET_EXISTS_CONFLICT')
        self.assertTrue(conflict_dir.is_dir())

        # Interactive mode can skip the workspace cleanly.
        answers = iter(['n'])
        interactive_plan = wb.bootstrap_workspaces(
            projects_dir=projects, interactive=True, apply=False,
            config_path=self.config, harness_root=self.harness,
            input_fn=lambda _: next(answers),
        )
        self.assertEqual(interactive_plan['status'], 'planned')
        self.assertEqual(interactive_plan['workspaces'], [])


if __name__ == '__main__':
    unittest.main()
