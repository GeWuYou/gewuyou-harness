#!/usr/bin/env python3
"""Explicit offline workflow measurement and command-event grading; never launches agents."""
import argparse
import json
from pathlib import Path
import re
import statistics

METRICS = ('first_feedback_seconds', 'elapsed_seconds', 'human_corrections',
           'repeated_reads', 'repeated_checks', 'preparation_rework_seconds')
OPTIONAL_METRICS = ('handoff_seconds', 'input_tokens', 'cached_input_tokens',
                    'output_tokens', 'total_tokens')


def compare(samples):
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
                if all(type(x) in (float, int) and x >= 0 for vs in values.values() for x in vs):
                    medians = {v: statistics.median(values[v]) for v in values}
                    result['metrics'][metric] = {**medians, 'delta': medians['after'] - medians['before']}
            result['status'] = 'measured' if all(m in result['metrics'] for m in METRICS) else 'incomplete'
        output.append(result)
    return output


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
    parser.add_argument('mode', choices=('compare', 'grade'))
    parser.add_argument('input', type=Path,
                        help='JSONL observations, or a codex exec --json / claude -p --output-format stream-json trace')
    parser.add_argument('--rules', type=Path)
    args = parser.parse_args()
    try:
        rows = [json.loads(line) for line in args.input.read_text().splitlines() if line.strip()]
        if args.mode == 'grade' and not args.rules:
            parser.error('grade requires --rules')
        result = compare(rows) if args.mode == 'compare' else grade(rows, json.loads(args.rules.read_text()))
        print(json.dumps(result, indent=2))
        return int(args.mode == 'grade' and result['status'] != 'passed')
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
