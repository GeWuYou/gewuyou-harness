#!/usr/bin/env python3
"""Explicit offline workflow measurement and command-event grading; never launches agents."""
import argparse
import json
import math
from pathlib import Path
import re
import statistics

METRICS = ('first_feedback_seconds', 'elapsed_seconds', 'human_corrections',
           'repeated_reads', 'repeated_checks', 'preparation_rework_seconds')
OPTIONAL_METRICS = ('handoff_seconds', 'input_tokens', 'cached_input_tokens',
                    'output_tokens', 'total_tokens')
USAGE_METRICS = OPTIONAL_METRICS[1:]
PROFILES = {'default': METRICS, 'worker-continuity': (*METRICS, *OPTIONAL_METRICS)}


def nonnegative_number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def compare(samples, profile='default'):
    required_metrics = PROFILES[profile]
    groups = {}
    for sample in samples:
        key = (sample['case'], sample['model'], sample['environment'])
        variant = sample['variant']
        if variant not in {'before', 'after'}:
            raise ValueError('variant must be before or after')
        groups.setdefault(key, {}).setdefault(variant, []).append(sample)
    output = []
    for key, variants in groups.items():
        result = dict(zip(('case', 'model', 'environment'), key), status='unmeasured', metrics={})
        if any(s.get('passed') is False for rows in variants.values() for s in rows):
            result['status'] = 'failed_cases'
            output.append(result)
            continue
        complete = all(len(variants.get(v, [])) == 3 and len({s['repetition'] for s in variants[v]}) == 3
                       and all(s.get('passed') is True for s in variants[v])
                       for v in ('before', 'after'))
        if complete:
            for metric in (*METRICS, *OPTIONAL_METRICS):
                values = {v: [s.get(metric) for s in variants[v]] for v in ('before', 'after')}
                if all(nonnegative_number(x) for vs in values.values() for x in vs):
                    medians = {v: statistics.median(values[v]) for v in values}
                    result['metrics'][metric] = {**medians, 'delta': medians['after'] - medians['before']}
            result['status'] = 'measured' if all(m in result['metrics'] for m in required_metrics) else 'incomplete'
        output.append(result)
    return output


def required_text(event, name):
    value = event.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be a nonempty string')
    return value


def input_digest(event, name):
    value = required_text(event, name)
    if not re.fullmatch(r'[a-fA-F0-9]{64}', value):
        raise ValueError(f'{name} must be a SHA-256 hex digest')
    return value.lower()


def observe(events):
    """Reduce explicitly instrumented, timestamped audit events into observations."""
    runs = {}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError('each audit event must be an object')
        run_id = required_text(event, 'run_id')
        kind = required_text(event, 'type')
        at = event.get('at')
        if not nonnegative_number(at):
            raise ValueError('at must be finite nonnegative seconds on the recorder clock')
        if kind == 'run_start':
            if run_id in runs:
                raise ValueError(f'duplicate run_start for {run_id}')
            metadata = {name: required_text(event, name)
                        for name in ('case', 'model', 'environment', 'revision', 'variant')}
            if metadata['variant'] not in {'before', 'after'}:
                raise ValueError('variant must be before or after')
            repetition = event.get('repetition')
            if type(repetition) is not int or repetition < 0:
                raise ValueError('repetition must be a nonnegative integer')
            coverage = event.get('coverage', [])
            if (not isinstance(coverage, list) or any(not isinstance(m, str) for m in coverage)
                    or not set(coverage).issubset((*METRICS, *OPTIONAL_METRICS))):
                raise ValueError('coverage must list supported metric names')
            evidence = event.get('evidence_paths', [])
            if not isinstance(evidence, list) or any(not isinstance(p, str) for p in evidence):
                raise ValueError('evidence_paths must be a list of strings')
            runs[run_id] = dict(metadata=metadata, repetition=repetition, coverage=coverage,
                                evidence_paths=evidence, start=at, last=at, end=None, passed=None,
                                feedback=None, reads=set(), checks=set(), segments=set(),
                                intervals={}, totals={m: 0 for m in (*METRICS, *OPTIONAL_METRICS)},
                                missing_usage=set(), event_count=1)
            continue
        if run_id not in runs:
            raise ValueError(f'{run_id} has no run_start')
        run = runs[run_id]
        if run['end'] is not None or at < run['last']:
            raise ValueError(f'{run_id} has events after run_end or out of timestamp order')
        run['last'] = at
        run['event_count'] += 1
        if kind == 'run_end':
            if type(event.get('passed')) is not bool:
                raise ValueError('run_end requires boolean passed')
            run['end'], run['passed'] = at, event['passed']
        elif kind == 'first_feedback':
            if run['feedback'] is not None:
                raise ValueError('first_feedback may occur only once per run')
            run['feedback'] = at
        elif kind in {'file_read', 'check'}:
            if kind == 'file_read':
                identity = (required_text(event, 'path'), input_digest(event, 'content_hash'))
                seen, metric = run['reads'], 'repeated_reads'
            else:
                identity = (required_text(event, 'command'), input_digest(event, 'input_hash'))
                seen, metric = run['checks'], 'repeated_checks'
            run['totals'][metric] += int(identity in seen)
            seen.add(identity)
        elif kind == 'human_correction':
            run['totals']['human_corrections'] += 1
        elif kind in {'handoff_start', 'handoff_end',
                      'preparation_rework_start', 'preparation_rework_end'}:
            category, endpoint = kind.rsplit('_', 1)
            metric = category + '_seconds'
            opened = run['intervals'].get(category)
            if endpoint == 'start':
                if opened is not None:
                    raise ValueError(f'overlapping {category} intervals')
                run['intervals'][category] = at
            else:
                if opened is None:
                    raise ValueError(f'{kind} has no matching start')
                run['totals'][metric] += at - opened
                del run['intervals'][category]
        elif kind == 'usage_delta':
            identity = (required_text(event, 'participant'), required_text(event, 'segment'))
            if identity in run['segments']:
                raise ValueError('duplicate participant usage segment')
            run['segments'].add(identity)
            if not any(m in event for m in USAGE_METRICS):
                raise ValueError('usage_delta requires at least one usage metric')
            for metric in USAGE_METRICS:
                value = event.get(metric)
                if value is None:
                    run['missing_usage'].add(metric)
                elif type(value) is not int or value < 0:
                    raise ValueError(f'{metric} must be a nonnegative integer delta')
                else:
                    run['totals'][metric] += value
        else:
            raise ValueError(f'unknown audit event type: {kind}')

    observations = []
    for run_id, run in runs.items():
        values = {m: None for m in (*METRICS, *OPTIONAL_METRICS)}
        unfinished = sorted(run['intervals'])
        if run['end'] is None:
            unfinished.append('run')
        else:
            run['totals']['elapsed_seconds'] = run['end'] - run['start']
            run['totals']['first_feedback_seconds'] = (
                None if run['feedback'] is None else run['feedback'] - run['start'])
            unknown = run['missing_usage'] | {name + '_seconds' for name in run['intervals']}
            for metric in run['coverage']:
                if metric not in unknown:
                    values[metric] = run['totals'][metric]
        observations.append(dict(run['metadata'], run_id=run_id, repetition=run['repetition'],
                                 passed=run['passed'], **values, evidence_paths=run['evidence_paths'],
                                 audit=dict(coverage=run['coverage'], event_count=run['event_count'],
                                            unfinished=unfinished)))
    return observations


SHELL_TOOLS = {'Bash', 'PowerShell'}


def commands_from(events):
    """Shell commands from `codex exec --json` or `claude -p --output-format stream-json` traces."""
    commands = []
    for event in events:
        if event.get('type') == 'item.completed' and event.get('item', {}).get('type') == 'command_execution':
            commands.append(event['item']['command'])
        elif event.get('type') == 'assistant':
            for block in event.get('message', {}).get('content') or []:
                if (isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name') in SHELL_TOOLS
                        and isinstance(block.get('input', {}).get('command'), str)):
                    commands.append(block['input']['command'])
    return commands


def grade(events, rules):
    commands = commands_from(events)
    findings = []
    for pattern in rules.get('forbidden_commands', []):
        if any(re.search(pattern, c) for c in commands):
            findings.append({'kind': 'forbidden_command', 'pattern': pattern})
    for pattern in rules.get('required_commands', []):
        if not any(re.search(pattern, c) for c in commands):
            findings.append({'kind': 'missing_command', 'pattern': pattern})
    if not commands:
        findings.append({'kind': 'no_command_evidence'})
    return {'status': 'failed' if findings else 'passed', 'findings': findings,
            'commands_observed': len(commands),
            'notice': 'Command evidence only; review filesystem/remote-stub outcomes and human corrections separately.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('compare', 'grade', 'observe'))
    parser.add_argument('input', type=Path,
                        help='JSONL observations, or a codex exec --json / claude -p --output-format stream-json trace')
    parser.add_argument('--rules', type=Path)
    parser.add_argument('--profile', choices=tuple(PROFILES), default='default')
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.input.read_text(encoding='utf-8').splitlines() if line.strip()]
        if args.mode == 'grade' and not args.rules:
            parser.error('grade requires --rules')
        if args.mode == 'observe':
            for observation in observe(rows):
                print(json.dumps(observation, allow_nan=False))
            return 0
        result = (compare(rows, profile=args.profile) if args.mode == 'compare'
                  else grade(rows, json.loads(args.rules.read_text(encoding='utf-8'))))
        print(json.dumps(result, indent=2, allow_nan=False))
        return int(args.mode == 'grade' and result['status'] != 'passed')
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
