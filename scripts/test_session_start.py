import contextlib
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys
import time
import threading
import unittest
from unittest.mock import patch

import harness
from platform_support import file_lock
import session_start
from session_start import start
from task_start import StartBlocked, synchronize
from task_state import command_guard

GIT_ENV = {
    'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
    'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.com',
    'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.com',
}


class SessionStartTests(unittest.TestCase):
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
            (seed / '.gitignore').write_text('.local/\n.env\n')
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

    def advance(self, path='AGENTS.md', content='updated fixture rules\n'):
        (self.seed / path).write_text(content)
        self.git(self.seed, 'add', '--force', path)
        self.git(self.seed, 'commit', '-m', 'remote update')
        self.git(self.seed, 'push', 'origin', 'main')
        return self.git(self.seed, 'rev-parse', 'HEAD')

    def invoke(self, *args):
        output = io.StringIO()
        with patch.object(harness, 'ROOT', self.primary), patch(
                'sys.argv', ['harness.py', 'session', 'start', *args]), contextlib.redirect_stdout(output):
            result = harness.main()
        return result, json.loads(output.getvalue())

    def test_current_primary_saves_receipt(self):
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'synchronized')
        self.assertFalse(report['updated'])
        self.assertFalse(report['reused'])
        self.assertEqual(report['after']['head'], self.original)
        self.assertEqual(json.loads(Path(report['receipt']).read_text()), report)
        self.assertEqual(self.git(self.primary, 'status', '--porcelain'), '')

    def test_primary_path_with_spaces_and_unicode_refreshes_and_reuses_receipt(self):
        primary = self.root / 'primary 空格'
        self.git(self.root, 'clone', str(self.origin), str(primary))
        expected = self.advance()
        report = start(primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'synchronized')
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(report['primary_checkout'], str(primary))
        self.assertTrue(report['updated'])
        reused = start(primary, 'codex', 'chat')
        self.assertTrue(reused['reused'])
        self.assertEqual(reused['receipt'], report['receipt'])

    def test_stale_primary_updates_and_reports_instruction_reload(self):
        expected = self.advance()
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['after']['head'], expected)
        self.assertTrue(report['updated'])
        self.assertEqual(report['instructions'], str(self.primary / 'AGENTS.md'))
        self.assertIn('canonical', report['notice'])
        self.assertEqual((self.primary / 'AGENTS.md').read_text(), 'updated fixture rules\n')

    def test_same_chat_reuses_receipt_without_refresh(self):
        first = start(self.primary, 'codex', 'chat')
        expected = self.advance()
        with patch('session_start.synchronize', side_effect=AssertionError('duplicate refresh')):
            report = start(self.primary, 'codex', 'chat')
        self.assertTrue(report['reused'])
        self.assertEqual(report['checked_at'], first['checked_at'])
        self.assertEqual(report['after']['head'], self.original)
        self.assertNotEqual(self.git(self.primary, 'rev-parse', 'HEAD'), expected)

    def test_new_chat_and_client_have_independent_receipts(self):
        first = start(self.primary, 'codex', 'chat')
        expected = self.advance()
        second = start(self.primary, 'codex', 'another-chat')
        third = start(self.primary, 'claude', 'chat')
        self.assertEqual(second['after']['head'], expected)
        self.assertEqual(len({r['receipt'] for r in (first, second, third)}), 3)

    def test_explicit_retry_refreshes_same_chat(self):
        start(self.primary, 'codex', 'chat')
        expected = self.advance()
        report = start(self.primary, 'codex', 'chat', retry=True)
        self.assertFalse(report['reused'])
        self.assertEqual(report['after']['head'], expected)

    def test_linked_worktree_uses_canonical_receipt_without_updating_task(self):
        worker = self.root / 'worker'
        self.git(self.primary, 'worktree', 'add', '-b', 'task/work', str(worker))
        expected = self.advance()
        first = start(worker, 'codex', 'chat')
        second = start(self.primary, 'codex', 'chat')
        self.assertEqual(first['primary_checkout'], str(self.primary))
        self.assertEqual(first['after']['head'], expected)
        self.assertEqual(first['receipt'], second['receipt'])
        self.assertTrue(second['reused'])
        self.assertEqual(self.git(worker, 'rev-parse', 'HEAD'), self.original)

    def test_unsafe_primary_states_are_retained(self):
        for scenario in ('dirty', 'diverged'):
            with self.subTest(scenario=scenario):
                # Each scenario uses an independent copy so no cleanup changes the observed state.
                primary = self.root / scenario
                shutil.copytree(self.primary, primary, symlinks=True)
                if scenario == 'dirty':
                    (primary / 'AGENTS.md').write_text('local edits\n')
                else:
                    (primary / 'local.txt').write_text('local commit\n')
                    self.git(primary, 'add', 'local.txt')
                    self.git(primary, 'commit', '-m', 'local commit')
                    self.advance()
                before = self.git(primary, 'rev-parse', 'HEAD')
                branch = self.git(primary, 'branch', '--show-current')
                report = start(primary, 'codex', scenario)
                self.assertEqual(report['status'], 'skipped')
                self.assertTrue(report['reason'])
                self.assertEqual(report['after']['head'], before)
                self.assertEqual(self.git(primary, 'branch', '--show-current'), branch)
                with patch('session_start.synchronize', side_effect=AssertionError('duplicate failed attempt')):
                    reused = start(primary, 'codex', scenario)
                self.assertTrue(reused['reused'])
                self.assertEqual(reused['reason'], report['reason'])

    def test_ignored_file_collision_is_retained(self):
        self.advance('.env', 'tracked upstream configuration\n')
        ignored = self.primary / '.env'
        ignored.write_text('local configuration\n')
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertEqual(report['after']['head'], self.original)
        self.assertEqual(ignored.read_text(), 'local configuration\n')

    def test_network_failure_is_nonfatal_and_receipted(self):
        self.git(self.primary, 'remote', 'set-url', 'origin', str(self.root / 'missing.git'))
        result, report = self.invoke('--client', 'codex', '--session', 'chat')
        self.assertEqual(result, 0)
        self.assertEqual(report['status'], 'skipped')
        self.assertEqual(report['after']['head'], self.original)
        self.assertTrue(Path(report['receipt']).is_file())

    def test_shared_sync_lock_contention_is_receipted(self):
        with file_lock(self.primary / '.git' / 'harness-task-start.lock', blocking=False):
            first = start(self.primary, 'codex', 'chat')
        with patch('session_start.synchronize', side_effect=AssertionError('duplicate lock attempt')):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(first['status'], 'skipped')
        self.assertTrue(report['reused'])

    def test_same_chat_concurrency_does_not_duplicate_sync_or_overwrite_owner(self):
        entered = threading.Event()
        release = threading.Event()

        def paused(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(5))
            return synchronize(*args, **kwargs)

        with patch('session_start.synchronize', side_effect=paused) as refresh:
            with ThreadPoolExecutor(max_workers=1) as executor:
                pending = executor.submit(start, self.primary, 'codex', 'chat')
                self.assertTrue(entered.wait(5))
                try:
                    second = start(self.primary, 'codex', 'chat')
                    self.assertEqual(second['status'], 'in_progress')
                    self.assertTrue(second['reused'])
                    self.assertEqual(refresh.call_count, 1)
                finally:
                    release.set()
                first = pending.result(timeout=10)
        self.assertEqual(first['status'], 'synchronized')
        self.assertEqual(json.loads(Path(first['receipt']).read_text())['status'], 'synchronized')

    def test_interrupted_attempt_requires_explicit_retry(self):
        first = start(self.primary, 'codex', 'chat')
        receipt = Path(first['receipt'])
        partial = {**first, 'status': 'in_progress'}
        receipt.write_text(json.dumps(partial))
        with patch('session_start.synchronize', side_effect=AssertionError('duplicate interrupted attempt')):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'in_progress')
        self.assertTrue(report['reused'])
        self.assertEqual(start(self.primary, 'codex', 'chat', retry=True)['status'], 'synchronized')

    def test_missing_local_origin_head_is_discovered(self):
        self.git(self.primary, 'symbolic-ref', '--delete', 'refs/remotes/origin/HEAD')
        expected = self.advance()
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['after']['head'], expected)
        self.assertEqual(report['target_branch'], 'main')

    def test_cached_origin_head_cannot_override_authoritative_remote_default(self):
        self.git(self.primary, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/other/main')
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'synchronized')
        self.assertEqual(report['target_branch'], 'main')

    def test_stale_cached_default_does_not_update_the_old_default_branch(self):
        self.git(self.seed, 'switch', '-c', 'stable')
        self.advance()
        self.git(self.seed, 'push', 'origin', 'stable')
        self.git(self.origin, 'symbolic-ref', 'HEAD', 'refs/heads/stable')
        self.assertEqual(self.git(self.primary, 'symbolic-ref', 'refs/remotes/origin/HEAD'),
                         'refs/remotes/origin/main')
        report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertEqual(report['target_branch'], 'stable')
        self.assertEqual(report['after']['head'], self.original)
        self.assertEqual(report['after']['branch'], 'main')

    def test_pre_resolved_common_directory_preserves_checkout_guard_identity(self):
        with command_guard(self.primary, namespace='harness'):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertIn('Checkout is in use', report['reason'])
        self.assertEqual(report['after']['head'], self.original)

    def test_same_chat_process_contention_reuses_active_receipt(self):
        entered = self.root / 'entered'
        release = self.root / 'release'
        program = '\n'.join([
            'from pathlib import Path',
            'import json, sys, time',
            'import session_start',
            'original = session_start.synchronize',
            'def paused(*args, **kwargs):',
            '    Path(sys.argv[2]).touch()',
            '    deadline = time.monotonic() + 10',
            '    while not Path(sys.argv[3]).exists():',
            '        if time.monotonic() >= deadline: raise TimeoutError("release timeout")',
            '        time.sleep(0.02)',
            '    return original(*args, **kwargs)',
            'session_start.synchronize = paused',
            'print(json.dumps(session_start.start(Path(sys.argv[1]), "codex", "chat")))',
        ])
        environment = {**os.environ, 'PYTHONPATH': str(Path(__file__).parent)}
        process = subprocess.Popen([sys.executable, '-c', program, str(self.primary),
                                    str(entered), str(release)], env=environment,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 5
            while not entered.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(entered.exists())
            second = start(self.primary, 'codex', 'chat')
            self.assertEqual(second['status'], 'in_progress')
            self.assertTrue(second['reused'])
            release.touch()
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stderr)
            self.assertEqual(json.loads(stdout)['status'], 'synchronized')
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)

    def test_receipt_names_hash_untrusted_client_and_session(self):
        report = start(self.primary, '../client', '../../chat/中文')
        self.assertEqual(Path(report['receipt']).parent, self.primary / '.local' / 'session-start')
        self.assertEqual(len(Path(report['receipt']).stem), 64)

    def test_receipt_write_failure_is_visible_and_nonfatal(self):
        with patch('session_start.atomic_json', side_effect=OSError('receipt unavailable')), patch(
                'session_start.synchronize', side_effect=AssertionError('unrecorded update')):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertIn('receipt unavailable', report['reason'])

    def test_final_receipt_failure_retains_success_and_actual_head(self):
        atomic_json = session_start.atomic_json
        calls = 0

        def fail_second(path, value):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('final receipt unavailable')
            return atomic_json(path, value)

        expected = self.advance()
        with patch('session_start.atomic_json', side_effect=fail_second):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'synchronized')
        self.assertEqual(report['after']['head'], expected)
        self.assertTrue(report['updated'])
        self.assertIn('final receipt unavailable', report['receipt_error'])
        self.assertEqual(start(self.primary, 'codex', 'chat')['status'], 'in_progress')

    def test_post_update_failure_reports_actual_changed_head_and_reload(self):
        expected = self.advance()

        def fail_after_update(*args, **kwargs):
            report = synchronize(*args, **kwargs)
            raise StartBlocked(report, 'Post-update observation could not be confirmed.')

        with patch('session_start.synchronize', side_effect=fail_after_update):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertTrue(report['updated'])
        self.assertEqual(report['after']['head'], expected)
        self.assertIn('canonical', report['notice'])

    def test_expired_deadline_is_nonfatal_without_git_mutation(self):
        with patch('session_start.REFRESH_TIMEOUT', 0):
            report = start(self.primary, 'codex', 'chat')
        self.assertEqual(report['status'], 'skipped')
        self.assertIn('deadline', report['reason'])
        self.assertEqual(self.git(self.primary, 'rev-parse', 'HEAD'), self.original)

    def test_cli_runs_without_product_mapping(self):
        with patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(self.root / 'missing.toml')}):
            result, report = self.invoke('--client', 'codex', '--session', 'chat')
        self.assertEqual(result, 0)
        self.assertEqual(report['status'], 'synchronized')

    def test_cli_rejects_empty_identity(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            self.invoke('--client', 'codex', '--session', '')
        self.assertEqual(caught.exception.code, 2)

    def test_local_space_warning_included_only_when_over_threshold(self):
        junk = self.primary / '.local' / 'unowned-cache' / 'blob.bin'
        junk.parent.mkdir(parents=True, exist_ok=True)
        junk.write_bytes(b'x' * 4096)
        with patch.dict(os.environ, {'GEWUYOU_LOCAL_WARN_BYTES': '1024'}):
            report = start(self.primary, 'codex', 'space-chat')
        self.assertIn('local_space_warning', report)
        self.assertIn('local reset', report['local_space_warning'])
        self.assertEqual(json.loads(Path(report['receipt']).read_text()), report)


if __name__ == '__main__':
    unittest.main()
