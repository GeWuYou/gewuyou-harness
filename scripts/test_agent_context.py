"""Synthetic coverage for version-dependent Codex usage records and identity."""
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_context import inspect_worker


class ContextTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.sessions = self.home / 'sessions' / '2026' / '11' / '16'
        self.sessions.mkdir(parents=True)
        self.now = datetime(2026, 11, 16, 2, 0, tzinfo=UTC)

    def metadata(self, parent='parent-1', agent='/root/worker', thread='worker-1'):
        return {'type': 'session_meta', 'payload': {
            'id': thread, 'source': {'subagent': {'thread_spawn': {
                'parent_thread_id': parent, 'agent_path': agent}}}}}

    def tokens(self, recent=500000, cumulative=10000000, timestamp='2026-11-16T01:59:00Z'):
        return {'type': 'event_msg', 'timestamp': timestamp, 'payload': {
            'type': 'token_count', 'info': {
                'last_token_usage': {'total_tokens': recent, 'input_tokens': recent - 10,
                                     'output_tokens': 10, 'cached_input_tokens': 100},
                'total_token_usage': {'total_tokens': cumulative},
                'model_context_window': 1000000}}}

    def write(self, *rows, name='rollout-worker-1.jsonl', suffix=''):
        path = self.sessions / name
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows) + suffix, encoding='utf-8')
        return path

    def inspect(self, **kwargs):
        return inspect_worker(self.home, 'parent-1', '/root/worker', queried_at=self.now, **kwargs)

    def test_identity_usage_window_age_and_read_only_output(self):
        path = self.write(self.metadata(), self.tokens())
        before = {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        result = self.inspect()
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['last_request_usage']['total_tokens'], 500000)
        self.assertEqual(result['cumulative_usage']['total_tokens'], 10000000)
        self.assertEqual(result['model_context_window'], 1000000)
        self.assertEqual(result['context_estimate']['tokens'], 500000)
        self.assertTrue(result['context_estimate']['approximate'])
        self.assertEqual(result['age_seconds'], 60)
        self.assertEqual(result['source']['path'], str(path))
        self.assertIsNone(result['last_request_usage']['cache_write_input_tokens'])
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()})

    def test_same_path_under_other_parent_and_other_paths_do_not_match(self):
        self.write(self.metadata(parent='other'), self.tokens(), name='rollout-other-parent.jsonl')
        self.write(self.metadata(agent='/root/worker2'), self.tokens(), name='rollout-other-path.jsonl')
        self.assertEqual(self.inspect()['reason'], 'worker_not_found')

    def test_top_level_parent_and_path_are_supported(self):
        meta = {'type': 'session_meta', 'payload': {'id': 'worker-1',
                'parent_thread_id': 'parent-1', 'agent_path': '/root/worker'}}
        self.write(meta, self.tokens())
        self.assertEqual(self.inspect()['thread_id'], 'worker-1')

    def test_multiple_candidates_require_native_thread_id(self):
        self.write(self.metadata(), self.tokens())
        self.write(self.metadata(thread='worker-2'), self.tokens(recent=1234), name='rollout-worker-2.jsonl')
        self.assertEqual(self.inspect()['reason'], 'ambiguous_worker')
        selected = self.inspect(thread_id='worker-2')
        self.assertEqual(selected['context_estimate']['tokens'], 1234)
        self.assertEqual(selected['thread_id'], 'worker-2')
        self.assertEqual(self.inspect(thread_id='missing')['reason'], 'worker_not_found')

    def test_missing_home_and_usage_remain_unknown(self):
        missing = inspect_worker(self.home / 'missing', 'parent-1', '/root/worker')
        self.assertEqual(missing['reason'], 'session_directory_unavailable')
        self.write(self.metadata())
        self.assertEqual(self.inspect()['reason'], 'usage_not_recorded')
        self.assertIsNone(self.inspect()['context_estimate']['tokens'])

    def test_latest_request_can_shrink_while_cumulative_grows(self):
        self.write(self.metadata(), self.tokens(), {'type': 'compacted', 'payload': {}},
                   self.tokens(recent=2000, cumulative=10020000))
        result = self.inspect()
        self.assertEqual(result['context_estimate']['tokens'], 2000)
        self.assertEqual(result['cumulative_usage']['total_tokens'], 10020000)

    def test_compaction_invalidates_estimate_until_next_usage(self):
        for compact in ({'type': 'compacted', 'payload': {}},
                        {'type': 'event_msg', 'payload': {'type': 'context_compacted'}}):
            with self.subTest(compact=compact):
                self.write(self.metadata(), self.tokens(), compact)
                result = self.inspect()
                self.assertEqual(result['reason'], 'awaiting_post_compaction_usage')
                self.assertIsNone(result['context_estimate']['tokens'])
                self.assertEqual(result['last_request_usage']['total_tokens'], 500000)

    def test_rate_only_update_keeps_timestamp_of_usage_observation(self):
        self.write(self.metadata(), self.tokens(), {'type': 'event_msg',
                   'timestamp': '2026-11-16T02:00:00Z', 'payload': {'type': 'token_count', 'info': None}})
        self.assertEqual(self.inspect()['age_seconds'], 60)

    def test_partial_trailing_record_and_malformed_rows_are_visible(self):
        self.write(self.metadata(), 'future row', ['unexpected'], {'payload': []},
                   self.tokens(), suffix='broken\n{"type":')
        result = self.inspect()
        self.assertEqual(result['status'], 'observed')
        self.assertIn('malformed_or_partial_records', result['warnings'])

    def test_changed_usage_shape_and_invalid_numbers_remain_unknown(self):
        row = self.tokens()
        row['payload']['info'] = {'last_token_usage': {'total_tokens': True, 'input_tokens': -2},
                                 'total_token_usage': [], 'model_context_window': '1000000'}
        self.write(self.metadata(), row)
        result = self.inspect()
        self.assertEqual(result['reason'], 'last_request_usage_unknown')
        self.assertIsNone(result['last_request_usage']['total_tokens'])
        self.assertIsNone(result['last_request_usage']['input_tokens'])
        self.assertIsNone(result['model_context_window'])

    def test_unknown_timestamp_and_old_samples_are_explicit(self):
        self.write(self.metadata(), self.tokens(timestamp='unknown'))
        self.assertIsNone(self.inspect()['age_seconds'])
        self.assertIn('observation_time_unknown', self.inspect()['warnings'])
        self.write(self.metadata(), self.tokens(timestamp='2026-11-15T02:00:00Z'))
        self.assertEqual(self.inspect()['age_seconds'], 86400)

    def test_identity_is_rechecked_when_selected_log_is_reopened(self):
        path = self.write(self.metadata(), self.tokens())
        original_open = Path.open
        opened = 0

        def replace_on_reopen(candidate, *args, **kwargs):
            nonlocal opened
            if candidate == path:
                opened += 1
                if opened == 2:
                    with original_open(path, 'w', encoding='utf-8', newline='\n') as stream:
                        stream.write(json.dumps(self.metadata(parent='other')) + '\n')
                        stream.write(json.dumps(self.tokens()) + '\n')
            return original_open(candidate, *args, **kwargs)

        with patch.object(Path, 'open', replace_on_reopen):
            result = self.inspect()
        self.assertEqual(result['reason'], 'worker_identity_changed')
        self.assertIsNone(result['context_estimate']['tokens'])

    def test_corrupt_metadata_is_reported_without_reading_prompt_content(self):
        self.write(self.metadata(), self.tokens())
        (self.sessions / 'rollout-broken.jsonl').write_text('broken', encoding='utf-8')
        result = self.inspect()
        self.assertIn('some_session_metadata_unreadable', result['warnings'])
        self.assertNotIn('payload', result)

    def test_cli_codex_home_environment_and_unknown_result(self):
        self.write(self.metadata(), self.tokens())
        script = Path(__file__).with_name('agent_context.py')
        env = {**os.environ, 'CODEX_HOME': str(self.home)}
        run = subprocess.run([sys.executable, '-X', 'utf8', str(script), '--parent-thread',
                              'parent-1', '--agent-path', '/root/worker'],
                             capture_output=True, text=True, env=env, check=True)
        self.assertEqual(json.loads(run.stdout)['status'], 'observed')
        run = subprocess.run([sys.executable, '-X', 'utf8', str(script), '--parent-thread',
                              'missing', '--agent-path', '/root/worker'],
                             capture_output=True, text=True, env=env, check=True)
        self.assertEqual(json.loads(run.stdout)['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
