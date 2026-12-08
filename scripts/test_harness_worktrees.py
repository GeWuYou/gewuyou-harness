"""Self-maintenance CLI lifecycles in disposable repositories and local bare remotes."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import task_state

ROOT = Path(__file__).resolve().parents[1]
MANAGER = Path('.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py')
FIXTURE_ENV = {
    'GEWUYOU_TARGET_KIND': 'member', 'GEWUYOU_MARKER_PREFIX': 'foreign',
    'GEWUYOU_DEFAULT_BASE_BRANCH': 'wrong', 'GEWUYOU_POOL_BASE_REF': 'origin/wrong',
    'GEWUYOU_MAX_WORKTREE_SLOTS': '1', 'GEWUYOU_RUNTIME_CAPABILITIES': 'invalid product runtime',
    'GEWUYOU_SHARED_LINKS': 'invalid product links',
    'GEWUYOU_HOSTING': '{"provider":"github","origin":"https://foreign.invalid/a/b"}',
    'GIT_CONFIG_COUNT': '2', 'GIT_CONFIG_KEY_0': 'core.autocrlf', 'GIT_CONFIG_VALUE_0': 'false',
    'GIT_CONFIG_KEY_1': 'core.safecrlf', 'GIT_CONFIG_VALUE_1': 'false',
}


class HarnessWorktreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._template = tempfile.TemporaryDirectory()
        base = Path(cls._template.name)
        seed, repo, remote = (base / name for name in ('seed', 'harness', 'remote.git'))
        cls._template_remote = remote.as_posix()
        seed.mkdir()
        shutil.copytree(ROOT / 'scripts', seed / 'scripts', ignore=shutil.ignore_patterns('__pycache__', 'test_*.py'))
        (seed / MANAGER).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / MANAGER, seed / MANAGER)
        (seed / '.gitignore').write_text('.worktrees/\n.local/\n__pycache__/\n*.pyc\n', encoding='utf-8')
        (seed / 'README.md').write_text('initial\n', encoding='utf-8')
        env = {**os.environ, **FIXTURE_ENV}
        def git(root, *args):
            return subprocess.run(['git', '-C', str(root), *args], env=env, capture_output=True,
                                  text=True, encoding='utf-8', check=True, timeout=120)
        git(base, 'init', '--bare', '--initial-branch=main', str(remote))
        git(seed, 'init', '-b', 'main')
        for key, value in (('user.name', 'Fixture'), ('user.email', 'fixture@example.invalid')):
            git(seed, 'config', key, value)
        git(seed, 'add', '.')
        git(seed, 'commit', '-m', 'fixture harness')
        git(seed, 'remote', 'add', 'origin', cls._template_remote)
        git(seed, 'push', '-u', 'origin', 'main')
        git(base, 'clone', cls._template_remote, str(repo))
        for key, value in (('user.name', 'Fixture'), ('user.email', 'fixture@example.invalid')):
            git(repo, 'config', key, value)
        cls._original_head = git(repo, 'rev-parse', 'HEAD').stdout.strip()

    @classmethod
    def tearDownClass(cls):
        cls._template.cleanup()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.env = {**os.environ, **FIXTURE_ENV}
        for name in ('remote.git', 'harness'):
            shutil.copytree(Path(self._template.name) / name, self.base / name, symlinks=True)
        self.remote, self.repo = self.base / 'remote.git', self.base / 'harness'
        config = self.repo / '.git' / 'config'
        config.write_text(config.read_text(encoding='utf-8').replace(self._template_remote, self.remote.as_posix()), encoding='utf-8')
        self.original_head = self._original_head

    def git(self, root, *args):
        return subprocess.run(['git', '-C', str(root), *args], env=self.env, capture_output=True,
                              text=True, encoding='utf-8', check=True, timeout=120)

    def manager(self, *args, target=None, explicit=True, check=True):
        root = target or self.repo
        command = [sys.executable, '-X', 'utf8', str(root / MANAGER), '--repo-dir', str(root)]
        if explicit:
            command.append('--harness')
        return subprocess.run([*command, *args], cwd=self.repo, env=self.env, capture_output=True,
                              text=True, encoding='utf-8', check=check, timeout=120)

    def release(self, worker):
        self.manager('closeout', '--worktree', str(worker), target=worker)
        self.manager('release', '--worktree', str(worker), '--confirm-integrated', 'origin/main', target=worker)
        report = json.loads(self.manager('end-check', '--worktree', str(worker)).stdout)
        self.assertTrue(report['complete'])
        self.assertEqual(report['receipt']['checkout'], str(worker))
        return report

    def test_primary_and_linked_entrypoints_reuse_self_pool_without_product_state(self):
        self.manager('status', '--json')
        self.assertFalse((self.repo / '.worktrees').exists())
        rejected = self.manager('acquire', 'fix/missing-mode', explicit=False, check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn('overlaps the harness', rejected.stderr)
        self.git(self.repo, 'symbolic-ref', '--delete', 'refs/remotes/origin/HEAD')
        receipts = []
        for number, branch in enumerate(('fix/self-maintenance', 'feature/self-maintenance')):
            self.manager('acquire', branch, '--goal', 'self-maintenance fixture')
            self.assertEqual(self.git(self.repo, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD').stdout.strip(), 'origin/main')
            worker = self.repo / '.worktrees/01'
            lease_path = self.repo / '.git/harness-worktree-manager-leases.json'
            lease = json.loads(lease_path.read_text(encoding='utf-8'))['leases']['1']
            self.assertEqual(lease['checkout'], str(worker))
            self.assertEqual(lease['branch'], branch)
            self.assertEqual(self.git(worker, 'branch', '--show-current').stdout.strip(), branch)
            self.assertFalse((self.repo / '.git/foreign-worktree-manager-leases.json').exists())
            (worker / 'README.md').write_text(f'change {number}\n', encoding='utf-8')
            self.git(worker, 'add', 'README.md')
            self.git(worker, 'commit', '-m', 'fixture change')
            self.git(worker, 'push', 'origin', 'HEAD:main')
            receipt = self.release(worker)['receipt']
            receipts.append(receipt['lease_id'])
            self.assertEqual(self.git(worker, 'branch', '--show-current').stdout.strip(), 'pool/01')
            self.assertEqual(json.loads(lease_path.read_text(encoding='utf-8'))['leases'], {})
        self.assertEqual(len(set(receipts)), 2)
        self.assertEqual(len(list((self.repo / '.worktrees').iterdir())), 1)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD').stdout.strip(), self.original_head)
        self.assertEqual(self.git(self.repo, 'status', '--porcelain').stdout.strip(), '')

    def test_concurrent_acquisition_serializes_and_rejects_foreign_harness(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda name: self.manager('acquire', name), ['fix/one', 'feature/two']))
        self.assertEqual([result.returncode for result in results], [0, 0])
        leases = json.loads((self.repo / '.git/harness-worktree-manager-leases.json').read_text(encoding='utf-8'))['leases']
        self.assertEqual(len({lease['lease_id'] for lease in leases.values()}), 2)
        foreign = self.base / 'foreign'
        self.git(self.base, 'clone', str(self.remote), str(foreign))
        attempt = subprocess.run([sys.executable, '-X', 'utf8', str(self.repo / MANAGER), '--harness',
                                  '--repo-dir', str(foreign), 'status', '--json'], env=self.env,
                                 capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertNotEqual(attempt.returncode, 0)
        self.assertIn('registered worktree of this harness', attempt.stderr)
        for slot in ('01', '02'):
            self.release(self.repo / '.worktrees' / slot)

    def test_self_pool_preserves_dirty_held_and_active_tasks(self):
        self.manager('acquire', 'fix/protected')
        worker = self.repo / '.worktrees/01'
        (worker / 'README.md').write_text('pending change\n', encoding='utf-8')
        self.assertNotEqual(self.manager('closeout', '--worktree', str(worker), check=False).returncode, 0)
        (worker / 'README.md').write_text('initial\n', encoding='utf-8')
        self.manager('record', '--worktree', str(worker), '--hold', 'fixture review')
        self.assertNotEqual(self.manager('closeout', '--worktree', str(worker), check=False).returncode, 0)
        self.manager('record', '--worktree', str(worker), '--clear-hold')
        self.manager('closeout', '--worktree', str(worker))
        with task_state.command_guard(worker, namespace='harness'):
            blocked = self.manager('release', '--worktree', str(worker), '--confirm-integrated', 'origin/main', check=False)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn('Checkout is in use', blocked.stderr)
        self.release(worker)


if __name__ == '__main__':
    unittest.main()
