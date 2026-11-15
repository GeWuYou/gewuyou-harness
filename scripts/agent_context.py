#!/usr/bin/env python3
"""Read one Codex worker's recorded usage without changing its session."""
import argparse
from datetime import datetime, UTC
import json
import os
from pathlib import Path


TOKEN_FIELDS = ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens',
                'output_tokens', 'reasoning_output_tokens', 'total_tokens')


def object_value(value):
    return value if isinstance(value, dict) else {}


def token_number(value):
    return value if type(value) is int and value >= 0 else None


def usage(value):
    values = object_value(value)
    return {field: token_number(values.get(field)) for field in TOKEN_FIELDS}


def worker_identity(metadata):
    source = object_value(metadata.get('source'))
    spawn = object_value(object_value(source.get('subagent')).get('thread_spawn'))
    return (metadata.get('parent_thread_id') or spawn.get('parent_thread_id'),
            metadata.get('agent_path') or spawn.get('agent_path'))


def observation_age(timestamp, queried_at):
    try:
        observed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if observed.tzinfo is None:
            return None
        age = (queried_at - observed).total_seconds()
        return age if age >= 0 else None
    except (AttributeError, TypeError, ValueError):
        return None


def inspect_worker(codex_home, parent_thread, agent_path, thread_id=None, queried_at=None):
    queried_at = queried_at or datetime.now(UTC)
    result = {
        'schema': 1, 'client': 'codex', 'status': 'unknown', 'reason': None,
        'parent_thread_id': parent_thread, 'agent_path': agent_path, 'thread_id': thread_id,
        'queried_at': queried_at.isoformat(), 'observed_at': None, 'age_seconds': None,
        'last_request_usage': usage(None), 'cumulative_usage': usage(None),
        'model_context_window': None,
        'context_estimate': {'tokens': None, 'approximate': True,
                             'basis': 'last_request_total_tokens', 'invalidated_by_compaction': False},
        'source': {'kind': 'codex_rollout', 'path': None}, 'warnings': [],
    }
    sessions = Path(codex_home) / 'sessions'
    if not sessions.is_dir():
        result['reason'] = 'session_directory_unavailable'
        return result
    candidates = []
    unreadable = []
    try:
        directories = os.walk(sessions, onerror=unreadable.append)
        for directory, _, files in directories:
            for name in files:
                if not (name.startswith('rollout-') and name.endswith('.jsonl')):
                    continue
                path = Path(directory) / name
                try:
                    with path.open('rb') as stream:
                        row = json.loads(stream.readline())
                    metadata = object_value(object_value(row).get('payload'))
                    if (object_value(row).get('type') == 'session_meta'
                            and worker_identity(metadata) == (parent_thread, agent_path)
                            and (thread_id is None or metadata.get('id') == thread_id)):
                        candidates.append((path, metadata))
                except (OSError, ValueError):
                    unreadable.append(path)
    except OSError:
        result['reason'] = 'session_directory_unavailable'
        return result
    if unreadable:
        result['warnings'].append('some_session_metadata_unreadable')
    if len(candidates) != 1:
        result['reason'] = 'ambiguous_worker' if candidates else 'worker_not_found'
        return result
    path, metadata = candidates[0]
    result['thread_id'] = metadata.get('id')
    result['source']['path'] = str(path)
    malformed = False
    info = None
    try:
        with path.open('rb') as stream:
            # Bound the read to the size at open time while Codex keeps appending.
            remaining = os.fstat(stream.fileno()).st_size
            header = stream.readline(remaining)
            remaining -= len(header)
            try:
                current_header = object_value(json.loads(header))
            except ValueError:
                current_header = {}
            current_metadata = object_value(current_header.get('payload'))
            if (current_header.get('type') != 'session_meta'
                    or worker_identity(current_metadata) != (parent_thread, agent_path)
                    or current_metadata.get('id') != result['thread_id']):
                result['reason'] = 'worker_identity_changed'
                return result
            while remaining:
                line = stream.readline(remaining)
                if not line:
                    break
                remaining -= len(line)
                try:
                    row = object_value(json.loads(line))
                except ValueError:
                    malformed = True
                    continue
                payload = object_value(row.get('payload'))
                if row.get('type') == 'compacted' or (
                        row.get('type') == 'event_msg' and payload.get('type') == 'context_compacted'):
                    result['context_estimate']['invalidated_by_compaction'] = True
                if row.get('type') == 'event_msg' and payload.get('type') == 'token_count':
                    observed_info = payload.get('info')
                    if isinstance(observed_info, dict):
                        info = observed_info
                        result['observed_at'] = row.get('timestamp')
                        result['context_estimate']['invalidated_by_compaction'] = False
    except OSError:
        result['reason'] = 'rollout_unreadable'
        return result
    if malformed:
        result['warnings'].append('malformed_or_partial_records')
    if info is None:
        result['reason'] = 'usage_not_recorded'
        return result
    result['last_request_usage'] = usage(info.get('last_token_usage'))
    result['cumulative_usage'] = usage(info.get('total_token_usage'))
    result['model_context_window'] = token_number(info.get('model_context_window'))
    result['age_seconds'] = observation_age(result['observed_at'], queried_at)
    if result['age_seconds'] is None:
        result['warnings'].append('observation_time_unknown')
    estimate = result['context_estimate']
    if not estimate['invalidated_by_compaction']:
        estimate['tokens'] = result['last_request_usage']['total_tokens']
    if estimate['tokens'] is None:
        result['reason'] = ('awaiting_post_compaction_usage' if estimate['invalidated_by_compaction']
                            else 'last_request_usage_unknown')
    else:
        result['status'] = 'observed'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parent-thread', required=True)
    parser.add_argument('--agent-path', required=True)
    parser.add_argument('--thread-id', help='Disambiguate repeated worker paths with the native thread ID')
    parser.add_argument('--codex-home', type=Path,
                        default=Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')))
    args = parser.parse_args()
    if not args.parent_thread.strip() or not args.agent_path.strip():
        parser.error('parent thread and agent path must be nonempty')
    print(json.dumps(inspect_worker(args.codex_home, args.parent_thread, args.agent_path,
                                    args.thread_id), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    main()
