#!/usr/bin/env python3
"""Persist one task-specific background watch and notify its existing owner.

Probe and notification commands are argv arrays supplied by the client adapter.
The probe emits {"target": <spec target>, "status": "pending|completed|failed|superseded|cancelled"}.
Keep specs in ignored task-local storage. Notification submission and receiver
acknowledgement are separate observations. Reconcile the receiver before retrying
an interrupted notification.
"""
import argparse
from datetime import datetime, UTC
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

from platform_support import file_lock
from task_state import atomic_json

PROBE_STATES = {'pending', 'completed', 'failed', 'superseded', 'cancelled'}
TERMINAL_STATES = PROBE_STATES - {'pending'} | {'error', 'timed_out'}
NOTIFICATION_STATES = {'not_sent', 'in_flight', 'submitted', 'failed', 'unknown', 'acknowledged'}
OUTPUT_LIMIT = 65536


class WatchError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise WatchError(message)


def invalid_constant(value):
    raise ValueError('Nonfinite JSON value')


def target_key(target):
    return json.dumps(target, sort_keys=True, ensure_ascii=False, allow_nan=False)


def timestamp():
    return datetime.now(UTC).isoformat(timespec='milliseconds')


def load_spec(path):
    path = Path(path).resolve()
    spec = json.loads(path.read_text(encoding='utf-8'), parse_constant=invalid_constant)
    require(isinstance(spec, dict), 'Spec must be an object')
    require(isinstance(spec.get('id'), str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}', spec['id']), 'Invalid watch id')
    require(isinstance(spec.get('owner'), str) and spec['owner'].strip(), 'Owner identity is required')
    require(isinstance(spec.get('target'), dict) and spec['target'], 'Exact target object is required')
    require(isinstance(spec.get('cwd'), str) and Path(spec['cwd']).is_absolute() and Path(spec['cwd']).is_dir(), 'cwd must be an existing absolute directory')
    for name in ('probe', 'notify'):
        require(isinstance(spec.get(name), list) and spec[name] and all(isinstance(arg, str) and '\0' not in arg for arg in spec[name]) and spec[name][0], f'{name} must be a nonempty argv array')
    for name, default in [('interval_seconds', 60), ('timeout_seconds', 14400), ('command_timeout_seconds', 30)]:
        value = spec.setdefault(name, default)
        require(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0, f'{name} must be finite and positive')
    return path, spec


class Watch:
    def __init__(self, path):
        self.spec_path, self.spec = load_spec(path)
        self.directory = self.spec_path.with_name(self.spec_path.name + '.watch')
        self.directory.mkdir(parents=True, exist_ok=True)
        self.state_path = self.directory / 'state.json'
        self.result_path = self.directory / 'result.json'
        encoded = json.dumps(self.spec, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.fingerprint = hashlib.sha256(encoded).hexdigest()

    def locked(self):
        return file_lock(self.directory / 'state.lock')

    def read(self):
        if not self.state_path.exists():
            return None
        state = json.loads(self.state_path.read_text(encoding='utf-8'), parse_constant=invalid_constant)
        require(isinstance(state, dict), 'Invalid retained watch state')
        require(state.get('fingerprint') == self.fingerprint, 'Watch spec changed; preserve this watch and use a new spec for the new task')
        require(isinstance(state.get('status'), str) and state['status'] in TERMINAL_STATES | {'pending'}
                and isinstance(state.get('notification'), dict)
                and isinstance(state['notification'].get('status'), str)
                and state['notification']['status'] in NOTIFICATION_STATES
                and isinstance(state.get('deadline'), (int, float))
                and not isinstance(state['deadline'], bool) and math.isfinite(state['deadline'])
                and isinstance(state.get('attempts'), int) and not isinstance(state['attempts'], bool)
                and state['attempts'] >= 0, 'Invalid retained watch state')
        require(state.get('id') == self.spec['id'] and state.get('owner') == self.spec['owner']
                and target_key(state.get('target')) == target_key(self.spec['target']), 'Retained watch identity mismatch')
        if state['status'] != 'pending':
            require(isinstance(state.get('event_id'), str) and state['event_id'], 'Invalid retained event identity')
        return state

    def write(self, state):
        state['updated_at'] = timestamp()
        atomic_json(self.state_path, state)

    def initialize(self):
        with self.locked():
            state = self.read()
            if state is None:
                state = {'schema': 1, 'id': self.spec['id'], 'owner': self.spec['owner'],
                         'target': self.spec['target'], 'fingerprint': self.fingerprint,
                         'started_at': timestamp(), 'deadline': time.time() + self.spec['timeout_seconds'],
                         'status': 'pending', 'attempts': 0, 'notification': {'status': 'not_sent'}}
                self.write(state)
            return state

    def status(self):
        with self.locked():
            return self.read() or {'id': self.spec['id'], 'status': 'not_started'}

    def finish(self, status, reason=None):
        with self.locked():
            state = self.read()
            if state['status'] != 'pending':
                return state
            event = {'schema': 1, 'event_id': str(uuid.uuid4()), 'id': self.spec['id'],
                     'owner': self.spec['owner'], 'target': self.spec['target'],
                     'status': status, 'observed_at': timestamp()}
            if reason:
                event['reason'] = reason
            # The event exists before the notification can reference it.
            atomic_json(self.result_path, event)
            state.update(status=status, event_id=event['event_id'], result_path=str(self.result_path))
            self.write(state)
            return state

    def recover_result(self):
        """Recover a crash between persisting the event and updating state."""
        with self.locked():
            state = self.read()
            if state['status'] == 'pending' and self.result_path.exists():
                event = json.loads(self.result_path.read_text(encoding='utf-8'), parse_constant=invalid_constant)
                require(isinstance(event, dict), 'Retained result is invalid')
                require(event.get('id') == state['id'] and event.get('owner') == state['owner'] and target_key(event.get('target')) == target_key(state['target']), 'Retained result identity mismatch')
                require(isinstance(event.get('status'), str) and event['status'] in TERMINAL_STATES and isinstance(event.get('event_id'), str) and event['event_id'], 'Retained result is invalid')
                state.update(status=event['status'], event_id=event['event_id'], result_path=str(self.result_path))
                self.write(state)
            return state

    def command(self, argv, timeout, read_output=False):
        # Temporary files bound the bytes read into memory and keep raw logs out
        # of durable watch receipts. Probe commands own any child-process cleanup.
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                result = subprocess.run(argv, cwd=self.spec['cwd'], stdin=subprocess.DEVNULL,
                                        stdout=output, stderr=errors, timeout=timeout, shell=False)
            except subprocess.TimeoutExpired:
                return {'error': 'command_timeout'}
            except OSError:
                return {'error': 'command_start_failed'}
            errors.seek(0)
            response = {'returncode': result.returncode, 'stderr_present': bool(errors.read(1))}
            if read_output:
                output.seek(0)
                raw = output.read(OUTPUT_LIMIT + 1)
                if len(raw) > OUTPUT_LIMIT:
                    return {'error': 'probe_output_too_large'}
                try:
                    response['output'] = json.loads(raw.decode('utf-8'), parse_constant=invalid_constant)
                except (UnicodeDecodeError, ValueError):
                    return {'error': 'invalid_probe_json'}
            return response

    def notify(self, retry=False):
        with self.locked():
            state = self.read()
            require(state and state['status'] != 'pending', 'No terminal event to notify')
            if state['notification']['status'] == 'acknowledged':
                return state
            allowed = {'failed', 'in_flight', 'unknown', 'submitted'} if retry else {'not_sent'}
            if state['notification']['status'] not in allowed:
                return state
            attempts = state['notification'].get('attempts', 0) + 1
            state['notification'] = {'status': 'in_flight', 'attempts': attempts, 'started_at': timestamp()}
            self.write(state)
            event_id = state['event_id']
        replacements = {'{event_id}': event_id, '{result_path}': str(self.result_path), '{owner}': self.spec['owner']}
        argv = self.spec['notify'][:]
        for placeholder, value in replacements.items():
            argv = [arg.replace(placeholder, value) for arg in argv]
        result = self.command(argv, self.spec['command_timeout_seconds'])
        with self.locked():
            state = self.read()
            # A fast receiver can acknowledge while the notify process is active.
            if state['notification']['status'] == 'acknowledged':
                return state
            delivery = 'submitted' if result.get('returncode') == 0 else 'failed'
            if result.get('error') == 'command_timeout':
                delivery = 'unknown'
            state['notification'].update(result, status=delivery, finished_at=timestamp())
            self.write(state)
            return state

    def run(self, retry_notify=False):
        try:
            with file_lock(self.directory / 'runner.lock', blocking=False):
                self.initialize()
                state = self.recover_result()
                if retry_notify:
                    return self.notify(retry=True)
                if state['status'] != 'pending':
                    return self.notify()
                while state['status'] == 'pending':
                    remaining = state['deadline'] - time.time()
                    if remaining <= 0:
                        state = self.finish('timed_out', 'watch_deadline_reached')
                        break
                    result = self.command(self.spec['probe'], min(remaining, self.spec['command_timeout_seconds']), read_output=True)
                    with self.locked():
                        state = self.read()
                        state['attempts'] += 1
                        self.write(state)
                    if state['status'] != 'pending':
                        break
                    snapshot = result.get('output')
                    if result.get('error') or result.get('returncode') != 0:
                        state = self.finish('error', result.get('error', 'probe_command_failed'))
                    elif (not isinstance(snapshot, dict) or not isinstance(snapshot.get('status'), str)
                          or snapshot['status'] not in PROBE_STATES or not isinstance(snapshot.get('target'), dict)):
                        state = self.finish('error', 'invalid_probe_snapshot')
                    elif target_key(snapshot['target']) != target_key(self.spec['target']):
                        state = self.finish('superseded', 'probe_target_changed')
                    elif snapshot['status'] != 'pending':
                        state = self.finish(snapshot['status'])
                    else:
                        # Short slices let cancellation take effect without waiting
                        # for the full provider polling interval.
                        next_probe = min(time.monotonic() + self.spec['interval_seconds'], time.monotonic() + max(0, state['deadline'] - time.time()))
                        while time.monotonic() < next_probe:
                            time.sleep(max(0, min(0.25, next_probe - time.monotonic())))
                            state = self.status()
                            if state['status'] != 'pending':
                                break
                return self.notify()
        except BlockingIOError as error:
            raise WatchError('Watch already has an active runner') from error

    def cancel(self):
        self.initialize()
        self.recover_result()
        return self.finish('cancelled', 'owner_cancelled')

    def acknowledge(self, event_id, owner):
        with self.locked():
            state = self.read()
            require(state and state.get('event_id') == event_id, 'Event identity mismatch')
            require(owner == state['owner'], 'Owner identity mismatch')
            state['notification'].update(status='acknowledged', acknowledged_at=timestamp())
            self.write(state)
            return state


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run', 'status', 'cancel', 'ack', 'retry-notify'])
    parser.add_argument('spec', type=Path)
    parser.add_argument('--event')
    parser.add_argument('--owner')
    args = parser.parse_args(argv)
    try:
        watch = Watch(args.spec)
        if args.action in ('run', 'retry-notify'):
            result = watch.run(retry_notify=args.action == 'retry-notify')
        elif args.action == 'ack':
            require(args.event and args.owner, 'Acknowledgement requires --event and --owner')
            result = watch.acknowledge(args.event, args.owner)
        else:
            result = getattr(watch, args.action)()
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (WatchError, OSError, ValueError) as error:
        # OS errors can include command details. Only application-owned messages
        # are suitable for the receipt printed to the model.
        message = str(error) if isinstance(error, WatchError) else 'Cannot read or persist watch data'
        print(json.dumps({'status': 'error', 'error': message}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
