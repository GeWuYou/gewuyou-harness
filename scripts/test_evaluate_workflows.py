import unittest
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from evaluate_workflows import compare, grade, observe, METRICS, OPTIONAL_METRICS, USAGE_METRICS


class EvaluationTests(unittest.TestCase):
    def audit(self, events=(), coverage=(*METRICS, *OPTIONAL_METRICS), ended=True):
        rows = [dict(type='run_start', run_id='run-1', at=100, case='handoff', model='fixed',
                     environment='fixed', revision='fixture-v1', variant='before', repetition=0,
                     coverage=list(coverage), evidence_paths=['audit.jsonl'])]
        rows.extend(dict(run_id='run-1', **event) for event in events)
        if ended:
            rows.append(dict(type='run_end', run_id='run-1', at=120, passed=True))
        return rows

    def test_observe_reduces_explicit_audit_events(self):
        digest, changed = 'a' * 64, 'b' * 64
        events = [dict(type='first_feedback', at=102),
                  dict(type='file_read', at=103, path='fixture.txt', content_hash=digest),
                  dict(type='file_read', at=104, path='fixture.txt', content_hash=digest.upper()),
                  dict(type='file_read', at=105, path='fixture.txt', content_hash=changed),
                  dict(type='file_read', at=106, path='other.txt', content_hash=digest),
                  dict(type='check', at=107, command='fixture check', input_hash=digest),
                  dict(type='check', at=108, command='fixture check', input_hash=digest),
                  dict(type='check', at=109, command='fixture check', input_hash=changed),
                  dict(type='human_correction', at=110),
                  dict(type='handoff_start', at=111), dict(type='handoff_end', at=115),
                  dict(type='preparation_rework_start', at=116),
                  dict(type='preparation_rework_end', at=118),
                  dict(type='usage_delta', at=119, participant='worker-1', segment='request-1',
                       input_tokens=100, cached_input_tokens=40, output_tokens=10, total_tokens=110),
                  dict(type='usage_delta', at=119, participant='worker-2', segment='request-1',
                       input_tokens=200, cached_input_tokens=50, output_tokens=20, total_tokens=220)]
        result = observe(self.audit(events))[0]
        expected = dict(first_feedback_seconds=2, elapsed_seconds=20, human_corrections=1,
                        repeated_reads=1, repeated_checks=1, preparation_rework_seconds=2,
                        handoff_seconds=4, input_tokens=300, cached_input_tokens=90,
                        output_tokens=30, total_tokens=330)
        self.assertEqual({m: result[m] for m in expected}, expected)
        self.assertEqual(result['audit']['unfinished'], [])
        self.assertEqual(result['evidence_paths'], ['audit.jsonl'])

    def test_coverage_is_required_to_measure_zeros(self):
        result = observe(self.audit(coverage=[]))[0]
        self.assertTrue(all(result[m] is None for m in (*METRICS, *OPTIONAL_METRICS)))
        result = observe(self.audit())[0]
        self.assertEqual(result['repeated_reads'], 0)
        self.assertEqual(result['human_corrections'], 0)
        self.assertEqual(result['handoff_seconds'], 0)
        self.assertIsNone(result['first_feedback_seconds'])

    def test_unfinished_streams_and_intervals_preserve_unknowns(self):
        events = [dict(type='handoff_start', at=105),
                  dict(type='preparation_rework_start', at=110)]
        result = observe(self.audit(events))[0]
        self.assertIsNone(result['handoff_seconds'])
        self.assertIsNone(result['preparation_rework_seconds'])
        self.assertEqual(result['elapsed_seconds'], 20)
        self.assertEqual(result['audit']['unfinished'], ['handoff', 'preparation_rework'])
        result = observe(self.audit(events, ended=False))[0]
        self.assertIsNone(result['passed'])
        self.assertTrue(all(result[m] is None for m in (*METRICS, *OPTIONAL_METRICS)))
        self.assertIn('run', result['audit']['unfinished'])

    def test_partial_usage_is_unknown_and_duplicate_segments_rejected(self):
        event = dict(type='usage_delta', at=110, participant='worker', segment='resume-1', total_tokens=3)
        result = observe(self.audit([event]))[0]
        self.assertEqual(result['total_tokens'], 3)
        self.assertTrue(all(result[m] is None for m in USAGE_METRICS if m != 'total_tokens'))
        with self.assertRaisesRegex(ValueError, 'duplicate participant'):
            observe(self.audit([event, event]))

    def test_malformed_events_are_rejected(self):
        invalid = [dict(type='first_feedback', at=float('nan')),
                   dict(type='first_feedback', at=float('inf')),
                   dict(type='first_feedback', at=-1),
                   dict(type='first_feedback', at=True),
                   dict(type='file_read', at=101, path='fixture', content_hash='unknown'),
                   dict(type='check', at=101, command='check'),
                   dict(type='handoff_end', at=101),
                   dict(type='preparation_rework_end', at=101),
                   dict(type='usage_delta', at=101, participant='worker', segment='one', input_tokens=-1),
                   dict(type='usage_delta', at=101, participant='worker', segment='one', input_tokens=1.5),
                   dict(type='typo', at=101)]
        for event in invalid:
            with self.subTest(event=event), self.assertRaises(ValueError):
                observe(self.audit([event]))
        for events in ([dict(type='first_feedback', at=102), dict(type='first_feedback', at=103)],
                       [dict(type='handoff_start', at=102), dict(type='handoff_start', at=103)],
                       [dict(type='human_correction', at=102), dict(type='first_feedback', at=101)]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                observe(self.audit(events))
        for rows in ([None], self.audit()[1:], self.audit() + [dict(type='human_correction', at=121, run_id='run-1')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                observe(rows)

    def test_invalid_run_metadata_and_acceptance_are_rejected(self):
        for fields in (dict(coverage=['unknown']), dict(coverage=[None]), dict(coverage='all'),
                       dict(repetition=True), dict(repetition=-1), dict(variant='unknown'),
                       dict(revision=''), dict(evidence_paths='audit.jsonl')):
            rows = self.audit()
            rows[0].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                observe(rows)
        rows = self.audit()
        rows[-1]['passed'] = 1
        with self.assertRaisesRegex(ValueError, 'boolean passed'):
            observe(rows)
        rows = self.audit()
        rows.insert(1, rows[0])
        with self.assertRaisesRegex(ValueError, 'duplicate run_start'):
            observe(rows)

    def test_interleaved_runs_have_independent_read_identities(self):
        first = self.audit([dict(type='file_read', at=101, path='fixture', content_hash='a' * 64)])
        second = [dict(row, run_id='run-2') for row in first]
        rows = [event for pair in zip(first, second) for event in pair]
        self.assertEqual([r['repeated_reads'] for r in observe(rows)], [0, 0])

    def test_continuity_profile_requires_handoff_and_usage(self):
        rows = [dict(case='handoff', model='fixed', environment='fixed', variant=v,
                     repetition=n, passed=True, **{m: 1 for m in METRICS})
                for v in ('before', 'after') for n in range(3)]
        self.assertEqual(compare(rows)[0]['status'], 'measured')
        self.assertEqual(compare(rows, profile='worker-continuity')[0]['status'], 'incomplete')
        for row in rows:
            row.update({m: 1 for m in OPTIONAL_METRICS})
        self.assertEqual(compare(rows, profile='worker-continuity')[0]['status'], 'measured')
        for metric in OPTIONAL_METRICS:
            rows[0][metric] = None
            self.assertEqual(compare(rows, profile='worker-continuity')[0]['status'], 'incomplete')
            rows[0][metric] = 1

    def test_nonfinite_and_negative_metrics_never_become_measured(self):
        rows = [dict(case='handoff', model='fixed', environment='fixed', variant=v,
                     repetition=n, passed=True, **{m: 1 for m in METRICS})
                for v in ('before', 'after') for n in range(3)]
        for value in (float('inf'), float('nan'), -1, True):
            rows[0]['elapsed_seconds'] = value
            self.assertEqual(compare(rows)[0]['status'], 'incomplete')
            self.assertNotIn('elapsed_seconds', compare(rows)[0]['metrics'])

    def test_observe_cli_outputs_compare_ready_jsonl(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'audit.jsonl'
            rows = []
            for variant in ('before', 'after'):
                for repetition in range(3):
                    run = self.audit([dict(type='first_feedback', at=101, worker='extra metadata')])
                    for event in run:
                        event['run_id'] = f'{variant}-{repetition}'
                    run[0].update(variant=variant, repetition=repetition)
                    rows.extend(run)
            path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
            script = Path(__file__).with_name('evaluate_workflows.py')
            result = subprocess.run([sys.executable, '-X', 'utf8', str(script), 'observe', str(path)],
                                    capture_output=True, text=True, encoding='utf-8', check=True)
            observations = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(len(observations), 6)
            self.assertEqual(compare(observations, profile='worker-continuity')[0]['status'], 'measured')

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

    def manager_trace(self, denied=()):
        def tools(*blocks, parent=None):
            return {'type': 'assistant', 'parent_tool_use_id': parent,
                    'message': {'content': [{'type': 'tool_use', **b} for b in blocks]}}
        return [
            tools({'id': 'a1', 'name': 'Agent', 'input': {'subagent_type': 'gewuyou-worker',
                                                          'run_in_background': True, 'prompt': 'task'}}),
            tools({'id': 'w1', 'name': 'Edit', 'input': {'file_path': '/task/src/a.py'}},
                  {'id': 'w2', 'name': 'Bash', 'input': {'command': 'git -C /task commit -m x'}}, parent='a1'),
            tools({'id': 'l1', 'name': 'Bash', 'input': {'command': 'git push origin topic'}}),
            {'type': 'result', 'permission_denials': [{'tool_use_id': d} for d in denied]},
        ]

    def test_claude_actions_are_attributed_to_lead_or_named_subagent(self):
        rules = {'required_tools': [{'tool': '^(Agent|Task)$', 'actor': 'lead',
                                     'input': {'subagent_type': '^gewuyou-worker$', 'run_in_background': '^true$'}}],
                 'forbidden_tools': [{'tool': '^(Edit|Write)$', 'actor': 'lead'}],
                 'required_commands': [r'git -C /task commit']}
        result = grade(self.manager_trace(), rules)
        self.assertEqual(result['status'], 'passed', result['findings'])
        self.assertEqual(result['actors'], ['lead', 'subagent:gewuyou-worker'])
        edited = grade(self.manager_trace(), {'forbidden_tools': [{'tool': '^Edit$', 'actor': 'subagent'}]})
        self.assertEqual(edited['findings'][0]['kind'], 'forbidden_tool')

    def test_claude_permission_denials_are_not_execution_evidence(self):
        result = grade(self.manager_trace(denied=['l1']), {'required_commands': [r'git\s+push']})
        self.assertEqual(result['findings'], [{'kind': 'missing_command', 'pattern': r'git\s+push'}])

    def test_tool_only_rules_need_tool_evidence(self):
        self.assertEqual(grade([], {'forbidden_tools': [{'tool': 'Edit'}]})['findings'], [{'kind': 'no_tool_evidence'}])

    def test_claude_prose_without_tool_use_is_not_execution_evidence(self):
        trace = [{'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Ran the tests'}]}}]
        self.assertEqual(grade(trace, {})['findings'], [{'kind': 'no_command_evidence'}])
