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


class HarnessWorktreeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.seed, self.repo, self.remote = (self.base / name for name in ('seed', 'harness', 'remote.git'))
        self.seed.mkdir()
        shutil.copytree(ROOT / 'scripts', self.seed / 'scripts', ignore=shutil.ignore_patterns('__pycache__', 'test_*.py'))
        (self.seed / MANAGER).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / MANAGER, self.seed / MANAGER)
        (self.seed / '.gitignore').write_text('.worktrees/\n.local/\n__pycache__/\n*.pyc\n', encoding='utf-8')
        (self.seed / 'README.md').write_text('initial\n', encoding='utf-8')
        self.env = {**os.environ, 'GEWUYOU_TARGET_KIND': 'member', 'GEWUYOU_MARKER_PREFIX': 'foreign',
                    'GEWUYOU_DEFAULT_BASE_BRANCH': 'wrong', 'GEWUYOU_POOL_BASE_REF': 'origin/wrong',
                    'GEWUYOU_MAX_WORKTREE_SLOTS': '1', 'GEWUYOU_RUNTIME_CAPABILITIES': 'invalid product runtime',
                    'GEWUYOU_SHARED_LINKS': 'invalid product links',
                    'GEWUYOU_HOSTING': '{"provider":"github","origin":"https://foreign.invalid/a/b"}',
                    'GIT_CONFIG_COUNT': '2', 'GIT_CONFIG_KEY_0': 'core.autocrlf', 'GIT_CONFIG_VALUE_0': 'false',
                    'GIT_CONFIG_KEY_1': 'core.safecrlf', 'GIT_CONFIG_VALUE_1': 'false'}
        self.git(self.base, 'init', '--bare', '--initial-branch=main', str(self.remote))
        self.git(self.seed, 'init', '-b', 'main')
        self.identity(self.seed)
        self.git(self.seed, 'add', '.')
        self.git(self.seed, 'commit', '-m', 'fixture harness')
        self.git(self.seed, 'remote', 'add', 'origin', str(self.remote))
        self.git(self.seed, 'push', '-u', 'origin', 'main')
        self.git(self.base, 'clone', str(self.remote), str(self.repo))
        self.identity(self.repo)
        self.original_head = self.git(self.repo, 'rev-parse', 'HEAD').stdout.strip()

    def git(self, root, *args):
        return subprocess.run(['git', '-C', str(root), *args], env=self.env, capture_output=True,
                              text=True, encoding='utf-8', check=True, timeout=120)

    def identity(self, root):
        self.git(root, 'config', 'user.name', 'Fixture')
        self.git(root, 'config', 'user.email', 'fixture@example.invalid')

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
        rejected = self.manager('acquire', 'codex/missing-mode', explicit=False, check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn('overlaps the harness', rejected.stderr)
        self.git(self.repo, 'symbolic-ref', '--delete', 'refs/remotes/origin/HEAD')
        receipts = []
        for number in range(2):
            self.manager('acquire', f'codex/self-{number}', '--goal', 'self-maintenance fixture')
            self.assertEqual(self.git(self.repo, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD').stdout.strip(), 'origin/main')
            worker = self.repo / '.worktrees/01'
            lease_path = self.repo / '.git/harness-worktree-manager-leases.json'
            lease = json.loads(lease_path.read_text(encoding='utf-8'))['leases']['1']
            self.assertEqual(lease['checkout'], str(worker))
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
            results = list(pool.map(lambda name: self.manager('acquire', name), ['codex/one', 'codex/two']))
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
        self.manager('acquire', 'codex/protected')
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
