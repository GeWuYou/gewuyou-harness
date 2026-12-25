"""Manager board state machine, budgets, scope conflicts, reports and session views."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import board as boards
from board import Board, BoardError


class BoardFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.board = Board('ui-quality', self.directory)
        boards.init(self.board, '前端体验优化', 'lab', ['web'], max_parallel=2)
        self.requirement = boards.add_item(self.board, 'requirement', {
            'title': '分页错乱', 'kind': 'bug', 'source': '修复翻页后重复的数据',
            'acceptance': [{'what': '翻页不重复', 'how': '预览中对比第 2 页 ID'}],
            'before': {'sha': 'abc123', 'summary': '第 2 页重复第 1 页末尾', 'evidence': ['before.png']}})

    def task(self, objective='修正游标', scope=('src/devices/',), **extra):
        item, conflicts = boards.add_task(self.board, 'R1', {'objective': objective, 'member': 'web',
                                                              'owned_scope': list(scope), **extra})
        return item, conflicts

    def advance(self, task_id, *statuses):
        for status in statuses:
            boards.move(self.board, task_id, status)


class StateMachineTests(BoardFixture):
    def test_ids_defaults_and_events_are_recorded(self):
        item, _ = self.task()
        self.assertEqual((self.requirement['id'], item['id']), ('R1', 'R1.T1'))
        self.assertEqual(self.requirement['acceptance'][0],
                         {'what': '翻页不重复', 'how': '预览中对比第 2 页 ID', 'id': 'A1', 'by': 'agent',
                          'passes': None, 'evidence': None})
        data = self.board.read()
        self.assertEqual(data['revision'], 2)
        self.assertEqual([e['action'] for e in data['events']], ['init', 'add-requirement', 'add-task'])

    def test_illegal_transition_is_refused_without_writing(self):
        item, _ = self.task()
        revision = self.board.read()['revision']
        with self.assertRaisesRegex(BoardError, f"pending -> review is not allowed.*next: `board.py move ui-quality {item['id']} ready`"):
            boards.move(self.board, item['id'], 'review')
        self.assertEqual(self.board.read()['revision'], revision)

    def test_pending_task_starts_through_ready_and_records_both_steps(self):
        item, _ = self.task()
        revision = self.board.read()['revision']
        boards.move(self.board, item['id'], 'running')
        data = self.board.read()
        self.assertEqual(data['tasks'][0]['status'], 'running')
        self.assertEqual([(e['revision'], e['action']) for e in data['events'][-2:]],
                         [(revision + 1, 'move:ready'), (revision + 2, 'move:running')])
        self.assertEqual(data['revision'], revision + 2)

    def test_pending_task_start_applies_every_dispatch_check_without_writing(self):
        first, _ = self.task('A', ('src/a/',))
        dependent, _ = self.task('B', ('src/b/',), depends_on=[first['id']])
        overlapping, _ = self.task('A2', ('src/a/sub/',))
        undecided, _ = self.task('C', ('src/c/',))
        filler, _ = self.task('E', ('src/e/',))
        extra, _ = self.task('F', ('src/f/',))
        boards.add_item(self.board, 'decision', {'question': '方案？', 'blocking': [undecided['id']]})
        self.advance(first['id'], 'running')
        self.advance(filler['id'], 'running')
        before = self.board.read()
        for item, reason in ((dependent, 'depends on'), (overlapping, 'scope overlaps'),
                             (undecided, 'open decision'), (extra, 'max_parallel 2')):
            with self.subTest(reason=reason), self.assertRaisesRegex(BoardError, reason):
                boards.move(self.board, item['id'], 'running')
        self.assertEqual(self.board.read(), before)

    def test_dependencies_gate_dispatch(self):
        first, _ = self.task()
        second, _ = self.task('接入列表', ('src/pages/',), depends_on=[first['id']])
        boards.move(self.board, second['id'], 'ready')
        with self.assertRaisesRegex(BoardError, 'waits for'):
            boards.move(self.board, second['id'], 'running')
        self.advance(first['id'], 'ready', 'running', 'review', 'accepted')
        boards.move(self.board, second['id'], 'running')

    def test_parallel_limit_counts_running_and_correcting(self):
        tasks = [self.task(f'任务 {n}', (f'src/area{n}/',))[0] for n in range(3)]
        for item in tasks:
            boards.move(self.board, item['id'], 'ready')
        self.advance(tasks[0]['id'], 'running', 'review', 'correcting')
        boards.move(self.board, tasks[1]['id'], 'running')
        with self.assertRaisesRegex(BoardError, 'max_parallel 2'):
            boards.move(self.board, tasks[2]['id'], 'running')

    def test_correction_budget_forces_escalation(self):
        item, _ = self.task()
        self.advance(item['id'], 'ready', 'running', 'review', 'correcting', 'review', 'correcting', 'review')
        with self.assertRaisesRegex(BoardError, 'correction budget'):
            boards.move(self.board, item['id'], 'correcting')
        boards.move(self.board, item['id'], 'blocked')

    def test_delivery_requires_closed_tasks_and_after_evidence(self):
        item, _ = self.task()
        for status in ('planned', 'in_progress', 'verifying'):
            boards.move(self.board, 'R1', status)
        with self.assertRaisesRegex(BoardError, 'open tasks'):
            boards.move(self.board, 'R1', 'delivered')
        self.advance(item['id'], 'ready', 'running', 'review', 'accepted', 'done')
        with self.assertRaisesRegex(BoardError, 'after evidence'):
            boards.move(self.board, 'R1', 'delivered')
        boards.update(self.board, 'R1', {'after': {'summary': '不再重复', 'pr': '#7'}})
        boards.move(self.board, 'R1', 'delivered')
        with self.assertRaisesRegex(BoardError, 'generated report'):
            boards.move(self.board, 'R1', 'reported')
        boards.report(self.board, 'R1')
        boards.move(self.board, 'R1', 'reported')

    def test_unknown_fields_and_ids_are_rejected(self):
        with self.assertRaisesRegex(BoardError, 'unknown task fields'):
            self.task(owner='me')
        with self.assertRaisesRegex(BoardError, 'unknown id'):
            boards.move(self.board, 'R9', 'planned')
        with self.assertRaisesRegex(BoardError, 'board id'):
            Board('Bad Id', self.directory)


class ReadyTests(BoardFixture):
    def test_ready_fills_free_slots_with_independent_tasks(self):
        first, _ = self.task('A', ('src/a/',))
        self.task('B', ('src/b/',))
        self.task('A2', ('src/a/sub/',))
        self.task('D', ('src/d/',), depends_on=[first['id']])
        self.task('C', ('src/c/',))
        result = boards.ready(self.board.read(), self.directory)
        self.assertEqual(result['free_slots'], 2)
        self.assertEqual([t['id'] for t in result['ready']], ['R1.T1', 'R1.T2'])
        reasons = {w['id']: w['reason'] for w in result['waiting']}
        self.assertIn('scope overlaps', reasons['R1.T3'])
        self.assertEqual(reasons['R1.T4'], 'depends on R1.T1')
        self.assertEqual(reasons['R1.T5'], 'no free slot')

    def test_queued_pr_frees_its_slot_but_keeps_its_scope(self):
        first, _ = self.task('A', ('src/a/',))
        self.task('A2', ('src/a/sub/',))
        self.task('D', ('src/d/',), depends_on=[first['id']])
        self.advance(first['id'], 'ready', 'running', 'review', 'accepted', 'publishing')
        result = boards.ready(self.board.read(), self.directory)
        self.assertEqual(result['free_slots'], 2)
        self.assertEqual([t['id'] for t in result['ready']], ['R1.T3'])
        self.assertIn('scope overlaps', result['waiting'][0]['reason'])

    def test_open_decision_blocks_its_task(self):
        item, _ = self.task()
        boards.add_item(self.board, 'decision', {'question': '方案？', 'blocking': [item['id']]})
        result = boards.ready(self.board.read(), self.directory)
        self.assertEqual(result['ready'], [])
        self.assertEqual(result['waiting'][0]['reason'], 'blocked by an open decision')


class OwnershipTests(BoardFixture):
    def test_worker_handoff_history_survives_capacity_block_and_resume(self):
        item, _ = self.task()
        self.advance(item['id'], 'ready', 'running')
        handoff = {'reason': 'Exploration complete', 'checkpoint': '.local/checkpoints/worker.md',
                   'stopped_evidence': 'Worker acknowledged; command session exited',
                   'successor_agent_id': None}
        boards.update(self.board, item['id'], {'worker': {'agent_id': 'old', 'handoff': handoff}})
        boards.move(self.board, item['id'], 'blocked', note='Native capacity unavailable')
        blocked = self.board.read()['tasks'][0]
        self.assertEqual(blocked['worker']['agent_id'], 'old')
        self.assertIsNone(blocked['worker']['handoff']['successor_agent_id'])
        predecessor = {**blocked['worker'], 'handoff': {**handoff, 'successor_agent_id': 'new'}}
        boards.update(self.board, item['id'], {'worker': {'agent_id': 'new', 'history': [predecessor]}})
        boards.move(self.board, item['id'], 'running')
        task = self.board.read()['tasks'][0]
        self.assertEqual(task['worker']['history'][0]['agent_id'], 'old')
        self.assertEqual(task['worker']['history'][0]['handoff']['successor_agent_id'], 'new')
        self.assertEqual(task['corrections'], 0)
        self.assertEqual(task['owned_scope'], item['owned_scope'])
        self.assertIn('worker new', boards.show(self.board.read()))

    def test_rebinding_requires_explicit_takeover(self):
        boards.bind(self.board, 'claude', 's-1')
        boards.bind(self.board, 'claude', 's-1')
        with self.assertRaisesRegex(BoardError, 'takeover'):
            boards.bind(self.board, 'codex', 't-2')
        self.assertEqual(boards.bind(self.board, 'codex', 't-2', takeover=True)['session_id'], 't-2')

    def test_bind_records_optional_backend_and_surfaces_it_in_show_and_brief(self):
        initial = boards.bind(self.board, 'antigravity', 's-ag-1')
        self.assertNotIn('backend', initial)
        self.assertNotIn('· 后端 ', boards.show(self.board.read()))
        self.assertNotIn('Recorded execution backend:', boards.brief('s-ag-1', self.directory))

        updated = boards.bind(self.board, 'antigravity', 's-ag-1', backend='antigravity-swarm')
        self.assertEqual(updated['backend'], 'antigravity-swarm')
        self.assertIn('· 后端 antigravity-swarm', boards.show(self.board.read()))
        self.assertIn('Recorded execution backend: `antigravity-swarm`', boards.brief('s-ag-1', self.directory))

        # Rebinding the same session without --backend preserves the recorded choice.
        preserved = boards.bind(self.board, 'antigravity', 's-ag-1')
        self.assertEqual(preserved['backend'], 'antigravity-swarm')

        # Updating to explicit opt-out works without --takeover.
        fallback = boards.bind(self.board, 'antigravity', 's-ag-1', backend='subagent')
        self.assertEqual(fallback['backend'], 'subagent')

        # Invalid backend slugs are rejected before mutating the board.
        before = self.board.read()
        for invalid in ('', 'Bad_Backend', 'with space', '-leading'):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(BoardError, 'backend must be'):
                boards.bind(self.board, 'antigravity', 's-ag-1', backend=invalid)
        self.assertEqual(self.board.read(), before)

        # Takeover by a new session without --backend clears the prior backend.
        taken = boards.bind(self.board, 'claude', 's-cl-2', takeover=True)
        self.assertNotIn('backend', taken)
        self.assertNotIn('· 后端 ', boards.show(self.board.read()))

        # Takeover with explicit --backend records the new backend; CLI --backend works end-to-end.
        env = {**os.environ, 'GEWUYOU_BOARDS_DIR': str(self.directory)}
        script = str(Path(boards.__file__))
        result = subprocess.run(
            [sys.executable, script, 'bind', 'ui-quality', '--vendor', 'antigravity',
             '--session', 's-ag-3', '--takeover', '--backend', 'antigravity-swarm'],
            capture_output=True, encoding='utf-8', env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['backend'], 'antigravity-swarm')
        self.assertIn('· 后端 antigravity-swarm', boards.show(self.board.read()))

    def test_overlapping_scope_is_reported_across_boards_for_the_same_member(self):
        self.task(scope=('src/devices/',))
        other = Board('perf', self.directory)
        boards.init(other, '性能')
        boards.add_item(other, 'requirement', {'title': '列表性能'})
        _, conflicts = boards.add_task(other, 'R1', {'objective': '缓存', 'member': 'web',
                                                     'owned_scope': ['src/devices/list.ts']})
        self.assertEqual(conflicts, ['ui-quality:R1.T1'])
        _, separate = boards.add_task(other, 'R1', {'objective': '后端', 'member': 'api',
                                                    'owned_scope': ['src/devices/']})
        self.assertEqual(separate, [])

    def test_overlapping_scope_does_not_conflict_across_distinct_workspaces(self):
        self.task(scope=('src/app.ts',))
        other_ws = Board('other-product', self.directory)
        boards.init(other_ws, '另一产品', workspace='other-lab')
        boards.add_item(other_ws, 'requirement', {'title': '需求'})
        _, cross_conflicts = boards.add_task(other_ws, 'R1', {
            'objective': '改同名文件', 'member': 'web', 'owned_scope': ['src/app.ts'],
        })
        self.assertEqual(cross_conflicts, [])

        same_ws = Board('same-product', self.directory)
        boards.init(same_ws, '同产品另一方向', workspace='lab')
        boards.add_item(same_ws, 'requirement', {'title': '需求'})
        _, same_conflicts = boards.add_task(same_ws, 'R1', {
            'objective': '改同产品文件', 'member': 'web', 'owned_scope': ['src/app.ts'],
        })
        self.assertEqual(same_conflicts, ['ui-quality:R1.T1'])


class ViewTests(BoardFixture):
    def test_show_puts_open_decisions_first(self):
        item, _ = self.task()
        self.advance(item['id'], 'ready', 'running')
        boards.add_item(self.board, 'decision', {'question': '游标还是页码？', 'blocking': [item['id']]})
        lines = boards.show(self.board.read()).splitlines()
        self.assertTrue(lines[2].startswith('需要你决定'))
        self.assertIn('D1 游标还是页码？（阻塞 R1.T1）', lines[3])
        self.assertTrue(any(line.startswith('进行中') for line in lines[4:]))
        boards.decide(self.board, 'D1', '游标')
        self.assertNotIn('需要你决定：', boards.show(self.board.read()))

    def test_report_separates_before_after_and_unverified(self):
        item, _ = self.task()
        boards.update(self.board, item['id'], {'pr': '#7', 'commits': ['def456']})
        boards.update(self.board, 'R1', {'after': {'summary': '第 2 页正确', 'merge_sha': 'fed789'}})
        text = boards.report(self.board, 'R1')
        positions = [text.index(h) for h in ('结论：', '## 之前', '## 改动', '## 之后', '## 验证')]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('结论：待处理（已合并 fed789） · 验收 0/1 通过，1 项未验证或未通过', text)
        self.assertIn('第 2 页重复第 1 页末尾', text[positions[1]:positions[2]])
        self.assertIn('PR #7', text[positions[2]:positions[3]])
        self.assertIn('merge_sha: fed789', text[positions[3]:positions[4]])
        self.assertIn('A1 翻页不重复（agent，passes=None）', text)
        self.assertNotIn('## 遗留', text)
        self.assertTrue(Path(self.board.read()['requirements'][0]['report']['path']).is_file())

    def test_report_pairs_screenshots_side_by_side(self):
        evidence = self.directory / 'tasks' / 'lease' / 'evidence'
        boards.update(self.board, 'R1', {
            'after': {'summary': '第 2 页正确'},
            'comparisons': [{'label': '列表第 2 页', 'before': str(evidence / 'page2.before.png'),
                             'after': str(evidence / 'page 2.after.png'), 'focus': '第 2 页不再重复'}]})
        text = boards.report(self.board, 'R1')
        self.assertIn('| 场景 | 之前 | 之后 |', text)
        self.assertIn('| 列表第 2 页 | ![列表第 2 页 之前](../../tasks/lease/evidence/page2.before.png) '
                      '| ![列表第 2 页 之后](<../../tasks/lease/evidence/page 2.after.png>) |', text)
        self.assertIn('- 列表第 2 页：第 2 页不再重复', text)
        self.assertGreater(text.index('| 场景'), text.index('## 之后'))
        with self.assertRaises(boards.BoardError):
            boards.update(self.board, 'R1', {'comparisons': [{'label': '缺图', 'before': 'a.png'}]})

    def test_statusline_and_brief_follow_the_bound_session(self):
        boards.bind(self.board, 'claude', 's-1')
        payload = {'session_id': 's-1', 'model': {'display_name': 'Opus'}, 'workspace': {'current_dir': '/w/harness'}}
        self.assertEqual(boards.statusline(payload, self.directory),
                         'Opus · harness · 主管[ui-quality@lab] ▶0 审0 ⛔0 ⚠需你0 ✓0')
        self.assertEqual(boards.statusline({**payload, 'session_id': 'other'}, self.directory), 'Opus · harness')
        self.assertIn('board outranks conversation memory', boards.brief('s-1', self.directory))
        self.assertIsNone(boards.brief('other', self.directory))

    def test_statusline_renders_when_board_state_is_unreadable(self):
        (self.directory / 'broken').mkdir()
        (self.directory / 'broken/board.json').write_text('{not json', encoding='utf-8')
        payload = {'session_id': 's-1', 'model': {'display_name': 'Opus'}, 'cwd': '/w/harness'}
        self.assertEqual(boards.statusline(payload, self.directory), 'Opus · harness · 主管[?]')
        env = {**os.environ, 'GEWUYOU_BOARDS_DIR': str(self.directory)}
        result = subprocess.run([sys.executable, str(Path(boards.__file__)), 'statusline'], input='not json',
                                capture_output=True, encoding='utf-8', env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_common_dir_reads_worktree_git_files_without_git(self):
        primary = self.directory / 'primary'
        gitdir = primary / '.git/worktrees/01'
        gitdir.mkdir(parents=True)
        (gitdir / 'commondir').write_text('../..\n', encoding='utf-8')
        linked = self.directory / 'linked'
        linked.mkdir()
        (linked / '.git').write_text(f'gitdir: {gitdir.as_posix()}\n', encoding='utf-8')
        self.assertEqual(boards.common_dir(primary), (primary / '.git').resolve())
        self.assertEqual(boards.common_dir(linked), (primary / '.git').resolve())

    def test_cli_reports_blocked_operations_as_json(self):
        env = {**os.environ, 'GEWUYOU_BOARDS_DIR': str(self.directory)}
        script = str(Path(boards.__file__))
        result = subprocess.run([sys.executable, script, 'move', 'ui-quality', 'R1', 'reported'],
                                capture_output=True, encoding='utf-8', env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['status'], 'blocked')
        listed = subprocess.run([sys.executable, script, 'list'], capture_output=True, encoding='utf-8', env=env)
        self.assertIn('ui-quality: 前端体验优化', listed.stdout)

    def test_close_and_archive_lifecycle_and_guards(self):
        # Empty board closes cleanly without --force.
        empty = Board('empty-dir', self.directory)
        boards.init(empty, '空方向', 'lab', ['web'])
        closed_empty = boards.close(empty, reason='abandoned')
        self.assertEqual(closed_empty['status'], 'closed')
        self.assertEqual(closed_empty['close_reason'], 'abandoned')
        with self.assertRaisesRegex(BoardError, 'mutations are disallowed'):
            boards.add_item(empty, 'requirement', {'title': '新增'})

        # Active board with open requirement/task/decision blocks close without --force.
        item, _ = self.task()
        boards.bind(self.board, 'claude', 's-close')
        boards.add_item(self.board, 'decision', {'question': '待决定'})
        with self.assertRaisesRegex(BoardError, '--force'):
            boards.close(self.board)

        # --force cancels open items & decisions, unbinds statusline/brief, and stops scope conflicts.
        res = boards.close(self.board, reason='superseded', force=True)
        self.assertEqual(res['cancelled'], {'requirements': ['R1'], 'tasks': [item['id']], 'decisions': ['D1']})
        self.assertIsNone(boards.bound('s-close', self.directory))
        self.assertIsNone(boards.brief('s-close', self.directory))
        self.assertIn('[closed]', boards.show(self.board.read()))

        other = Board('next-dir', self.directory)
        boards.init(other, '后续方向', 'lab', ['web'])
        boards.add_item(other, 'requirement', {'title': '新需求'})
        _, conflicts = boards.add_task(other, 'R1', {'objective': '同文件', 'member': 'web', 'owned_scope': ['src/devices/']})
        self.assertEqual(conflicts, [])

        # Archive strips scratch, keeps reports/evidence/board.json, moves to _archived/<id>, stays readable by show.
        (self.board.directory / 'scratch-tmp').mkdir()
        (self.board.directory / 'scratch-tmp/tmp.bin').write_text('tmp', encoding='utf-8')
        (self.board.directory / 'reports').mkdir()
        (self.board.directory / 'reports/R1.md').write_text('# report\n', encoding='utf-8')
        archived = boards.archive(self.board, reason='done')
        self.assertEqual(archived['status'], 'archived')
        self.assertIn('scratch-tmp', archived['removed_scratch'])
        arch_dir = Path(archived['archived_path'])
        self.assertFalse(self.board.directory.exists())
        self.assertTrue((arch_dir / 'board.json').is_file())
        self.assertTrue((arch_dir / 'reports/R1.md').is_file())
        self.assertFalse((arch_dir / 'scratch-tmp').exists())
        self.assertEqual(self.board.read_any()['status'], 'archived')

        # CLI list filters (--open-only, --archived, --all) and show reads archived board.
        env = {**os.environ, 'GEWUYOU_BOARDS_DIR': str(self.directory)}
        script = str(Path(boards.__file__))
        default_list = subprocess.run([sys.executable, script, 'list'], capture_output=True, encoding='utf-8', env=env).stdout
        self.assertNotIn('ui-quality', default_list)
        self.assertIn('empty-dir [closed]', default_list)
        archived_list = subprocess.run([sys.executable, script, 'list', '--archived'], capture_output=True, encoding='utf-8', env=env).stdout
        self.assertIn('ui-quality [archived]', archived_list)
        open_list = subprocess.run([sys.executable, script, 'list', '--open-only'], capture_output=True, encoding='utf-8', env=env).stdout
        self.assertIn('next-dir', open_list)
        self.assertNotIn('empty-dir', open_list)
        shown = subprocess.run([sys.executable, script, 'show', 'ui-quality'], capture_output=True, encoding='utf-8', env=env)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn('[archived]', shown.stdout)


if __name__ == '__main__':
    unittest.main()
