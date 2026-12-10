import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_space

ACTIVE = 'a' * 32
FINISHED = 'b' * 32


def write(path, text='x'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


class LocalSpaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / '.local'
        self.registry = Path(temp.name) / 'common' / 'workspace-worktree-manager-leases.json'
        write(self.registry, json.dumps({'version': 2, 'leases': {'1': {'lease_id': ACTIVE, 'checkout': 'C:/a'}}}))
        for lease in (ACTIVE, FINISHED):
            space = local_space.task_space(lease, Path('C:/x'), self.registry, base=self.base)
            write(Path(space['evidence']) / 'result.json')
            write(Path(space['scratch']) / 'image.tar', 'y' * 100)
            write(Path(space['directory']) / 'stray.log')
        write(self.base / 'targets.toml')
        write(self.base / 'harness.code-workspace')
        write(self.base / 'random-dir' / 'big.bin')
        write(self.base / 'loose.png')

    def board(self, name, requirement, task='done'):
        directory = self.base / 'boards' / name
        write(directory / 'board.json', json.dumps({
            'requirements': [{'status': requirement}], 'tasks': [{'status': task}]}))
        write(directory / 'evidence' / 'shot.png')
        write(directory / 'bench-home' / 'cache.bin')
        return directory

    def test_task_space_creates_owned_layout(self):
        owner = json.loads((self.base / 'tasks' / ACTIVE / 'owner.json').read_text())
        self.assertEqual(owner['lease_id'], ACTIVE)
        self.assertEqual(owner['lease_file'], str(self.registry))
        with self.assertRaises(local_space.LocalSpaceError):
            local_space.task_space('../escape', Path('C:/x'), self.registry, base=self.base)

    def test_clean_task_keeps_evidence_and_refuses_active_lease(self):
        planned = local_space.clean(FINISHED, base=self.base)
        output = local_space.clean(FINISHED, execute=True, base=self.base)
        finished = self.base / 'tasks' / FINISHED
        self.assertEqual(output['status'], 'applied')
        # Sizes are measured before removal, so the applied report shows what was freed.
        self.assertEqual(output['total_bytes'], planned['total_bytes'])
        self.assertGreaterEqual(output['total_bytes'], 100)
        self.assertTrue((finished / 'evidence' / 'result.json').exists())
        self.assertTrue((finished / 'owner.json').exists())
        self.assertFalse((finished / 'scratch').exists())
        self.assertFalse((finished / 'stray.log').exists())
        local_space.clean(ACTIVE, execute=True, base=self.base)
        self.assertTrue((self.base / 'tasks' / ACTIVE / 'scratch' / 'image.tar').exists())

    def test_clean_dry_run_changes_nothing_and_reports_sizes(self):
        output = local_space.clean(FINISHED, base=self.base)
        self.assertEqual(output['status'], 'planned')
        self.assertGreaterEqual(output['total_bytes'], 100)
        self.assertTrue((self.base / 'tasks' / FINISHED / 'scratch' / 'image.tar').exists())
        self.assertIn('Nothing was removed', local_space.render(output))

    def test_clean_released_covers_finished_tasks_sessions_and_closed_boards(self):
        old = local_space.session_space('old-chat', base=self.base)
        write(Path(old['scratch']) / 'probe.py')
        past = time.time() - 30 * local_space.DAY
        os.utime(Path(old['directory']) / 'owner.json', (past, past))
        recent = local_space.session_space('new-chat', base=self.base)
        write(Path(recent['scratch']) / 'probe.py')
        closed = self.board('closed', 'reported')
        opened = self.board('open', 'in_progress', 'running')
        local_space.clean(execute=True, base=self.base)
        self.assertFalse((self.base / 'tasks' / FINISHED / 'scratch').exists())
        self.assertTrue((self.base / 'tasks' / ACTIVE / 'scratch').exists())
        self.assertFalse(Path(old['scratch']).exists())
        self.assertTrue(Path(old['evidence']).exists())
        self.assertTrue(Path(recent['scratch']).exists())
        self.assertFalse((closed / 'bench-home').exists())
        self.assertTrue((closed / 'evidence' / 'shot.png').exists())
        self.assertTrue((closed / 'board.json').exists())
        self.assertTrue((opened / 'bench-home').exists())
        self.assertTrue((self.base / 'random-dir').exists())

    def test_reset_keeps_config_and_work_in_progress_only(self):
        closed = self.board('closed', 'cancelled')
        opened = self.board('open', 'planned', 'pending')
        write(self.base / 'tasks' / 'legacy-slug' / 'notes.md')
        queues = self.base / 'delivery-queues'
        write(queues / 'live.json', json.dumps({'entries': [{'status': 'active'}]}))
        write(queues / 'over.json', json.dumps({'entries': [{'status': 'done'}]}))
        write(queues / 'live.lock')
        receipts = self.base / 'session-start'
        write(receipts / 'new.json')
        stale = write(receipts / 'old.json')
        past = time.time() - 30 * local_space.DAY
        os.utime(stale, (past, past))
        plan = local_space.reset(base=self.base)
        self.assertTrue((self.base / 'loose.png').exists())
        output = local_space.reset(execute=True, base=self.base)
        self.assertEqual(output['status'], 'applied')
        kept = {Path(p) for p in (self.base / 'targets.toml', self.base / 'harness.code-workspace',
                                  self.base / 'tasks' / ACTIVE, opened, queues / 'live.json',
                                  queues / 'live.lock', receipts / 'new.json')}
        removed = {Path(p) for p in (self.base / 'tasks' / FINISHED, self.base / 'tasks' / 'legacy-slug', closed,
                                     queues / 'over.json', stale, self.base / 'random-dir', self.base / 'loose.png')}
        self.assertTrue(all(path.exists() for path in kept))
        self.assertFalse(any(path.exists() for path in removed))
        self.assertEqual({Path(r['path']) for r in plan['entries']}, removed)

    def test_apply_rechecks_protection_before_removal(self):
        items = local_space.plan_clean(self.base, FINISHED)
        registry = json.loads(self.registry.read_text())
        registry['leases']['2'] = {'lease_id': FINISHED}
        self.registry.write_text(json.dumps(registry))
        result = local_space.apply(items, lambda: local_space.plan_clean(self.base, FINISHED))
        self.assertEqual(result['removed'], [])
        self.assertTrue((self.base / 'tasks' / FINISHED / 'scratch').exists())
        output = local_space.report('clean', self.base, local_space.measure(items), result=result)
        self.assertEqual((output['total_bytes'], output['entries']), (0, []))

    def test_unreadable_registry_is_protected(self):
        self.registry.write_text('{broken')
        self.assertEqual(local_space.plan_clean(self.base, FINISHED), [])
        remove, _ = local_space.plan_reset(self.base)
        self.assertFalse(any('tasks' in Path(item['path']).parts for item in remove))

    @unittest.skipUnless(os.name == 'nt' or hasattr(os, 'symlink'), 'needs links')
    def test_links_are_removed_without_touching_their_target(self):
        outside = write(self.base.parent / 'outside' / 'keep.txt').parent
        link = self.base / 'tasks' / FINISHED / 'scratch' / 'linked'
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                self.skipTest('symlinks unavailable')
            import subprocess
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)], check=True, capture_output=True)
        local_space.clean(FINISHED, execute=True, base=self.base)
        self.assertTrue((outside / 'keep.txt').exists())
        self.assertFalse(link.exists())

    def test_resolve_lease_from_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            import subprocess
            repo = Path(temp) / 'repo'
            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            common = repo / '.git'
            write(common / 'ns-worktree-manager-leases.json', json.dumps(
                {'version': 2, 'leases': {'1': {'lease_id': ACTIVE, 'checkout': str(repo)}}}))
            lease, path = local_space.resolve_lease(repo)
            self.assertEqual(lease['lease_id'], ACTIVE)
            self.assertEqual(path.name, 'ns-worktree-manager-leases.json')
            other = Path(temp) / 'other'
            subprocess.run(['git', 'init', '-q', str(other)], check=True)
            with self.assertRaises(local_space.LocalSpaceError):
                local_space.resolve_lease(other)

    def test_closed_empty_and_archived_boards_and_reports_preservation(self):
        empty_open = self.base / 'boards' / 'empty-open'
        write(empty_open / 'board.json', json.dumps({'requirements': [], 'tasks': []}))
        empty_closed = self.base / 'boards' / 'empty-closed'
        write(empty_closed / 'board.json', json.dumps({'status': 'closed', 'requirements': [], 'tasks': []}))
        write(empty_closed / 'reports' / 'R1.md', '# report\n')
        write(empty_closed / 'tmp-scratch' / 'a.log', 'log')
        archived = self.base / 'boards' / '_archived' / 'old-board'
        write(archived / 'board.json', json.dumps({'status': 'archived', 'requirements': [], 'tasks': []}))
        write(archived / 'extra-junk' / 'b.log', 'log')

        self.assertFalse(local_space.board_closed(empty_open))
        self.assertTrue(local_space.board_closed(empty_closed))
        self.assertTrue(local_space.board_closed(archived))

        local_space.clean(execute=True, base=self.base)
        self.assertTrue((empty_closed / 'reports' / 'R1.md').is_file())
        self.assertFalse((empty_closed / 'tmp-scratch').exists())
        self.assertFalse((archived / 'extra-junk').exists())
        self.assertTrue((archived / 'board.json').is_file())

        remove, keep = local_space.plan_reset(self.base)
        removed_paths = {Path(i['path']) for i in remove}
        kept_paths = {Path(i['path']) for i in keep}
        self.assertIn(empty_open, kept_paths)
        self.assertIn(empty_closed, removed_paths)
        self.assertIn(archived, removed_paths)

    def test_space_warning_respects_threshold_and_disable(self):
        write(self.base / 'big-unowned' / 'blob.bin', 'z' * 4096)
        warn = local_space.space_warning(self.base, threshold_bytes=1024)
        self.assertIsNotNone(warn)
        self.assertGreaterEqual(warn['reclaimable_bytes'], 4096)
        self.assertIn('local reset', warn['message'])
        self.assertIsNone(local_space.space_warning(self.base, threshold_bytes=10 * 1024 * 1024))
        self.assertIsNone(local_space.space_warning(self.base, threshold_bytes=0))


if __name__ == '__main__':
    unittest.main()
