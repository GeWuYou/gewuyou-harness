"""Sandboxed unit tests for the read-only global health cockpit (`scripts/harness_status.py`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import board as board_mod
import harness_status as hs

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


def _init_repo(path: Path, files: dict[str, str] | None = None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, 'init', '-q', '-b', 'main')
    for rel, content in (files or {'AGENTS.md': 'rules\n'}).items():
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    _git(path, 'add', '.')
    _git(path, 'commit', '-qm', 'seed')
    return path


class HarnessStatusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.harness = _init_repo(self.root / 'harness', {'AGENTS.md': 'harness\n'})
        self.local_dir = self.harness / '.local'
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self.config = self.local_dir / 'targets.toml'
        self.boards_dir = self.local_dir / 'boards'

    def _add_adapter(self, ws_id: str) -> Path:
        adir = self.harness / '.harness-adapter' / ws_id
        adir.mkdir(parents=True, exist_ok=True)
        (adir / 'workspace.toml').write_text(
            f'[workspace]\nid = "{ws_id}"\nschema = 1\ndefault_member = "app"\n\n'
            '[members.app]\nrole = "app"\nrequired_files = ["AGENTS.md"]\n',
            encoding='utf-8',
        )
        return adir

    def test_collect_status_aggregates_workspaces_leases_boards_queues_adapters_space_and_clients(self):
        clean_repo = _init_repo(self.root / 'ok-repo')
        dirty_repo = _init_repo(self.root / 'dirty-repo')
        (dirty_repo / 'dirty.txt').write_text('uncommitted\n', encoding='utf-8')
        # Add active lease on dirty_repo and self-maintenance lease on harness.
        (dirty_repo / '.git/dirty-worktree-manager-leases.json').write_text(
            json.dumps({'version': 2, 'leases': {'1': {'lease_id': 'a' * 32, 'branch': 'feat/one', 'checkout': str(dirty_repo)}}}),
            encoding='utf-8',
        )
        (self.harness / '.git/harness-worktree-manager-leases.json').write_text(
            json.dumps({'version': 2, 'leases': {'1': {'lease_id': 'b' * 32, 'branch': 'feat/self', 'checkout': str(self.harness)}}}),
            encoding='utf-8',
        )

        self._add_adapter('ok-ws')
        self._add_adapter('dirty-ws')
        self._add_adapter('missing-ws')
        self._add_adapter('unbound-ws')
        # Make .harness-adapter a dirty collection git repo.
        col = self.harness / '.harness-adapter'
        _git(col, 'init', '-q', '-b', 'main')
        _git(col, 'add', 'ok-ws', 'dirty-ws', 'missing-ws')
        _git(col, 'commit', '-qm', 'seed adapters')

        self.config.write_text(
            'default_workspace = "ok-ws"\n\n'
            '[workspaces.ok-ws]\nadapter = "../.harness-adapter/ok-ws"\n'
            f'[workspaces.ok-ws.members.app]\npath = "{clean_repo.as_posix()}"\n\n'
            '[workspaces.dirty-ws]\nadapter = "../.harness-adapter/dirty-ws"\n'
            f'[workspaces.dirty-ws.members.app]\npath = "{dirty_repo.as_posix()}"\n\n'
            '[workspaces.missing-ws]\nadapter = "../.harness-adapter/missing-ws"\n'
            f'[workspaces.missing-ws.members.app]\npath = "{(self.root / "gone").as_posix()}"\n',
            encoding='utf-8',
        )

        # Open board with a pending D1 decision, plus closed & archived boards.
        open_b = board_mod.Board('live-dir', self.boards_dir)
        board_mod.init(open_b, '核心方向', 'ok-ws', ['app'])
        board_mod.add_item(open_b, 'decision', {'question': '是否启用自动合并？', 'recommendation': '保持手动'})
        closed_b = board_mod.Board('closed-dir', self.boards_dir)
        board_mod.init(closed_b, '已完成方向', 'ok-ws', ['app'])
        board_mod.close(closed_b, reason='done')
        arch_b = board_mod.Board('archived-dir', self.boards_dir)
        board_mod.init(arch_b, '已归档方向', 'ok-ws', ['app'])
        board_mod.archive(arch_b, reason='archived')

        # Open and finished delivery queues.
        qdir = self.local_dir / 'delivery-queues'
        qdir.mkdir(parents=True, exist_ok=True)
        (qdir / 'active-q.json').write_text(
            json.dumps({'entries': [{'id': 't1', 'status': 'active', 'target': {'workspace': 'ok-ws', 'branch': 'feat/x'}, 'pr': {'number': 42}}]}),
            encoding='utf-8',
        )
        (qdir / 'done-q.json').write_text(
            json.dumps({'entries': [{'id': 't2', 'status': 'done'}]}),
            encoding='utf-8',
        )

        # Unowned scratch exceeding low test threshold.
        (self.local_dir / 'junk.bin').write_bytes(b'x' * 4096)

        # Stale Claude local settings.
        (self.harness / '.claude').mkdir(parents=True, exist_ok=True)
        (self.harness / '.claude/settings.local.json').write_text('{}', encoding='utf-8')

        with patch.dict(os.environ, {'GEWUYOU_LOCAL_WARN_BYTES': '1024'}):
            report = hs.collect_status(
                harness_root=self.harness, config_path=self.config,
                local_dir=self.local_dir, boards_root=self.boards_dir,
            )

        s = report['summary']
        self.assertEqual((s['workspaces_total'], s['workspaces_ok'], s['workspaces_dirty'], s['workspaces_missing']), (3, 1, 1, 1))
        self.assertEqual(s['active_leases'], 2)
        self.assertEqual((s['open_boards'], s['pending_decisions']), (1, 1))
        self.assertEqual((report['boards']['closed_count'], report['boards']['archived_count']), (1, 1))
        self.assertEqual((s['open_queues'], report['delivery_queues']['finished_count']), (1, 1))
        self.assertTrue(s['adapter_dirty'])
        self.assertEqual(s['unregistered_adapters'], 1)
        self.assertTrue(s['local_over_threshold'])
        self.assertEqual(s['client_drift_count'], 1)

        rendered = hs.render_status(report)
        self.assertIn('[DECIDE] D1: 是否启用自动合并？', rendered)
        self.assertIn('[MISSING] missing-ws', rendered)
        self.assertIn('[DIRTY] dirty-ws', rendered)
        self.assertIn('unbound: unbound-ws', rendered)
        self.assertIn('[WARN]', rendered)
        self.assertIn('[DRIFT]', rendered)

    def test_no_size_mode_skips_bytes_and_tolerates_missing_targets(self):
        report = hs.collect_status(
            harness_root=self.harness,
            config_path=self.local_dir / 'absent-targets.toml',
            local_dir=self.local_dir,
            boards_root=self.boards_dir,
            sizes=False,
        )
        self.assertFalse(report['workspaces']['exists'])
        self.assertIsNone(report['local_space']['reclaimable_bytes'])
        self.assertIn('--no-size', hs.render_status(report))


if __name__ == '__main__':
    unittest.main()
