import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import harness
from platform_support import file_lock
import task_start
from task_start import StartBlocked, synchronize
from task_state import command_guard
import workspace

GIT_ENV = {
    'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
    'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.com',
    'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.com',
}


class TaskStartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._template = tempfile.TemporaryDirectory()
        root = Path(cls._template.name).resolve()
        origin, seed, primary = root / 'origin.git', root / 'seed', root / 'primary'
        cls._template_origin = origin.as_posix()
        with patch.dict(os.environ, GIT_ENV):
            def git(path, *args):
                return subprocess.check_output(['git', '-C', str(path), *args], text=True,
                                               stderr=subprocess.PIPE).strip()
            git(root, 'init', '--bare', '--initial-branch=main', str(origin))
            git(root, 'init', '--initial-branch=main', str(seed))
            (seed / 'AGENTS.md').write_text('fixture rules\n')
            (seed / '.gitignore').write_text('.env\n')
            git(seed, 'add', 'AGENTS.md', '.gitignore')
            git(seed, 'commit', '-m', 'seed')
            git(seed, 'remote', 'add', 'origin', cls._template_origin)
            git(seed, 'push', 'origin', 'main')
            git(root, 'clone', cls._template_origin, str(primary))
            cls._original = git(primary, 'rev-parse', 'HEAD')

    @classmethod
    def tearDownClass(cls):
        cls._template.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.enterContext(patch.dict(os.environ, GIT_ENV))
        template = Path(self._template.name).resolve()
        for name in ('origin.git', 'seed', 'primary'):
            shutil.copytree(template / name, self.root / name, symlinks=True)
        self.origin, self.seed, self.primary = self.root / 'origin.git', self.root / 'seed', self.root / 'primary'
        origin_url = self.origin.as_posix()
        for clone in (self.seed, self.primary):
            config = clone / '.git' / 'config'
            config.write_text(config.read_text(encoding='utf-8').replace(self._template_origin, origin_url), encoding='utf-8')
        self.original = self._original

    def git(self, root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True,
                                       stderr=subprocess.PIPE).strip()

    def advance(self, branch='main', path='remote.txt', content='remote change\n'):
        (self.seed / path).write_text(content)
        self.git(self.seed, 'add', '--force', path)
        self.git(self.seed, 'commit', '-m', 'remote update')
        self.git(self.seed, 'push', 'origin', f'HEAD:refs/heads/{branch}')
        return self.git(self.seed, 'rev-parse', 'HEAD')

    def invoke(self, *args):
        output = io.StringIO()
        with patch('sys.argv', ['harness.py', 'workspace', *args]), contextlib.redirect_stdout(output):
            result = harness.main()
        return result, json.loads(output.getvalue())

    def bind(self, checkout=None, base=None):
        adapter = self.root / 'adapter'
        adapter.mkdir()
        base_line = f'default_base_branch = "{base}"\n' if base else ''
        (adapter / 'workspace.toml').write_text(
            '[workspace]\nschema = 1\nid = "fixture"\n' + base_line +
            '[members.app]\nrole = "application"\nrequired_files = ["AGENTS.md"]\n')
        (adapter / 'README.md').write_text('fixture entrypoints\n')
        config = self.root / 'targets.toml'
        config.write_text('[workspaces.fixture]\nadapter = ' + json.dumps(str(adapter)) +
                          '\n[workspaces.fixture.members.app]\npath = ' +
                          json.dumps(str(checkout or self.primary)) + '\n')
        return patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(config)})

    def test_already_current_primary_is_verified(self):
        report = synchronize(self.primary)
        self.assertEqual(report['status'], 'synchronized')
        self.assertEqual(report['before']['head'], self.original)
        self.assertEqual(report['after']['head'], self.original)

    def test_primary_worktree_path_is_compared_by_identity(self):
        read_git = task_start.git
        spellings = [self.primary.as_posix(),
                     self.primary.parent.as_posix() + '/./' + self.primary.name + '/']
        if os.name == 'nt':
            spellings.append(self.primary.as_posix().swapcase())

        for spelling in spellings:
            with self.subTest(spelling=spelling):
                def worktree_output(root, *args, **kwargs):
                    if args[:2] == ('worktree', 'list'):
                        self.assertEqual(args, ('worktree', 'list', '--porcelain', '-z'))
                        return f'worktree {spelling}\0HEAD {self.original}\0branch refs/heads/main\0\0'
                    return read_git(root, *args, **kwargs)

                with patch('task_start.git', side_effect=worktree_output):
                    report = synchronize(self.primary)
                self.assertEqual(report['status'], 'synchronized')
                self.assertEqual(report['after']['head'], self.original)

    def test_primary_path_with_spaces_and_unicode_is_verified(self):
        primary = self.root / 'primary 空格'
        self.git(self.root, 'clone', str(self.origin), str(primary))
        report = synchronize(primary)
        self.assertEqual(report['status'], 'synchronized')
        self.assertEqual(report['after']['head'], self.original)

    def test_behind_primary_fast_forwards(self):
        expected = self.advance()
        report = synchronize(self.primary)
        self.assertEqual(report['remote_head'], expected)
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), expected)

    def test_task_branch_and_unique_commit_are_retained(self):
        self.git(self.primary, 'switch', '-c', 'feature/local')
        (self.primary / 'local.txt').write_text('local work\n')
        self.git(self.primary, 'add', 'local.txt')
        self.git(self.primary, 'commit', '-m', 'local task')
        task_head = self.git(self.primary, 'rev-parse', 'HEAD')
        expected = self.advance()
        report = synchronize(self.primary)
        self.assertEqual(report['before']['branch'], 'feature/local')
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(self.git(self.primary, 'rev-parse', 'feature/local'), task_head)

    def test_missing_local_target_is_created(self):
        self.git(self.primary, 'branch', '-m', 'feature/local')
        expected = self.advance()
        report = synchronize(self.primary)
        self.assertEqual(report['after']['branch'], 'main')
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(self.git(self.primary, 'rev-parse', 'feature/local'), self.original)

    def test_worker_binding_synchronizes_only_the_primary(self):
        worker = self.root / 'worker'
        self.git(self.primary, 'worktree', 'add', '-b', 'feature/task', str(worker))
        expected = self.advance()
        with self.bind(worker):
            result, report = self.invoke('start', 'fixture', '--member', 'app')
        self.assertEqual(result, 0)
        self.assertEqual(report['selected_checkout'], str(worker))
        self.assertEqual(report['primary_checkout'], str(self.primary))
        self.assertEqual(report['context']['members'][0]['checkout'], str(self.primary))
        self.assertEqual(report['context']['members'][0]['head'],
                         self.git(self.primary, 'rev-parse', '--short', expected))
        self.assertEqual(self.git(worker, 'rev-parse', 'HEAD'), self.original)
        self.assertEqual(self.git(worker, 'branch', '--show-current'), 'feature/task')

    def test_adapter_base_overrides_main(self):
        expected = self.advance(branch='integration')
        with self.bind(base='integration'):
            result, report = self.invoke('start', 'fixture')
        self.assertEqual(result, 0)
        self.assertEqual(report['target_branch'], 'integration')
        self.assertEqual(report['after']['head'], expected)

    def test_explicit_harness_start_needs_no_product_mapping(self):
        expected = self.advance()
        with patch.object(workspace, 'ROOT', self.primary):
            result, report = self.invoke('start', '--harness', '--repo-dir', str(self.primary))
        self.assertEqual(result, 0)
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(report['instructions'], str(self.primary / 'AGENTS.md'))

    def test_dirty_primary_is_blocked_without_switching(self):
        for kind in ('staged', 'unstaged', 'untracked'):
            with self.subTest(kind=kind):
                path = self.primary / ('new.txt' if kind == 'untracked' else 'AGENTS.md')
                path.write_text('local changes\n')
                if kind == 'staged':
                    self.git(self.primary, 'add', path.name)
                with self.assertRaisesRegex(StartBlocked, 'changes'):
                    synchronize(self.primary)
                self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)
                self.assertEqual(path.read_text(), 'local changes\n')
                self.git(self.primary, 'reset', '--hard', 'HEAD')
                if kind == 'untracked':
                    path.unlink()

    def test_ahead_and_diverged_target_are_blocked(self):
        (self.primary / 'local.txt').write_text('local commit\n')
        self.git(self.primary, 'add', 'local.txt')
        self.git(self.primary, 'commit', '-m', 'local main work')
        local_head = self.git(self.primary, 'rev-parse', 'HEAD')
        for diverged in (False, True):
            with self.subTest(diverged=diverged):
                if diverged:
                    self.advance()
                with self.assertRaisesRegex(StartBlocked, 'ahead of or diverged'):
                    synchronize(self.primary)
                self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), local_head)

    def test_target_held_by_another_worktree_is_blocked(self):
        self.git(self.primary, 'switch', '-c', 'feature/local')
        worker = self.root / 'worker'
        self.git(self.primary, 'worktree', 'add', str(worker), 'main')
        with self.assertRaisesRegex(StartBlocked, 'checked out in another worktree'):
            synchronize(self.primary)
        self.assertEqual(self.git(self.primary, 'branch', '--show-current'), 'feature/local')
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)
        self.assertEqual(self.git(worker, 'branch', '--show-current'), 'main')
        self.assertEqual(self.git(worker, 'rev-parse', 'HEAD'), self.original)

    def test_ignored_file_is_preserved_during_fast_forward(self):
        expected = self.advance()
        ignored = self.primary / '.env'
        ignored.write_text('private configuration\n')
        report = synchronize(self.primary)
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(ignored.read_text(), 'private configuration\n')

    def test_ignored_file_collision_blocks_fast_forward(self):
        self.advance(path='.env', content='tracked upstream configuration\n')
        ignored = self.primary / '.env'
        ignored.write_text('private configuration\n')
        with self.assertRaises(StartBlocked):
            synchronize(self.primary)
        self.assertEqual(ignored.read_text(), 'private configuration\n')
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)

    def test_ignored_file_collision_blocks_switch(self):
        self.git(self.primary, 'switch', '-c', 'feature/local')
        expected = self.advance(path='.env', content='tracked upstream configuration\n')
        self.git(self.primary, 'fetch', 'origin')
        self.git(self.primary, 'branch', '-f', 'main', expected)
        ignored = self.primary / '.env'
        ignored.write_text('private configuration\n')
        with self.assertRaises(StartBlocked):
            synchronize(self.primary)
        self.assertEqual(ignored.read_text(), 'private configuration\n')
        self.assertEqual(self.git(self.primary, 'branch', '--show-current'), 'feature/local')

    def test_incomplete_git_operation_is_blocked(self):
        marker = self.primary / '.git' / 'CHERRY_PICK_HEAD'
        marker.write_text(self.original + '\n')
        with self.assertRaisesRegex(StartBlocked, 'unfinished Git operation'):
            synchronize(self.primary)
        self.assertTrue(marker.exists())

    def test_detached_primary_is_blocked(self):
        self.git(self.primary, 'switch', '--detach')
        with self.assertRaisesRegex(StartBlocked, 'detached HEAD'):
            synchronize(self.primary)
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)

    def test_failed_target_checkout_preserves_original_branch(self):
        self.git(self.primary, 'switch', '-c', 'feature/local')
        self.advance(path='.env', content='upstream file\n')
        ignored = self.primary / '.env'
        ignored.write_text('private configuration\n')
        with self.assertRaises(StartBlocked) as caught:
            synchronize(self.primary)
        self.assertEqual(caught.exception.report['before']['branch'], 'feature/local')
        self.assertEqual(caught.exception.report['after']['branch'], 'feature/local')
        self.assertEqual(self.git(self.primary, 'rev-parse', 'main'), self.original)
        self.assertEqual(ignored.read_text(), 'private configuration\n')

    def test_stale_intermediate_tree_does_not_overwrite_ignored_file(self):
        middle = self.advance(path='.env', content='historical tracked configuration\n')
        self.git(self.primary, 'fetch', 'origin')
        self.git(self.primary, 'branch', '-m', 'feature/local')
        self.git(self.primary, 'branch', 'main', middle)
        self.git(self.seed, 'rm', '.env')
        self.git(self.seed, 'commit', '-m', 'stop tracking generated configuration')
        self.git(self.seed, 'push', 'origin', 'main')
        expected = self.git(self.seed, 'rev-parse', 'HEAD')
        ignored = self.primary / '.env'
        ignored.write_text('private configuration\n')
        report = synchronize(self.primary)
        self.assertEqual(report['after']['branch'], 'main')
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(ignored.read_text(), 'private configuration\n')
        self.assertEqual(self.git(self.primary, 'rev-parse', 'feature/local'), self.original)

    def test_missing_remote_branch_is_blocked(self):
        with self.assertRaises(StartBlocked) as caught:
            synchronize(self.primary, 'missing')
        self.assertEqual(caught.exception.report['after']['head'], self.original)

    def test_network_failure_reports_preserved_state(self):
        self.git(self.primary, 'remote', 'set-url', 'origin', str(self.root / 'missing.git'))
        with self.assertRaises(StartBlocked) as caught:
            synchronize(self.primary)
        self.assertEqual(caught.exception.report['after']['head'], self.original)
        self.assertEqual(caught.exception.report['status'], 'blocked')

    def test_concurrent_start_is_blocked(self):
        with file_lock(self.primary / '.git' / 'harness-task-start.lock', blocking=False):
            with self.assertRaises(StartBlocked):
                synchronize(self.primary)
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)

    def test_active_primary_command_blocks_start(self):
        with command_guard(self.primary):
            with self.assertRaisesRegex(StartBlocked, 'Checkout is in use'):
                synchronize(self.primary)

    def test_query_context_does_not_fetch_or_switch(self):
        self.git(self.primary, 'switch', '-c', 'feature/local')
        self.advance()
        with self.bind():
            result, report = self.invoke('context', 'fixture', '--compact')
        self.assertEqual(result, 0)
        self.assertEqual(report['members'][0]['branch'], 'feature/local')
        self.assertEqual(self.git(self.primary, 'rev-parse', 'origin/main'), self.original)

    def test_cli_blocked_start_returns_observed_json(self):
        (self.primary / 'untracked.txt').write_text('preserve\n')
        with self.bind():
            result, report = self.invoke('start', 'fixture')
        self.assertEqual(result, 2)
        self.assertEqual(report['status'], 'blocked')
        self.assertTrue(report['after']['dirty'])


if __name__ == '__main__':
    unittest.main()
