"""Once-per-chat, nonfatal refresh of the canonical harness checkout."""
from datetime import datetime, UTC
import hashlib
import json
from pathlib import Path
import subprocess
import time

from platform_support import file_lock
from task_start import StartBlocked, state, synchronize
from task_state import atomic_json
from workspace import primary_checkout


NETWORK_TIMEOUT = 10
COMMAND_TIMEOUT = 5
REFRESH_TIMEOUT = 30


def read_receipt(path, client, session):
    report = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(report, dict) or report.get('schema') != 1
            or report.get('client') != client or report.get('session') != session):
        raise ValueError('Session receipt identity is invalid; inspect it before an explicit retry.')
    return {**report, 'reused': True}


def observed_state(primary, deadline=None):
    try:
        return state(primary, timeout=COMMAND_TIMEOUT, deadline=deadline)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'unavailable'}


def start(root, client, session, retry=False):
    """Attempt one safe update per client/chat identity, retaining failed attempts.

    Operational failures are returned as skipped reports. An in-progress receipt
    survives an interrupted process and requires an explicit retry.
    """
    if not isinstance(client, str) or not client.strip() or not isinstance(session, str) or not session.strip():
        raise ValueError('A nonempty client and session identity are required.')
    report = {'schema': 1, 'client': client, 'session': session,
              'checked_at': datetime.now(UTC).isoformat(timespec='seconds'),
              'reused': False, 'updated': False, 'status': 'skipped'}
    primary = None
    receipt = None
    deadline = time.monotonic() + REFRESH_TIMEOUT
    try:
        primary = primary_checkout(root, timeout=COMMAND_TIMEOUT, deadline=deadline)
        report.update(primary_checkout=str(primary), instructions=str(primary / 'AGENTS.md'))
        digest = hashlib.sha256(json.dumps([client, session], ensure_ascii=False).encode('utf-8')).hexdigest()
        directory = primary / '.local' / 'session-start'
        directory.mkdir(parents=True, exist_ok=True)
        receipt = directory / f'{digest}.json'
        report['receipt'] = str(receipt)
        with file_lock(directory / f'{digest}.lock', blocking=False):
            if receipt.exists() and not retry:
                return read_receipt(receipt, client, session)
            report.update(status='in_progress', before=observed_state(primary, deadline),
                          notice='Harness refresh is in progress or was interrupted. Use --retry to retry explicitly.')
            # Save before touching Git so a terminated attempt cannot silently run again.
            atomic_json(receipt, report)
            try:
                result = synchronize(root, branch=None, namespace='harness',
                                     allow_switch=False, network_timeout=NETWORK_TIMEOUT,
                                     command_timeout=COMMAND_TIMEOUT, deadline=deadline)
                report.update(result)
                report['updated'] = result['before']['head'] != result['after']['head']
                report['notice'] = ('Read the refreshed AGENTS.md and canonical files of skills already in use.'
                                    if report['updated'] else 'Harness matches the checked origin default branch.')
            except StartBlocked as error:
                report.update(error.report)
                before_head = report.get('before', {}).get('head')
                after_head = report.get('after', {}).get('head')
                report.update(status='skipped', updated=bool(before_head and after_head and before_head != after_head),
                              notice='Continue with the local harness. Use --retry only when explicitly requested.')
                if report['updated']:
                    report['notice'] += ' Read the refreshed AGENTS.md and canonical files of skills already in use.'
            try:
                import local_space
                warn = local_space.space_warning(primary / '.local')
                if warn:
                    report['local_space_warning'] = warn['message']
            except Exception:
                pass
            try:
                atomic_json(receipt, report)
            except OSError as error:
                report['receipt_error'] = str(error)
                report['notice'] += ' The completed result could not be saved to the session receipt.'
            return report
    except BlockingIOError:
        # A same-chat caller owns the receipt. Never overwrite its active attempt.
        try:
            if receipt is not None and receipt.exists():
                return read_receipt(receipt, client, session)
        except (OSError, ValueError):
            pass
        report.update(status='in_progress', reason='Another process is refreshing this chat.',
                      notice='Continue with the local harness; the active attempt owns its receipt.')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report.update(status='skipped', reason=str(error),
                      notice='Continue with the local harness. Session receipt or refresh is unavailable.')
    if primary is not None:
        report['after'] = observed_state(primary, deadline)
    return report
