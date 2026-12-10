#!/usr/bin/env python3
"""Task-scoped space under the harness's ignored `.local/` and its two cleanup tiers.

Layout (all under the canonical primary checkout's `.local/`):

    targets.toml, skill-source-bindings.json, *.code-workspace   config, never removed
    tasks/<lease_id>/{evidence,scratch}/, owner.json              one pooled task
    sessions/<session>/{evidence,scratch}/, owner.json            work without a worktree lease
    boards/<board>/board.json, checkpoints/, evidence/            manager-mode boards
    session-start/, delivery-queues/                              harness state

`clean` (tier 1, run by worktree release) keeps evidence and removes everything else that
belongs to finished owners. `reset` (tier 2, manual) removes everything except config and
work that is still in progress. Both only report unless `--apply` is given.
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import time

from task_state import atomic_json, common

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILES = {'targets.toml', 'skill-source-bindings.json'}
CONFIG_SUFFIXES = ('.code-workspace',)
KEEP_IN_TASK = {'evidence', 'owner.json'}
KEEP_IN_BOARD = {'board.json', 'board.lock', 'checkpoints', 'evidence', 'reports'}
BOARD_DONE = {'reported', 'cancelled'}
BOARD_TASK_DONE = {'done', 'cancelled'}
BOARD_CLOSED_STATES = {'closed', 'archived'}
QUEUE_TERMINAL = {'done', 'removed'}
DEFAULT_WARN_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB soft warning threshold
LEASE_ID = re.compile(r'[0-9a-f]{32}')
SESSION_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')
DAY = 86400
LISTED = 25  # entries shown in the text report; --json lists all


class LocalSpaceError(ValueError):
    pass


def local_root(root: Path = ROOT) -> Path:
    """Shared by all harness worktrees; GEWUYOU_LOCAL_DIR overrides it for tests."""
    override = os.environ.get('GEWUYOU_LOCAL_DIR')
    return Path(override) if override else common(root).parent / '.local'


def now() -> str:
    return datetime.now(UTC).isoformat(timespec='seconds')


# --- ownership -------------------------------------------------------------------------

def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def lease_files(checkout: Path) -> list[Path]:
    return sorted(common(checkout).glob('*-worktree-manager-leases.json'))


def lease_alive(owner: dict) -> bool | None:
    """True or False when the owner's lease registry answers; None when it cannot be read."""
    path = Path(owner.get('lease_file') or '')
    if not owner.get('lease_file') or not path.parent.is_dir():
        return False
    if not path.exists():
        return False
    raw = _read_json(path)
    if not isinstance(raw, dict) or not isinstance(raw.get('leases'), dict):
        return None
    return any(isinstance(lease, dict) and lease.get('lease_id') == owner.get('lease_id')
               for lease in raw['leases'].values())


def resolve_lease(checkout: Path) -> tuple[dict, Path]:
    checkout = Path(checkout).resolve()
    for path in lease_files(checkout):
        raw = _read_json(path) or {}
        for lease in (raw.get('leases') or {}).values():
            if (isinstance(lease, dict) and lease.get('lease_id')
                    and Path(lease.get('checkout') or '').resolve() == checkout):
                return lease, path
    raise LocalSpaceError(f'no task lease records checkout {checkout}; acquire it through the worktree manager '
                          'or use --session for work without a lease')


def _space(directory: Path, owner: dict) -> dict:
    for name in ('evidence', 'scratch'):
        (directory / name).mkdir(parents=True, exist_ok=True)
    path = directory / 'owner.json'
    previous = _read_json(path) or {}
    atomic_json(path, {**owner, 'created_at': previous.get('created_at') or now(), 'used_at': now()})
    return {'directory': str(directory), 'evidence': str(directory / 'evidence'),
            'scratch': str(directory / 'scratch')}


def task_space(lease_id: str, checkout: Path, lease_file: Path, base: Path | None = None) -> dict:
    if not LEASE_ID.fullmatch(lease_id or ''):
        raise LocalSpaceError('task space needs a verified lease id')
    directory = (base or local_root()) / 'tasks' / lease_id
    return {'kind': 'task', 'lease_id': lease_id,
            **_space(directory, {'kind': 'task', 'lease_id': lease_id, 'checkout': str(checkout),
                                 'lease_file': str(lease_file)})}


def session_space(session: str, base: Path | None = None) -> dict:
    if not SESSION_ID.fullmatch(session or ''):
        raise LocalSpaceError('session id must be letters, digits, ".", "_" or "-" (max 128)')
    directory = (base or local_root()) / 'sessions' / session
    return {'kind': 'session', 'session': session, **_space(directory, {'kind': 'session', 'session': session})}


def board_closed(directory: Path) -> bool | None:
    data = _read_json(directory / 'board.json')
    if not isinstance(data, dict) or not isinstance(data.get('requirements'), list):
        return None
    if data.get('status') in BOARD_CLOSED_STATES:
        return True
    requirements = data['requirements']
    return bool(requirements) and all(r.get('status') in BOARD_DONE for r in requirements) and all(
        t.get('status') in BOARD_TASK_DONE for t in data.get('tasks', []))


def queue_open(path: Path) -> bool | None:
    data = _read_json(path)
    if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
        return None
    return any(e.get('status') not in QUEUE_TERMINAL for e in data['entries'] if isinstance(e, dict))


def _age_days(path: Path) -> float:
    try:
        return (time.time() - path.stat().st_mtime) / DAY
    except OSError:
        return 0.0


# --- planning --------------------------------------------------------------------------

def _children(directory: Path, keep: set[str]) -> list[Path]:
    try:
        return sorted(p for p in directory.iterdir() if p.name not in keep)
    except OSError:
        return []


def _owner_state(directory: Path, session_days: float) -> str:
    """active, finished, unknown (unreadable registry) or unowned (no owner.json)."""
    owner = _read_json(directory / 'owner.json')
    if not isinstance(owner, dict):
        return 'unowned'
    if owner.get('kind') == 'session':
        return 'active' if _age_days(directory / 'owner.json') < session_days else 'finished'
    alive = lease_alive(owner)
    return 'unknown' if alive is None else 'active' if alive else 'finished'


def plan_clean(base: Path, lease_id: str | None = None, session_days: float = 7) -> list[dict]:
    """Tier 1: non-evidence content of finished owners. One task when lease_id is given."""
    items = []
    if lease_id is not None:
        if not LEASE_ID.fullmatch(lease_id):
            raise LocalSpaceError('invalid lease id')
        directory = base / 'tasks' / lease_id
        if _owner_state(directory, session_days) in ('active', 'unknown'):
            return []  # a task still holding its lease keeps its scratch
        return [{'path': p, 'category': 'task-scratch', 'owner': lease_id}
                for p in _children(directory, KEEP_IN_TASK)]
    for group in ('tasks', 'sessions'):
        for directory in _children(base / group, set()):
            if directory.is_dir() and _owner_state(directory, session_days) == 'finished':
                items += [{'path': p, 'category': f'{group[:-1]}-scratch', 'owner': directory.name}
                          for p in _children(directory, KEEP_IN_TASK)]
    for directory in _children(base / 'boards', set()):
        if directory.name == '_archived' and directory.is_dir():
            for archived in _children(directory, set()):
                if archived.is_dir() and board_closed(archived):
                    items += [{'path': p, 'category': 'board-scratch', 'owner': archived.name}
                              for p in _children(archived, KEEP_IN_BOARD)]
            continue
        if directory.is_dir() and board_closed(directory):
            items += [{'path': p, 'category': 'board-scratch', 'owner': directory.name}
                      for p in _children(directory, KEEP_IN_BOARD)]
    return items


def plan_reset(base: Path, session_days: float = 7, receipt_days: float = 7) -> tuple[list[dict], list[dict]]:
    """Tier 2: everything except config and work in progress. Returns (remove, keep)."""
    remove, keep = [], []

    def decide(path, category, kept, reason):
        (keep if kept else remove).append({'path': path, 'category': category, 'reason': reason})

    for entry in _children(base, set()):
        name = entry.name
        if entry.is_file() and (name in CONFIG_FILES or name.endswith(CONFIG_SUFFIXES)):
            decide(entry, 'config', True, 'configuration')
        elif name in ('tasks', 'sessions') and entry.is_dir():
            for directory in _children(entry, set()):
                state = _owner_state(directory, session_days) if directory.is_dir() else 'unowned'
                decide(directory, name[:-1], state in ('active', 'unknown'), state)
        elif name == 'boards' and entry.is_dir():
            for directory in _children(entry, set()):
                if directory.name == '_archived' and directory.is_dir():
                    archived_children = _children(directory, set())
                    if not archived_children:
                        decide(directory, 'board', False, 'archived')
                    else:
                        for sub in archived_children:
                            decide(sub, 'board', False, 'archived')
                    continue
                closed = board_closed(directory) if directory.is_dir() else None
                decide(directory, 'board', closed is False, 'open' if closed is False else
                       'closed' if closed else 'not a board')
        elif name == 'delivery-queues' and entry.is_dir():
            for path in _children(entry, set()):
                if path.suffix == '.json':
                    state = queue_open(path)
                    decide(path, 'delivery-queue', state is not False, 'open' if state else
                           'unreadable' if state is None else 'finished')
                else:
                    decide(path, 'delivery-queue', path.suffix == '.lock', 'lock' if path.suffix == '.lock' else 'other')
        elif name == 'session-start' and entry.is_dir():
            for path in _children(entry, set()):
                recent = _age_days(path) < receipt_days
                decide(path, 'session-receipt', recent, 'recent' if recent else 'old')
        else:
            decide(entry, 'unowned', False, 'no harness owner')
    return remove, keep


# --- sizes and removal -----------------------------------------------------------------

def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(os.path, 'isjunction') and os.path.isjunction(path))


def size_of_bounded(path: Path, deadline: float | None = None) -> tuple[int, bool]:
    """Bytes of regular files without following links; stops cleanly if monotonic deadline expires."""
    if _is_link(path):
        return 0, False
    try:
        if path.is_file():
            return path.stat().st_size, False
    except OSError:
        return 0, False
    total, stack, seen = 0, [str(path)], 0
    while stack:
        if deadline is not None and time.monotonic() >= deadline:
            return total, True
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    seen += 1
                    if deadline is not None and (seen & 127) == 0 and time.monotonic() >= deadline:
                        return total, True
                    try:
                        if entry.is_symlink() or (hasattr(os.path, 'isjunction') and os.path.isjunction(entry.path)):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total, False


def size_of(path: Path) -> int:
    """Bytes of regular files, never following links or junctions."""
    return size_of_bounded(path, deadline=None)[0]


def warn_threshold_bytes() -> int:
    raw = os.environ.get('GEWUYOU_LOCAL_WARN_BYTES')
    if raw is None or not raw.strip():
        return DEFAULT_WARN_BYTES
    try:
        value = int(raw.strip())
    except ValueError:
        return DEFAULT_WARN_BYTES
    return max(0, value)


def space_warning(
    base: Path | None = None,
    *,
    threshold_bytes: int | None = None,
    budget_seconds: float = 1.5,
) -> dict | None:
    """Return a non-blocking warning payload when reclaimable `.local/` exceeds threshold."""
    threshold = warn_threshold_bytes() if threshold_bytes is None else threshold_bytes
    if threshold <= 0:
        return None
    target = Path(base) if base is not None else local_root()
    if not target.is_dir():
        return None
    remove_items, _ = plan_reset(target)
    if not remove_items:
        return None
    deadline = time.monotonic() + budget_seconds if budget_seconds and budget_seconds > 0 else None
    total = 0
    partial = False
    for item in remove_items:
        size, cut = size_of_bounded(Path(item['path']), deadline=deadline)
        total += size
        if cut:
            partial = True
            break
    if total < threshold:
        return None
    prefix = 'at least ' if partial else ''
    return {
        'reclaimable_bytes': total,
        'reclaimable_human': human(total),
        'threshold_bytes': threshold,
        'threshold_human': human(threshold),
        'entries': len(remove_items),
        'partial': partial,
        'message': (
            f'.local/ has {prefix}{human(total)} reclaimable ({len(remove_items)} entries, '
            f'threshold {human(threshold)}). Run `python3 scripts/harness.py local reset` to inspect.'
        ),
        'recovery': 'Run `python3 scripts/harness.py local reset` to preview and `--apply` when ready.',
    }


def _long(path: Path) -> str:
    text = str(path.resolve() if not _is_link(path) else path.absolute())
    return '\\\\?\\' + text if os.name == 'nt' and not text.startswith('\\\\') else text


def remove(path: Path) -> None:
    if _is_link(path):
        # A link or junction is removed itself; its target is never touched.
        try:
            os.unlink(path)
        except OSError:
            os.rmdir(path)  # Windows directory links and junctions
        return
    if path.is_dir():
        def writable(function, target, _error):
            os.chmod(target, stat.S_IWRITE)
            function(target)
        shutil.rmtree(_long(path), onexc=writable)
    elif path.exists():
        try:
            path.unlink()
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)
            path.unlink()


def apply(items: list[dict], replan) -> dict:
    """Remove only items that the fresh plan still selects, so protection is rechecked."""
    current = {str(item['path']) for item in replan()}
    removed, failed, skipped = [], [], []
    for item in items:
        if str(item['path']) not in current:
            skipped.append(str(item['path']))
            continue
        try:
            remove(Path(item['path']))
            removed.append(str(item['path']))
        except OSError as error:
            failed.append({'path': str(item['path']), 'error': str(error)})
    return {'removed': removed, 'failed': failed, 'skipped': skipped}


def measure(items: list[dict], sizes: bool = True) -> list[dict]:
    """Report rows for planned items; sizes must be taken before anything is removed."""
    rows = []
    for item in items:
        row = {'path': str(item['path']), 'category': item['category']}
        row.update({k: item[k] for k in ('owner', 'reason') if k in item})
        if sizes:
            row['bytes'] = size_of(Path(item['path']))
        rows.append(row)
    return rows


def report(tier: str, base: Path, rows: list[dict], kept: list[dict] | None = None,
           result: dict | None = None) -> dict:
    if result:
        # An applied report totals only what was actually removed; failures and skips are listed apart.
        removed = set(result['removed'])
        rows = [row for row in rows if row['path'] in removed]
    rows = sorted(rows, key=lambda row: -row.get('bytes', 0))
    summary: dict[str, dict] = {}
    for row in rows:
        group = summary.setdefault(row['category'], {'entries': 0, 'bytes': 0})
        group['entries'] += 1
        group['bytes'] += row.get('bytes', 0)
    output = {'schema': 1, 'tier': tier, 'local': str(base), 'status': 'applied' if result else 'planned',
              'summary': summary, 'total_bytes': sum(row.get('bytes', 0) for row in rows), 'entries': rows}
    if kept is not None:
        output['kept'] = [{'path': str(i['path']), 'category': i['category'], 'reason': i['reason']} for i in kept]
    if result:
        output.update(result)
        if result['failed']:
            output['status'] = 'incomplete'
            output['next_action'] = 'close processes holding these files, then rerun `harness.py local clean --released --apply`'
    return output


def clean(lease_id: str | None = None, *, execute: bool = False, base: Path | None = None,
          session_days: float = 7, sizes: bool = True) -> dict:
    base = base or local_root()
    items = plan_clean(base, lease_id, session_days)
    rows = measure(items, sizes)
    result = apply(items, lambda: plan_clean(base, lease_id, session_days)) if execute else None
    return report('clean', base, rows, result=result)


def reset(*, execute: bool = False, base: Path | None = None, session_days: float = 7,
          receipt_days: float = 7, sizes: bool = True) -> dict:
    base = base or local_root()
    items, kept = plan_reset(base, session_days, receipt_days)
    rows = measure(items, sizes)
    result = apply(items, lambda: plan_reset(base, session_days, receipt_days)[0]) if execute else None
    return report('reset', base, rows, kept, result)


def human(value: int) -> str:
    size = float(value)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024
    return str(value)


def render(output: dict) -> str:
    verb = {'planned': 'Would remove', 'applied': 'Removed', 'incomplete': 'Partly removed'}[output['status']]
    sized = any('bytes' in row for row in output['entries'])
    total = f": {human(output['total_bytes'])}" if sized else ''
    lines = [f"{verb} ({output['tier']}) under {output['local']}{total}"]
    for category, group in sorted(output['summary'].items(), key=lambda kv: -kv[1]['bytes']):
        lines.append(f"  {category}: {group['entries']} entries" + (f", {human(group['bytes'])}" if sized else ''))
    for row in output['entries'][:LISTED]:
        note = row.get('reason') or row.get('owner') or ''
        size = f"{human(row['bytes']):>9}  " if sized else ''
        lines.append(f"  - {size}{row['path']}" + (f"  ({note})" if note else ''))
    if len(output['entries']) > LISTED:
        lines.append(f"  … and {len(output['entries']) - LISTED} more (--json lists every entry)")
    if output.get('kept'):
        lines.append(f"Kept: {len(output['kept'])} entries (config and work in progress)")
        groups: dict[str, list[dict]] = {}
        for kept in output['kept']:
            groups.setdefault(kept['category'], []).append(kept)
        for category, entries in groups.items():
            if len(entries) > 10:
                lines.append(f"  = {category}: {len(entries)} entries")
            else:
                lines += [f"  = {k['path']}  ({k['reason']})" for k in entries]
    for failure in output.get('failed', []):
        lines.append(f"  ! {failure['path']}: {failure['error']}")
    if output['status'] == 'planned':
        lines.append('Nothing was removed; rerun with --apply to remove these entries.')
    if output.get('next_action'):
        lines.append(f"Next: {output['next_action']}")
    return '\n'.join(lines)


def add_arguments(commands) -> None:
    p = commands.add_parser('dir', help='create and print the task or session space')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--checkout', type=Path)
    group.add_argument('--session')
    p = commands.add_parser('clean', help='tier 1: remove non-evidence content of finished owners')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--task', metavar='LEASE_ID')
    group.add_argument('--released', action='store_true')
    p.add_argument('--session-days', type=float, default=7)
    p = commands.add_parser('reset', help='tier 2: remove everything except config and work in progress')
    p.add_argument('--session-days', type=float, default=7)
    p.add_argument('--receipt-days', type=float, default=7)
    for name in ('clean', 'reset'):
        p = commands.choices[name]
        p.add_argument('--apply', action='store_true')
        p.add_argument('--json', action='store_true')
        p.add_argument('--no-size', action='store_true')


def run(args) -> int:
    if args.action == 'dir':
        if args.session:
            output = session_space(args.session)
        else:
            lease, path = resolve_lease(args.checkout)
            output = task_space(lease['lease_id'], Path(lease['checkout']), path)
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    if args.action == 'clean':
        output = clean(args.task, execute=args.apply, session_days=args.session_days, sizes=not args.no_size)
    else:
        output = reset(execute=args.apply, session_days=args.session_days, receipt_days=args.receipt_days,
                       sizes=not args.no_size)
    print(json.dumps(output, indent=2, ensure_ascii=False) if args.json else render(output))
    return 0 if output['status'] != 'incomplete' else 1


def main(argv=None) -> int:
    root = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(root.add_subparsers(dest='action', required=True))
    args = root.parse_args(argv)
    try:
        return run(args)
    except LocalSpaceError as error:
        print(f'local: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
