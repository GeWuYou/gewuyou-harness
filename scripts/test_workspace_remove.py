"""Sandboxed unit tests for safe workspace offboarding (`scripts/workspace_remove.py`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import workspace
import workspace_remove as wr


GIT_ENV = {
    'GIT_CONFIG_NOSYSTEM': '1',
    'GIT_CONFIG_GLOBAL': os.devnull,
    'GIT_AUTHOR_NAME': 'Test',
    'GIT_AUTHOR_EMAIL': 'test@example.com',
    'GIT_COMMITTER_NAME': 'Test',
    'GIT_COMMITTER_EMAIL': 'test@example.com',
}


class TomlEditTests(unittest.TestCase):
    def test_scattered_subtables_and_comments_are_removed_cleanly(self):
        original = (
            '# Top comment\n'
            'default_workspace = "alpha"\n\n'
            '[workspaces.alpha]\n'
            'adapter = "../.harness-adapter/alpha"\n'
            '[workspaces.alpha.members.app]\n'
            'path = "/tmp/alpha"\n\n'
            '# Keep beta intact\n'
            '[workspaces.beta]\n'
            'adapter = "../.harness-adapter/beta"\n'
            '[workspaces.beta.members.service]\n'
            'path = "/tmp/beta"\n\n'
            '[workspaces.alpha.worktree]\n'
            'max_slots = 8\n\n'
            '[workspaces.alpha.members.app.hosting]\n'
            'provider = "gitea"\n'
            'api_url = "https://git.example/api/v1"\n'
        )
        updated = wr.remove_workspace_from_toml(original, 'alpha')
        parsed = tomllib.loads(updated)
        self.assertNotIn('default_workspace', parsed)
        self.assertEqual(list(parsed['workspaces']), ['beta'])
        self.assertIn('# Top comment', updated)
        self.assertIn('# Keep beta intact', updated)
        self.assertNotIn('workspaces.alpha', updated)

    def test_reassign_default_and_remove_last_workspace(self):
        text = (
            'default_workspace = "alpha"\n\n'
            '[workspaces.alpha]\n'
            'adapter = "../.harness-adapter/alpha"\n\n'
            '[workspaces.beta]\n'
            'adapter = "../.harness-adapter/beta"\n'
        )
        switched = wr.remove_workspace_from_toml(text, 'alpha', new_default='beta')
        parsed = tomllib.loads(switched)
        self.assertEqual(parsed['default_workspace'], 'beta')
        self.assertEqual(list(parsed['workspaces']), ['beta'])

        empty = wr.remove_workspace_from_toml(switched, 'beta')
        parsed_empty = tomllib.loads(empty)
        self.assertEqual(parsed_empty, {'workspaces': {}})

    def test_inline_table_fallback_preserves_roundtrip_correctness(self):
        text = (
            'default_workspace = "alpha"\n'
            '[workspaces]\n'
            'alpha = { adapter = "../.harness-adapter/alpha", members = { app = { path = "/tmp/a" } } }\n'
            'beta = { adapter = "../.harness-adapter/beta", members = { app = { path = "/tmp/b" } } }\n'
        )
        updated = wr.remove_workspace_from_toml(text, 'alpha')
        parsed = tomllib.loads(updated)
        self.assertEqual(list(parsed['workspaces']), ['beta'])
        self.assertEqual(parsed['workspaces']['beta']['members']['app']['path'], '/tmp/b')


class WorkspaceRemoveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.enterContext(patch.dict(os.environ, GIT_ENV))
        self.harness = self.root / 'harness'
        self.harness.mkdir()
        self.git(self.harness, 'init', '-q', '--initial-branch=main')
        (self.harness / 'README.md').write_text('harness\n', encoding='utf-8')
        self.git(self.harness, 'add', '.')
        self.git(self.harness, 'commit', '-qm', 'seed harness')
        self.local_dir = self.harness / '.local'
        self.local_dir.mkdir()
        self.config = self.local_dir / 'targets.toml'

    def git(self, repo: Path, *args: str) -> str:
        return subprocess.check_output(
            ['git', '-C', str(repo), *args], text=True, stderr=subprocess.PIPE, timeout=20,
        ).strip()

    def make_repo(self, name: str, *, with_remote: bool = True) -> tuple[Path, Path | None]:
        repo = self.root / name
        repo.mkdir(parents=True)
        self.git(repo, 'init', '-q', '--initial-branch=main')
        (repo / 'AGENTS.md').write_text('repo rules\n', encoding='utf-8')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'initial')
        remote = None
        if with_remote:
            remote = self.root / f'{name}.git'
            self.git(self.root, 'init', '-q', '--bare', str(remote))
            self.git(repo, 'remote', 'add', 'origin', str(remote))
            self.git(repo, 'push', '-q', '-u', 'origin', 'main')
        return repo, remote

    def make_adapter(self, ws_name: str, member_name: str = 'app', *,
                     parent: Path | None = None, extra_toml: str = '') -> Path:
        base = parent if parent is not None else (self.harness / '.harness-adapter' / ws_name)
        base.mkdir(parents=True, exist_ok=True)
        (base / 'workspace.toml').write_text(
            f'[workspace]\nid = "{ws_name}"\nschema = 1\nmarker_prefix = "{ws_name}"\n\n'
            f'[members.{member_name}]\nrole = "application"\nrequired_files = ["AGENTS.md"]\n'
            + extra_toml,
            encoding='utf-8',
        )
        (base / 'README.md').write_text(f'# {ws_name}\n', encoding='utf-8')
        return base

    def write_targets(self, entries: dict[str, tuple[Path, dict[str, Path]]], default_ws: str | None = None):
        lines = []
        if default_ws is not None:
            lines.append(f'default_workspace = {json.dumps(default_ws)}')
        for ws_name, (adapter, members) in entries.items():
            lines.append(f'\n[workspaces.{ws_name}]')
            lines.append(f'adapter = {json.dumps(adapter.as_posix())}')
            for m_name, m_path in members.items():
                lines.append(f'[workspaces.{ws_name}.members.{m_name}]')
                lines.append(f'path = {json.dumps(m_path.as_posix())}')
        self.config.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def write_claude_settings(self, dirs: list[str]):
        path = self.harness / '.claude/settings.local.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            'permissions': {'additionalDirectories': dirs},
        }, indent=2) + '\n', encoding='utf-8')
        return path

    def call_remove(self, ws_name: str, **kwargs) -> dict:
        return wr.remove_workspace(
            ws_name,
            config_path=self.config,
            local_dir=self.local_dir,
            harness_root=self.harness,
            **kwargs,
        )

    def test_dry_run_makes_no_changes_and_reports_sizes(self):
        repo, _ = self.make_repo('alpha-repo')
        adapter = self.make_adapter('alpha')
        self.write_targets({'alpha': (adapter, {'app': repo})}, default_ws='alpha')
        editor = self.local_dir / 'alpha.code-workspace'
        editor.write_text('{}\n', encoding='utf-8')
        claude = self.write_claude_settings(['/kept', repo.as_posix(), adapter.as_posix()])

        report = self.call_remove('alpha', execute=False, delete_checkouts=True, delete_adapter=True)
        self.assertEqual(report['status'], 'planned')
        self.assertGreater(report['total_bytes'], 0)
        self.assertEqual(report['default_workspace'], {'before': 'alpha', 'after': None})
        self.assertEqual(set(report['actions']['claude_prune']), {repo.as_posix(), adapter.as_posix()})
        self.assertTrue(repo.is_dir())
        self.assertTrue(adapter.is_dir())
        self.assertTrue(editor.is_file())
        self.assertIn('alpha', tomllib.loads(self.config.read_text(encoding='utf-8'))['workspaces'])
        self.assertEqual(len(json.loads(claude.read_text(encoding='utf-8'))['permissions']['additionalDirectories']), 3)

    def test_broken_already_deleted_workspace_unbinds_cleanly(self):
        missing_repo = self.root / 'gone-repo'
        missing_adapter = self.harness / '.harness-adapter' / 'gone'
        keep_repo, _ = self.make_repo('keep-repo')
        keep_adapter = self.make_adapter('keep')
        self.write_targets({
            'gone': (missing_adapter, {'app': missing_repo}),
            'keep': (keep_adapter, {'app': keep_repo}),
        }, default_ws='gone')
        editor = self.local_dir / 'gone.code-workspace'
        editor.write_text('{}\n', encoding='utf-8')
        claude = self.write_claude_settings([
            '/kept', missing_repo.as_posix(), missing_adapter.as_posix(),
            keep_repo.as_posix(), keep_adapter.as_posix(),
        ])

        report = self.call_remove('gone', execute=True, default_workspace='keep')
        self.assertEqual(report['status'], 'applied')
        parsed = tomllib.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual(parsed['default_workspace'], 'keep')
        self.assertEqual(list(parsed['workspaces']), ['keep'])
        self.assertFalse(editor.exists())
        remaining_dirs = json.loads(claude.read_text(encoding='utf-8'))['permissions']['additionalDirectories']
        self.assertEqual(remaining_dirs, ['/kept', keep_repo.as_posix(), keep_adapter.as_posix()])

    def test_worktree_mapped_member_resolves_primary_and_preserves_symlink_target(self):
        repo, _ = self.make_repo('wt-repo')
        (repo / '.gitignore').write_text('.env\n.worktrees/\n', encoding='utf-8')
        self.git(repo, 'add', '.gitignore')
        self.git(repo, 'commit', '-qm', 'ignore shared env')
        self.git(repo, 'push', '-q', 'origin', 'main')
        pool_wt = repo / '.worktrees' / '01'
        pool_wt.parent.mkdir()
        self.git(repo, 'worktree', 'add', '-q', '-b', 'pool/01', str(pool_wt))
        outside_secret = self.root / 'outside-shared.env'
        outside_secret.write_text('KEEP_ME=1\n', encoding='utf-8')
        (pool_wt / '.env').symlink_to(outside_secret)
        adapter = self.make_adapter('wtproj')
        self.write_targets({'wtproj': (adapter, {'app': pool_wt})}, default_ws='wtproj')
        claude = self.write_claude_settings([pool_wt.as_posix(), repo.as_posix(), adapter.as_posix()])

        report = self.call_remove('wtproj', execute=True, delete_checkouts=True)
        self.assertEqual(report['status'], 'applied')
        self.assertFalse(repo.exists())
        self.assertFalse(pool_wt.exists())
        self.assertTrue(outside_secret.is_file())
        self.assertEqual(outside_secret.read_text(encoding='utf-8'), 'KEEP_ME=1\n')
        self.assertEqual(json.loads(claude.read_text(encoding='utf-8'))['permissions']['additionalDirectories'], [])
        self.assertEqual(tomllib.loads(self.config.read_text(encoding='utf-8')), {'workspaces': {}})

    def test_git_data_loss_guards_and_discard_override(self):
        # Dirty file
        repo, _ = self.make_repo('dirty-repo')
        adapter = self.make_adapter('dirty')
        self.write_targets({'dirty': (adapter, {'app': repo})})
        (repo / 'untracked.txt').write_text('wip\n', encoding='utf-8')
        blocked = self.call_remove('dirty', execute=True, delete_checkouts=True)
        self.assertEqual(blocked['status'], 'blocked')
        self.assertTrue(any(b['code'] == 'GIT_DATA_AT_RISK' for b in blocked['blockers']))
        self.assertTrue(repo.is_dir())
        (repo / 'untracked.txt').unlink()

        # Stash
        (repo / 'AGENTS.md').write_text('changed\n', encoding='utf-8')
        self.git(repo, 'stash', 'push', '-qm', 'saved')
        blocked_stash = self.call_remove('dirty', execute=False, delete_checkouts=True)
        self.assertEqual(blocked_stash['status'], 'blocked')
        self.git(repo, 'stash', 'drop', '-q')

        # Unpushed branch
        self.git(repo, 'checkout', '-qb', 'feature/local-only')
        (repo / 'new.txt').write_text('unpushed\n', encoding='utf-8')
        self.git(repo, 'add', 'new.txt')
        self.git(repo, 'commit', '-qm', 'unpushed commit')
        blocked_unpushed = self.call_remove('dirty', execute=False, delete_checkouts=True)
        self.assertEqual(blocked_unpushed['status'], 'blocked')
        self.assertIn('feature/local-only', json.dumps(blocked_unpushed['blockers']))

        # Active lease
        lease_file = repo / '.git' / 'dirty-worktree-manager-leases.json'
        lease_file.write_text(json.dumps({
            'version': 2,
            'leases': {'1': {'lease_id': 'a' * 32, 'branch': 'feature/local-only', 'checkout': str(repo)}},
        }), encoding='utf-8')
        blocked_lease = self.call_remove('dirty', execute=False, delete_checkouts=True)
        codes = {b['code'] for b in blocked_lease['blockers']}
        self.assertIn('ACTIVE_LEASES', codes)
        self.assertIn('GIT_DATA_AT_RISK', codes)

        # Explicit --discard-git-state overrides soft git/lease blockers
        applied = self.call_remove('dirty', execute=True, delete_checkouts=True, discard_git_state=True)
        self.assertEqual(applied['status'], 'applied')
        self.assertFalse(repo.exists())

    def test_no_remote_local_only_repo_blocks_until_discard(self):
        repo, _ = self.make_repo('localonly-repo', with_remote=False)
        adapter = self.make_adapter('localonly')
        self.write_targets({'localonly': (adapter, {'app': repo})})

        blocked = self.call_remove('localonly', execute=True, delete_checkouts=True)
        self.assertEqual(blocked['status'], 'blocked')
        self.assertTrue(any(b['code'] == 'GIT_DATA_AT_RISK' and 'no origin remote' in b['message']
                            for b in blocked['blockers']))
        self.assertTrue(repo.is_dir())

        applied = self.call_remove('localonly', execute=True, delete_checkouts=True, discard_git_state=True)
        self.assertEqual(applied['status'], 'applied')
        self.assertFalse(repo.exists())

    def test_hard_blockers_shared_repo_shared_adapter_external_worktree_and_external_adapter(self):
        repo, _ = self.make_repo('shared-repo')
        ext_wt = self.root / 'external-wt'
        self.git(repo, 'worktree', 'add', '-q', '--detach', str(ext_wt))
        ext_adapter = self.root / 'external-adapter'
        self.make_adapter('ws1', parent=ext_adapter)
        self.write_targets({
            'ws1': (ext_adapter, {'app': repo}),
            'ws2': (ext_adapter, {'app': repo}),
        })

        blocked = self.call_remove(
            'ws1', execute=True, delete_checkouts=True, delete_adapter=True, discard_git_state=True,
        )
        self.assertEqual(blocked['status'], 'blocked')
        codes = {b['code'] for b in blocked['blockers']}
        self.assertIn('SHARED_REPOSITORY', codes)
        self.assertIn('EXTERNAL_WORKTREES', codes)
        self.assertIn('SHARED_ADAPTER', codes)
        self.assertIn('EXTERNAL_ADAPTER', codes)
        self.assertTrue(all(b['hard'] for b in blocked['blockers']))
        self.assertTrue(repo.is_dir())
        self.assertTrue(ext_adapter.is_dir())

    def test_runtime_destroy_aborts_on_failure_and_succeeds_on_clean_destroy(self):
        repo, _ = self.make_repo('rt-repo')
        pool_wt = repo / '.worktrees' / '01'
        pool_wt.parent.mkdir()
        self.git(repo, 'worktree', 'add', '-q', '-b', 'pool/01', str(pool_wt))

        state_file = self.root / 'runtime-state.json'
        state_file.write_text(json.dumps({'status': 'running', 'fail_destroy': True}), encoding='utf-8')
        rt_script = self.root / 'fake_runtime.py'
        rt_script.write_text(
            'import json, os, sys\n'
            'from pathlib import Path\n'
            'state_path = Path(sys.argv[1])\n'
            'action = sys.argv[2]\n'
            'state = json.loads(state_path.read_text())\n'
            'task = os.environ["PREVIEW_TASK_ID"]\n'
            'checkout = os.getcwd()\n'
            'if action == "status":\n'
            '    print(json.dumps({"schema": 1, "checkout": checkout, "task": task, "instance": "inst-1", "status": state["status"]}))\n'
            'elif "--dry-run" in sys.argv:\n'
            '    print(json.dumps({"schema": 1, "checkout": checkout, "task": task, "instance": "inst-1", "status": "planned"}))\n'
            'elif state.get("fail_destroy"):\n'
            '    sys.stderr.write("simulated destroy failure\\n")\n'
            '    sys.exit(1)\n'
            'else:\n'
            '    state["status"] = "destroyed"\n'
            '    state_path.write_text(json.dumps(state))\n'
            '    print(json.dumps({"schema": 1, "checkout": checkout, "task": task, "instance": "inst-1", "status": "destroyed"}))\n',
            encoding='utf-8',
        )
        extra = (
            '\n[capabilities.rt-status]\nmember = "app"\neffect = "check"\n'
            f'argv = [{json.dumps(sys.executable)}, {json.dumps(str(rt_script))}, {json.dumps(str(state_file))}, "status"]\n'
            '[capabilities.rt-destroy]\nmember = "app"\neffect = "service"\n'
            f'argv = [{json.dumps(sys.executable)}, {json.dumps(str(rt_script))}, {json.dumps(str(state_file))}, "destroy"]\n'
            '[worktree.runtime]\nstatus = "rt-status"\ndestroy = "rt-destroy"\n'
        )
        adapter = self.make_adapter('rtproj', extra_toml=extra)
        self.write_targets({'rtproj': (adapter, {'app': repo})})

        lease_id = 'b' * 32
        (repo / '.git' / 'rtproj-worktree-manager-leases.json').write_text(json.dumps({
            'version': 2,
            'leases': {'1': {'lease_id': lease_id, 'branch': 'pool/01', 'checkout': str(pool_wt)}},
        }), encoding='utf-8')

        # Dry-run discovers the live runtime instance.
        preview = self.call_remove('rtproj', execute=False, delete_checkouts=True, discard_git_state=True)
        self.assertEqual(preview['status'], 'planned')
        self.assertEqual(len(preview['actions']['runtimes']), 1)
        self.assertEqual(preview['actions']['runtimes'][0]['instance'], 'inst-1')

        # Failed destroy aborts before deleting checkout or updating targets.toml.
        failed = self.call_remove('rtproj', execute=True, delete_checkouts=True, discard_git_state=True)
        self.assertEqual(failed['status'], 'incomplete')
        self.assertTrue(repo.is_dir())
        self.assertIn('rtproj', tomllib.loads(self.config.read_text(encoding='utf-8'))['workspaces'])

        # Once destroy succeeds, checkout is removed and targets.toml is updated.
        state_file.write_text(json.dumps({'status': 'running', 'fail_destroy': False}), encoding='utf-8')
        done = self.call_remove('rtproj', execute=True, delete_checkouts=True, discard_git_state=True)
        self.assertEqual(done['status'], 'applied')
        self.assertEqual(json.loads(state_file.read_text(encoding='utf-8'))['status'], 'destroyed')
        self.assertFalse(repo.exists())
        self.assertEqual(tomllib.loads(self.config.read_text(encoding='utf-8')), {'workspaces': {}})

    def test_adapter_storage_modes_collection_independent_and_local(self):
        # 1. Local directory
        repo_l, _ = self.make_repo('repo-local')
        ad_l = self.make_adapter('ws-local')
        self.write_targets({'ws-local': (ad_l, {'app': repo_l})})
        res_l = self.call_remove('ws-local', execute=True, delete_adapter=True)
        self.assertEqual(res_l['status'], 'applied')
        self.assertEqual(res_l['adapter']['storage_mode'], 'local')
        self.assertFalse(ad_l.exists())

        # 2. Collection git repo
        collection = self.harness / '.harness-adapter'
        collection.mkdir(exist_ok=True)
        self.git(collection, 'init', '-q', '--initial-branch=main')
        ad_c = self.make_adapter('ws-col')
        self.git(collection, 'add', '.')
        self.git(collection, 'commit', '-qm', 'add ws-col')
        repo_c, _ = self.make_repo('repo-col')
        self.write_targets({'ws-col': (ad_c, {'app': repo_c})})
        (ad_c / 'README.md').write_text('dirty edit\n', encoding='utf-8')
        blocked_c = self.call_remove('ws-col', execute=True, delete_adapter=True)
        self.assertEqual(blocked_c['status'], 'blocked')
        self.assertTrue(any(b['code'] == 'ADAPTER_GIT_AT_RISK' for b in blocked_c['blockers']))
        self.git(collection, 'checkout', '--', 'ws-col/README.md')
        res_c = self.call_remove('ws-col', execute=True, delete_adapter=True)
        self.assertEqual(res_c['status'], 'applied')
        self.assertEqual(res_c['adapter']['storage_mode'], 'collection-git')
        self.assertFalse(ad_c.exists())
        self.assertIn('collection repo', res_c.get('next_action', ''))

        # 3. Independent git repo
        (collection / '.git')
        # Use a separate harness for independent mode so collection/.git doesn't interfere
        ind_harness = self.root / 'ind-harness'
        ind_harness.mkdir()
        ind_local = ind_harness / '.local'
        ind_local.mkdir()
        ind_cfg = ind_local / 'targets.toml'
        ad_i = ind_harness / '.harness-adapter' / 'ws-ind'
        self.make_adapter('ws-ind', parent=ad_i)
        self.git(ad_i, 'init', '-q', '--initial-branch=main')
        self.git(ad_i, 'add', '.')
        self.git(ad_i, 'commit', '-qm', 'init adapter')
        ind_remote = self.root / 'ws-ind-adapter.git'
        self.git(self.root, 'init', '-q', '--bare', str(ind_remote))
        self.git(ad_i, 'remote', 'add', 'origin', str(ind_remote))
        ind_cfg.write_text(
            f'[workspaces.ws-ind]\nadapter = {json.dumps(ad_i.as_posix())}\n'
            f'[workspaces.ws-ind.members.app]\npath = {json.dumps(repo_c.as_posix())}\n',
            encoding='utf-8',
        )
        # Unpushed -> blocked
        blocked_i = wr.remove_workspace(
            'ws-ind', execute=True, delete_adapter=True,
            config_path=ind_cfg, local_dir=ind_local, harness_root=ind_harness,
        )
        self.assertEqual(blocked_i['status'], 'blocked')
        # Pushed -> allowed
        self.git(ad_i, 'push', '-q', '-u', 'origin', 'main')
        res_i = wr.remove_workspace(
            'ws-ind', execute=True, delete_adapter=True,
            config_path=ind_cfg, local_dir=ind_local, harness_root=ind_harness,
        )
        self.assertEqual(res_i['status'], 'applied')
        self.assertEqual(res_i['adapter']['storage_mode'], 'independent-git')
        self.assertFalse(ad_i.exists())

    def test_open_boards_and_queues_block_and_clean_local_and_all_shorthand(self):
        repo, _ = self.make_repo('state-repo')
        adapter = self.make_adapter('statews')
        self.write_targets({'statews': (adapter, {'app': repo})}, default_ws='statews')

        # Open board & closed board
        open_board = self.local_dir / 'boards' / 'open-b'
        open_board.mkdir(parents=True)
        (open_board / 'board.json').write_text(json.dumps({
            'id': 'open-b', 'workspace': 'statews',
            'requirements': [{'id': 'R1', 'status': 'in_progress'}], 'tasks': [],
        }), encoding='utf-8')
        closed_board = self.local_dir / 'boards' / 'closed-b'
        closed_board.mkdir(parents=True)
        (closed_board / 'board.json').write_text(json.dumps({
            'id': 'closed-b', 'workspace': 'statews',
            'requirements': [{'id': 'R1', 'status': 'reported'}],
            'tasks': [{'id': 'R1.T1', 'status': 'done'}],
        }), encoding='utf-8')

        # Open delivery queue
        queues_dir = self.local_dir / 'delivery-queues'
        queues_dir.mkdir(parents=True)
        (queues_dir / 'q1.json').write_text(json.dumps({
            'entries': [{'id': 'e1', 'status': 'ready', 'target': {'workspace': 'statews', 'checkout': str(repo)}}],
        }), encoding='utf-8')

        # Finished task space for statews + finished task space for other workspace
        own_task = self.local_dir / 'tasks' / ('1' * 32)
        own_task.mkdir(parents=True)
        (own_task / 'owner.json').write_text(json.dumps({
            'kind': 'task', 'lease_id': '1' * 32, 'checkout': str(repo / '.worktrees' / '01'),
            'lease_file': str(repo / '.git' / 'statews-worktree-manager-leases.json'),
        }), encoding='utf-8')
        other_task = self.local_dir / 'tasks' / ('2' * 32)
        other_task.mkdir(parents=True)
        (other_task / 'owner.json').write_text(json.dumps({
            'kind': 'task', 'lease_id': '2' * 32, 'checkout': str(self.root / 'other-repo'),
            'lease_file': str(self.root / 'other-repo' / '.git' / 'other-worktree-manager-leases.json'),
        }), encoding='utf-8')

        # Blocked by open board + open queue
        blocked = self.call_remove('statews', execute=True, delete_checkouts=True, delete_adapter=True, clean_local=True)
        self.assertEqual(blocked['status'], 'blocked')
        codes = {b['code'] for b in blocked['blockers']}
        self.assertIn('OPEN_BOARDS', codes)
        self.assertIn('OPEN_DELIVERY_QUEUES', codes)

        # CLI `--all` without `--apply` respects dry-run and blockers, and expands all three scopes
        import harness
        cli_args = harness.parser().parse_args(['workspace', 'remove', 'statews', '--all', '--allow-open-state', '--json'])
        with patch.object(wr, 'ROOT', self.harness), \
                patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(self.config), 'GEWUYOU_LOCAL_DIR': str(self.local_dir)}):
            from contextlib import redirect_stdout
            import io
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = wr.run(cli_args)
        self.assertEqual(code, 0)
        cli_out = json.loads(buf.getvalue())
        self.assertEqual(cli_out['status'], 'planned')
        self.assertEqual(cli_out['scope'], {'unbind': True, 'delete_checkouts': True, 'delete_adapter': True, 'clean_local': True})
        self.assertTrue(repo.is_dir())  # dry-run touched nothing

        # Execute full removal with --allow-open-state
        applied = self.call_remove(
            'statews', execute=True, delete_checkouts=True, delete_adapter=True, clean_local=True, allow_open_state=True,
        )
        self.assertEqual(applied['status'], 'applied')
        self.assertFalse(repo.exists())
        self.assertFalse(adapter.exists())
        self.assertFalse(own_task.exists())
        self.assertFalse(closed_board.exists())
        self.assertTrue(open_board.exists())  # open boards are never deleted even with --clean-local
        self.assertTrue(other_task.exists())  # unrelated task space untouched


if __name__ == '__main__':
    unittest.main()
