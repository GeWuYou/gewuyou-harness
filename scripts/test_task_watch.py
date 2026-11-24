"""Task watch contracts, persistent recovery and literal command execution."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from platform_support import file_lock
from task_state import atomic_json
from task_watch import Watch, WatchError, main


class TaskWatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='task watch 测试 ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.spec_path = self.root / 'task.json'
        self.target = {'provider': 'fixture', 'repository': 'repo', 'pr': 7, 'head': 'abc123'}
        self.spec = {'id': 'fixture-1', 'owner': 'native-owner', 'target': self.target,
                     'cwd': str(self.root), 'probe': [sys.executable, '-c', 'pass'],
                     'notify': [sys.executable, '-c', 'pass'], 'interval_seconds': 0.001,
                     'timeout_seconds': 3, 'command_timeout_seconds': 1}
        self.save_spec()

    def save_spec(self):
        self.spec_path.write_text(json.dumps(self.spec), encoding='utf-8')

    def watch(self):
        return Watch(self.spec_path)

    def snapshot(self, status='completed', target=None):
        return {'returncode': 0, 'stderr_present': False,
                'output': {'target': self.target if target is None else target, 'status': status}}

    def complete(self, status='completed'):
        watch = self.watch()
        with patch.object(watch, 'command', side_effect=[self.snapshot(status), {'returncode': 0}]):
            state = watch.run()
        return watch, state

    def test_pending_then_completed_notifies_after_result_persisted(self):
        watch = self.watch()
        calls = []
        def command(argv, timeout, read_output=False):
            calls.append(read_output)
            if read_output:
                return self.snapshot('pending' if len(calls) == 1 else 'completed')
            event = json.loads(watch.result_path.read_text(encoding='utf-8'))
            self.assertEqual(event['target'], self.target)
            self.assertEqual(event['owner'], self.spec['owner'])
            self.assertEqual(watch.status()['notification']['status'], 'in_flight')
            return {'returncode': 0}
        with patch.object(watch, 'command', side_effect=command):
            state = watch.run()
        self.assertEqual(calls, [True, True, False])
        self.assertEqual(state['notification']['status'], 'submitted')
        self.assertEqual(state['attempts'], 2)

    def test_failure_is_terminal_event(self):
        _, state = self.complete('failed')
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(state['notification']['status'], 'submitted')

    def test_changed_head_supersedes_original_target(self):
        watch = self.watch()
        changed = {**self.target, 'head': 'new-head'}
        with patch.object(watch, 'command', side_effect=[self.snapshot(target=changed), {'returncode': 0}]):
            state = watch.run()
        self.assertEqual(state['status'], 'superseded')
        event = json.loads(watch.result_path.read_text(encoding='utf-8'))
        self.assertEqual(event['target'], self.target)
        self.assertEqual(event['reason'], 'probe_target_changed')

    def test_target_comparison_preserves_json_types(self):
        watch = self.watch()
        changed = {**self.target, 'pr': 7.0}
        with patch.object(watch, 'command', side_effect=[self.snapshot(target=changed), {'returncode': 0}]):
            self.assertEqual(watch.run()['status'], 'superseded')

    def test_invalid_snapshot_or_missing_evidence_never_passes(self):
        for output in [None, {}, {'target': self.target}, {'target': self.target, 'status': 'success'}, {'target': self.target, 'status': []}]:
            with self.subTest(output=output):
                path = self.root / (str(len(list(self.root.iterdir()))) + '.json')
                path.write_text(json.dumps(self.spec), encoding='utf-8')
                watch = Watch(path)
                with patch.object(watch, 'command', side_effect=[{'returncode': 0, 'output': output}, {'returncode': 0}]):
                    self.assertEqual(watch.run()['status'], 'error')

    def test_command_failure_not_success_and_raw_logs_are_not_saved(self):
        watch = self.watch()
        with patch.object(watch, 'command', side_effect=[{'returncode': 3, 'output': 'sensitive'}, {'returncode': 0}]):
            state = watch.run()
        self.assertEqual(state['status'], 'error')
        self.assertNotIn('sensitive', watch.state_path.read_text(encoding='utf-8'))
        self.assertNotIn('sensitive', watch.result_path.read_text(encoding='utf-8'))

    def test_deadline_survives_restart(self):
        watch = self.watch()
        state = watch.initialize()
        deadline = state['deadline']
        state['deadline'] = time.time() - 1
        watch.write(state)
        resumed = self.watch()
        with patch.object(resumed, 'command', return_value={'returncode': 0}) as command:
            result = resumed.run()
        self.assertEqual(result['status'], 'timed_out')
        self.assertEqual(command.call_count, 1)
        self.assertLess(result['deadline'], deadline)

    def test_empty_ci_run_list_can_remain_pending_until_deadline(self):
        watch = self.watch()
        watch.initialize()
        def command(argv, timeout, read_output=False):
            if read_output:
                state = watch.status()
                state['deadline'] = time.time() - 1
                watch.write(state)
                return self.snapshot('pending')
            return {'returncode': 0}
        with patch.object(watch, 'command', side_effect=command):
            self.assertEqual(watch.run()['status'], 'timed_out')

    def test_terminal_restart_does_not_probe_or_notify_again(self):
        watch, state = self.complete()
        with patch.object(watch, 'command') as command:
            resumed = watch.run()
        command.assert_not_called()
        self.assertEqual(resumed['event_id'], state['event_id'])

    def test_interrupted_before_dispatch_reuses_retained_result(self):
        watch = self.watch()
        watch.initialize()
        event = {'event_id': 'persisted-event', 'id': self.spec['id'], 'owner': self.spec['owner'],
                 'target': self.target, 'status': 'failed', 'observed_at': 'fixture'}
        atomic_json(watch.result_path, event)
        with patch.object(watch, 'command', return_value={'returncode': 0}) as command:
            state = watch.run()
        self.assertEqual(command.call_count, 1)
        self.assertEqual(state['event_id'], 'persisted-event')
        self.assertEqual(state['notification']['status'], 'submitted')

    def test_interrupted_notification_is_retained_until_explicit_retry(self):
        watch = self.watch()
        watch.initialize()
        state = watch.finish('completed')
        state['notification'] = {'status': 'in_flight', 'attempts': 1}
        watch.write(state)
        with patch.object(watch, 'command', return_value={'returncode': 0}) as command:
            resumed = watch.run()
            command.assert_not_called()
            retried = watch.run(retry_notify=True)
        self.assertEqual(resumed['event_id'], retried['event_id'])
        self.assertEqual(retried['notification']['attempts'], 2)

    def test_notify_failure_retry_does_not_repeat_probe(self):
        watch = self.watch()
        with patch.object(watch, 'command', side_effect=[self.snapshot(), {'returncode': 1}]):
            failed = watch.run()
        with patch.object(watch, 'command', return_value={'returncode': 0}) as command:
            retried = watch.run(retry_notify=True)
        self.assertEqual(command.call_count, 1)
        self.assertEqual(failed['event_id'], retried['event_id'])
        self.assertEqual(retried['notification']['status'], 'submitted')

    def test_queue_warning_requires_receiver_ack(self):
        watch = self.watch()
        with patch.object(watch, 'command', side_effect=[self.snapshot(), {'returncode': 0, 'stderr_present': True}]):
            state = watch.run()
        self.assertEqual(state['notification']['status'], 'submitted')
        self.assertTrue(state['notification']['stderr_present'])
        with self.assertRaises(WatchError):
            watch.acknowledge('wrong', self.spec['owner'])
        with self.assertRaises(WatchError):
            watch.acknowledge(state['event_id'], 'wrong-owner')
        ack = watch.acknowledge(state['event_id'], self.spec['owner'])
        self.assertEqual(ack['notification']['status'], 'acknowledged')
        with patch.object(watch, 'command') as command:
            watch.run(retry_notify=True)
        command.assert_not_called()

    def test_fast_receiver_ack_is_not_overwritten_by_sender(self):
        watch = self.watch()
        def command(argv, timeout, read_output=False):
            if read_output:
                return self.snapshot()
            state = watch.status()
            watch.acknowledge(state['event_id'], self.spec['owner'])
            return {'returncode': 0}
        with patch.object(watch, 'command', side_effect=command):
            self.assertEqual(watch.run()['notification']['status'], 'acknowledged')

    def test_sleep_boundary_never_passes_negative_duration(self):
        self.spec['interval_seconds'] = 60
        self.spec['timeout_seconds'] = 100
        self.save_spec()
        watch = self.watch()
        with patch.object(watch, 'command', side_effect=[self.snapshot('pending'), self.snapshot(), {'returncode': 0}]), \
                patch('task_watch.time.monotonic', side_effect=[1, 1, 60.99, 61.1, 61.2]), \
                patch('task_watch.time.sleep') as sleep:
            state = watch.run()
        self.assertEqual(state['status'], 'completed')
        sleep.assert_called_once_with(0)

    def test_cancel_preserves_terminal_event_from_crash_gap(self):
        watch = self.watch()
        watch.initialize()
        event = {'event_id': 'completed-before-crash', 'id': self.spec['id'],
                 'owner': self.spec['owner'], 'target': self.target,
                 'status': 'completed', 'observed_at': 'fixture'}
        atomic_json(watch.result_path, event)
        state = watch.cancel()
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['event_id'], event['event_id'])
        self.assertEqual(json.loads(watch.result_path.read_text(encoding='utf-8')), event)

    def test_cancellation_while_probing_preserves_cancel_event(self):
        watch = self.watch()
        def command(argv, timeout, read_output=False):
            if read_output:
                watch.cancel()
                return self.snapshot()
            return {'returncode': 0}
        with patch.object(watch, 'command', side_effect=command):
            state = watch.run()
        self.assertEqual(state['status'], 'cancelled')
        self.assertEqual(state['notification']['status'], 'submitted')

    def test_duplicate_runner_is_rejected(self):
        watch = self.watch()
        with file_lock(watch.directory / 'runner.lock', blocking=False):
            with self.assertRaisesRegex(WatchError, 'active runner'):
                watch.run()
        self.assertFalse(watch.state_path.exists())

    def test_changed_spec_cannot_rebind_existing_watch(self):
        self.watch().initialize()
        self.spec['target']['head'] = 'new-head'
        self.save_spec()
        with self.assertRaisesRegex(WatchError, 'spec changed'):
            self.watch().status()

    def test_validation_rejects_invalid_bounds_and_argv(self):
        for name, value in [('timeout_seconds', 0), ('interval_seconds', float('inf')),
                            ('command_timeout_seconds', True), ('probe', 'shell text'), ('notify', [])]:
            with self.subTest(name=name):
                original = self.spec[name]
                self.spec[name] = value
                self.save_spec()
                with self.assertRaises((WatchError, ValueError)):
                    self.watch()
                self.spec[name] = original

    def test_real_subprocess_and_literal_notify_arguments(self):
        probe = self.root / 'probe.py'
        probe.write_text('import json\nprint(json.dumps(' + repr({'target': self.target, 'status': 'completed'}) + '))\n', encoding='utf-8')
        notify = self.root / 'notify.py'
        notify.write_text('import json, pathlib, sys\npathlib.Path("received.json").write_text(json.dumps(sys.argv[1:]), encoding="utf-8")\n', encoding='utf-8')
        literal = '$(echo secret); & calc | `whoami`'
        self.spec['probe'] = [sys.executable, str(probe)]
        self.spec['notify'] = [sys.executable, str(notify), '{event_id}', '{result_path}', '{owner}', literal]
        self.save_spec()
        watch = self.watch()
        state = watch.run()
        received = json.loads((self.root / 'received.json').read_text(encoding='utf-8'))
        self.assertEqual(received, [state['event_id'], str(watch.result_path), self.spec['owner'], literal])
        self.assertEqual(state['notification']['status'], 'submitted')

    def test_malformed_state_is_reported(self):
        watch = self.watch()
        watch.initialize()
        atomic_json(watch.state_path, [])
        with self.assertRaisesRegex(WatchError, 'retained watch state'):
            watch.status()

    def test_subprocess_timeout_and_output_bounds(self):
        watch = self.watch()
        result = watch.command([sys.executable, '-c', 'import time; time.sleep(5)'], .05)
        self.assertEqual(result, {'error': 'command_timeout'})
        result = watch.command([sys.executable, '-c', 'print("x" * 70000)'], 3, read_output=True)
        self.assertEqual(result, {'error': 'probe_output_too_large'})
        result = watch.command([sys.executable, '-c', 'print("invalid")'], 3, read_output=True)
        self.assertEqual(result, {'error': 'invalid_probe_json'})

    def test_main_cli_routes_actions_and_sanitizes_os_errors(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(['status', str(self.spec_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())['status'], 'not_started')

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(['ack', str(self.spec_path)])
        self.assertEqual(code, 1)
        self.assertIn('--event and --owner', json.loads(stdout.getvalue())['error'])

        stdout = io.StringIO()
        with patch('task_watch.Watch.status', side_effect=OSError('/secret/host/path')), \
                contextlib.redirect_stdout(stdout):
            code = main(['status', str(self.spec_path)])
        self.assertEqual(code, 1)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload['error'], 'Cannot read or persist watch data')
        self.assertNotIn('/secret', json.dumps(payload))


if __name__ == '__main__':
    unittest.main()
