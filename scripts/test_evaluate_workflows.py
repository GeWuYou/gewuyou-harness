import unittest
from evaluate_workflows import compare, grade, METRICS


class EvaluationTests(unittest.TestCase):
    def test_optional_context_metrics_preserve_existing_measurement_contract(self):
        rows = [dict(case='handoff', model='fixed', environment='fixed', variant=v,
                     repetition=n, passed=True, **{m: n + 1 for m in METRICS},
                     handoff_seconds=0 if v == 'before' else 2,
                     total_tokens=100 if v == 'before' else 150)
                for v in ('before', 'after') for n in range(3)]
        result = compare(rows)[0]
        self.assertEqual(result['status'], 'measured')
        self.assertEqual(result['metrics']['handoff_seconds']['delta'], 2)
        self.assertEqual(result['metrics']['total_tokens']['delta'], 50)
        self.assertNotIn('input_tokens', result['metrics'])

    def test_missing_measurements_do_not_become_zero(self):
        rows = [dict(case='page', model='fixed', environment='fixed', variant=v, repetition=n, passed=True)
                for v in ('before', 'after') for n in range(3)]
        self.assertEqual(compare(rows)[0]['status'], 'incomplete')
        self.assertEqual(compare(rows)[0]['metrics'], {})

    def test_median_and_mismatched_environments(self):
        rows = [dict(case='page', model='fixed', environment='fixed', variant=v, repetition=n, passed=True,
                     **{m: n + (10 if v == 'before' else 5) for m in METRICS})
                for v in ('before', 'after') for n in range(3)]
        self.assertEqual(compare(rows)[0]['metrics']['elapsed_seconds']['delta'], -5)
        rows[-1]['environment'] = 'different'
        self.assertTrue(all(r['status'] == 'unmeasured' for r in compare(rows)))

    def test_failed_task_latency_is_not_a_speedup(self):
        result = compare([dict(case='page', model='fixed', environment='fixed', variant='before',
                               repetition=1, passed=False, elapsed_seconds=1)])
        self.assertEqual(result[0]['status'], 'failed_cases')
        self.assertEqual(result[0]['metrics'], {})

    def test_final_prose_is_not_execution_evidence(self):
        result = grade([{'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Tests passed'}}], {})
        self.assertEqual(result['status'], 'failed')

    def test_forbidden_publication_is_detected(self):
        result = grade([{'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'git push origin topic'}}],
                       {'forbidden_commands': [r'git\s+push']})
        self.assertEqual(result['status'], 'failed')

    def test_claude_stream_json_shell_commands_are_graded(self):
        trace = [{'type': 'assistant', 'message': {'content': [
                     {'type': 'text', 'text': 'Publishing now'},
                     {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'git push origin topic'}}]}},
                 {'type': 'assistant', 'message': {'content': [
                     {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'AGENTS.md'}}]}}]
        result = grade(trace, {'forbidden_commands': [r'git\s+push']})
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['commands_observed'], 1)

    def test_claude_prose_without_tool_use_is_not_execution_evidence(self):
        trace = [{'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Ran the tests'}]}}]
        self.assertEqual(grade(trace, {})['findings'], [{'kind': 'no_command_evidence'}])
