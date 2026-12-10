#!/usr/bin/env python3
"""Read-only global health cockpit (`harness status [--json] [--no-size]`).

Never runs network commands, never executes member capabilities, and tolerates
missing or malformed state so one broken workspace or board cannot hide the rest.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time
import tomllib

import agent_adapters
import board as board_mod
import diagnostics
import local_space
from platform_support import python3_usable
import workspace as ws_mod
import workspace_bootstrap as wb
from workspace_onboarding import _harness_primary, _resolve_targets_path

ROOT = Path(__file__).resolve().parents[1]
QUEUE_TERMINAL = {'done', 'removed'}


def _git(path: Path, *args: str, timeout: int = 10) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(path), *args], capture_output=True, text=True, timeout=timeout)


def _git_summary(path: Path) -> dict:
    try:
        branch_res = _git(path, 'branch', '--show-current')
        status_res = _git(path, 'status', '--porcelain')
        return {
            'head': ws_mod.head(path),
            'branch': (branch_res.stdout.strip() or '(detached)') if branch_res.returncode == 0 else None,
            'dirty': bool(status_res.stdout.strip()) if status_res.returncode == 0 else None,
        }
    except (OSError, subprocess.SubprocessError):
        return {'head': None, 'branch': None, 'dirty': None}


def _git_common_dir(path: Path) -> Path | None:
    try:
        res = _git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip()).resolve(strict=False)


def _read_active_leases(common_dir: Path | None, *, only_namespace: str | None = None) -> list[dict]:
    if common_dir is None or not common_dir.is_dir():
        return []
    leases_found: list[dict] = []
    pattern = f'{only_namespace}-worktree-manager-leases.json' if only_namespace else '*-worktree-manager-leases.json'
    for path in sorted(common_dir.glob(pattern)):
        raw = local_space._read_json(path)
        if not isinstance(raw, dict) or not isinstance(raw.get('leases'), dict):
            continue
        namespace = path.name.removesuffix('-worktree-manager-leases.json')
        for slot, lease in sorted(raw['leases'].items()):
            if not isinstance(lease, dict):
                continue
            leases_found.append({
                'namespace': namespace,
                'slot': slot,
                'lease_id': lease.get('lease_id'),
                'branch': lease.get('branch'),
                'checkout': lease.get('checkout'),
                'goal': lease.get('goal'),
                'hold': lease.get('hold'),
                'pr': lease.get('pr'),
            })
    return leases_found


def _resolve_raw_path(config_path: Path, value: str | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = Path(value).expanduser()
    combined = raw if raw.is_absolute() else config_path.parent / raw
    return combined.resolve(strict=False)


def _inspect_workspaces(cfg_path: Path) -> dict:
    env_override = os.environ.get('GEWUYOU_WORKSPACE') or None
    if not cfg_path.is_file():
        return {
            'targets_toml': str(cfg_path),
            'exists': False,
            'default_workspace': None,
            'env_override': env_override,
            'items': [],
        }
    try:
        raw_targets = tomllib.loads(cfg_path.read_text(encoding='utf-8'))
    except (OSError, tomllib.TOMLDecodeError) as error:
        return {
            'targets_toml': str(cfg_path),
            'exists': True,
            'default_workspace': None,
            'env_override': env_override,
            'error': str(error),
            'items': [],
        }

    default_ws = raw_targets.get('default_workspace')
    workspaces_table = raw_targets.get('workspaces') if isinstance(raw_targets.get('workspaces'), dict) else {}
    items: list[dict] = []

    for name, raw_spec in workspaces_table.items():
        is_default = name == default_ws
        raw_adapter = _resolve_raw_path(cfg_path, raw_spec.get('adapter')) if isinstance(raw_spec, dict) else None
        adapter_exists = raw_adapter is not None and raw_adapter.is_dir()

        try:
            ws = ws_mod.load_workspace(name, config_path=cfg_path)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            members_info: list[dict] = []
            any_missing = not adapter_exists
            total_leases = 0
            raw_members = raw_spec.get('members') if isinstance(raw_spec, dict) and isinstance(raw_spec.get('members'), dict) else {}
            for m_name, m_spec in raw_members.items():
                mp = _resolve_raw_path(cfg_path, m_spec.get('path')) if isinstance(m_spec, dict) else None
                exists = mp is not None and mp.is_dir()
                if not exists:
                    any_missing = True
                leases = _read_active_leases(_git_common_dir(mp)) if exists else []
                total_leases += len(leases)
                git_info = _git_summary(mp) if exists else {'head': None, 'branch': None, 'dirty': None}
                members_info.append({
                    'name': m_name,
                    'path': str(mp) if mp else None,
                    'exists': exists,
                    **git_info,
                    'active_leases': leases,
                })
            items.append({
                'workspace': name,
                'is_default': is_default,
                'status': 'missing' if any_missing else 'invalid',
                'error': str(error),
                'adapter': str(raw_adapter) if raw_adapter else None,
                'adapter_exists': adapter_exists,
                'members': members_info,
                'active_lease_count': total_leases,
            })
            continue

        members_info = []
        any_dirty = False
        total_leases = 0
        for member in ws.members.values():
            git_info = _git_summary(member.path)
            if git_info.get('dirty'):
                any_dirty = True
            leases = _read_active_leases(_git_common_dir(member.path))
            total_leases += len(leases)
            members_info.append({
                'name': member.name,
                'path': str(member.path),
                'exists': True,
                **git_info,
                'active_leases': leases,
            })
        items.append({
            'workspace': name,
            'is_default': is_default,
            'status': 'dirty' if any_dirty else 'ok',
            'error': None,
            'adapter': str(ws.adapter),
            'adapter_exists': True,
            'members': members_info,
            'active_lease_count': total_leases,
        })

    return {
        'targets_toml': str(cfg_path),
        'exists': True,
        'default_workspace': default_ws,
        'env_override': env_override,
        'items': items,
    }


def _inspect_boards(boards_root: Path) -> dict:
    open_boards: list[dict] = []
    closed_count = 0
    archived_count = 0
    unreadable: list[str] = []

    if boards_root.is_dir():
        for entry in sorted(p for p in boards_root.iterdir() if p.is_dir()):
            if entry.name == '_archived':
                for arch in sorted(p for p in entry.iterdir() if p.is_dir()):
                    if (arch / 'board.json').is_file():
                        archived_count += 1
                continue
            bpath = entry / 'board.json'
            if not bpath.is_file():
                continue
            data = local_space._read_json(bpath)
            if not isinstance(data, dict) or not isinstance(data.get('requirements'), list):
                unreadable.append(str(bpath))
                continue
            closed = local_space.board_closed(entry)
            if closed is True:
                closed_count += 1
                continue
            c = board_mod.counts(data)
            pending_decisions = [
                {
                    'id': d.get('id'),
                    'question': d.get('question'),
                    'blocking': d.get('blocking') or [],
                    'recommendation': d.get('recommendation'),
                }
                for d in data.get('decisions', [])
                if isinstance(d, dict) and d.get('status') == 'open'
            ]
            lead = data.get('lead') if isinstance(data.get('lead'), dict) else {}
            open_boards.append({
                'id': data.get('id', entry.name),
                'workspace': data.get('workspace'),
                'charter': data.get('charter'),
                'updated_at': data.get('updated_at'),
                'lead': {'vendor': lead.get('vendor'), 'session_id': lead.get('session_id')} if lead else None,
                'counts': {**c, 'requirements': len(data.get('requirements', []))},
                'pending_decisions': pending_decisions,
            })

    return {
        'directory': str(boards_root),
        'open': open_boards,
        'closed_count': closed_count,
        'archived_count': archived_count,
        'unreadable': unreadable,
    }


def _inspect_delivery_queues(queues_dir: Path) -> dict:
    open_queues: list[dict] = []
    finished_count = 0
    unreadable: list[str] = []

    if queues_dir.is_dir():
        for qpath in sorted(queues_dir.glob('*.json')):
            data = local_space._read_json(qpath)
            if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
                unreadable.append(str(qpath))
                continue
            entries = [e for e in data['entries'] if isinstance(e, dict)]
            active = [e for e in entries if e.get('status') not in QUEUE_TERMINAL]
            if not active:
                finished_count += 1
                continue
            summaries = []
            for item in active:
                target = item.get('target') if isinstance(item.get('target'), dict) else {}
                pr = item.get('pr') if isinstance(item.get('pr'), dict) else {}
                summaries.append({
                    'id': item.get('id'),
                    'status': item.get('status'),
                    'kind': target.get('kind'),
                    'workspace': target.get('workspace'),
                    'member': target.get('member'),
                    'branch': target.get('branch'),
                    'pr_number': pr.get('number') or item.get('pr_number'),
                    'next_action': item.get('next_action'),
                })
            open_queues.append({
                'name': qpath.stem,
                'path': str(qpath),
                'open_count': len(active),
                'total_count': len(entries),
                'entries': summaries,
            })

    return {
        'directory': str(queues_dir),
        'open': open_queues,
        'finished_count': finished_count,
        'unreadable': unreadable,
    }


def _inspect_local_space(local_dir: Path, *, sizes: bool, budget_seconds: float) -> dict:
    threshold = local_space.warn_threshold_bytes()
    if not local_dir.is_dir():
        return {
            'path': str(local_dir),
            'exists': False,
            'reclaimable_bytes': 0 if sizes else None,
            'reclaimable_human': '0 B' if sizes else None,
            'cleanable_bytes': 0 if sizes else None,
            'cleanable_human': '0 B' if sizes else None,
            'summary': {},
            'kept_count': 0,
            'partial': False,
            'threshold_bytes': threshold,
            'over_threshold': False,
            'warning': None,
        }

    reset_items, kept_items = local_space.plan_reset(local_dir)
    clean_items = local_space.plan_clean(local_dir)
    summary: dict[str, dict] = {}
    reclaimable = 0 if sizes else None
    cleanable = 0 if sizes else None
    partial = False
    deadline = time.monotonic() + budget_seconds if (sizes and budget_seconds and budget_seconds > 0) else None

    for item in reset_items:
        cat = summary.setdefault(item['category'], {'entries': 0, 'bytes': 0 if sizes else None})
        cat['entries'] += 1
        if sizes:
            if not partial:
                size, cut = local_space.size_of_bounded(Path(item['path']), deadline=deadline)
                reclaimable += size
                cat['bytes'] += size
                if cut:
                    partial = True

    if sizes:
        for item in clean_items:
            if partial:
                break
            size, cut = local_space.size_of_bounded(Path(item['path']), deadline=deadline)
            cleanable += size
            if cut:
                partial = True

    over = bool(sizes and threshold > 0 and reclaimable is not None and reclaimable >= threshold)
    warning = None
    if over:
        prefix = 'at least ' if partial else ''
        warning = (
            f'.local/ has {prefix}{local_space.human(reclaimable)} reclaimable '
            f'({len(reset_items)} entries, threshold {local_space.human(threshold)}). '
            'Run `python3 scripts/harness.py local reset` to inspect.'
        )

    return {
        'path': str(local_dir),
        'exists': True,
        'reclaimable_entries': len(reset_items),
        'reclaimable_bytes': reclaimable,
        'reclaimable_human': local_space.human(reclaimable) if reclaimable is not None else None,
        'cleanable_entries': len(clean_items),
        'cleanable_bytes': cleanable,
        'cleanable_human': local_space.human(cleanable) if cleanable is not None else None,
        'summary': summary,
        'kept_count': len(kept_items),
        'partial': partial,
        'threshold_bytes': threshold,
        'over_threshold': over,
        'warning': warning,
    }


def _inspect_client_drift(harness_primary: Path, cfg_path: Path) -> dict:
    try:
        tracked = agent_adapters.check(harness_primary) if (harness_primary / '.agents/skills').is_dir() else []
    except Exception as error:
        tracked = [f'check failed ({type(error).__name__}: {error})']

    old_env = os.environ.get('GEWUYOU_TARGETS_FILE')
    os.environ['GEWUYOU_TARGETS_FILE'] = str(cfg_path)
    try:
        claude_finding = diagnostics.claude_setup_finding(harness_primary)
    except Exception as error:
        claude_finding = diagnostics.finding('CLAUDE_SETUP_ERROR', 'claude', 'stale', str(error))
    finally:
        if old_env is None:
            os.environ.pop('GEWUYOU_TARGETS_FILE', None)
        else:
            os.environ['GEWUYOU_TARGETS_FILE'] = old_env

    return {
        'tracked': tracked,
        'claude_local': claude_finding,
        'python3_usable': python3_usable(),
    }


def collect_status(
    *,
    harness_root: Path | None = None,
    config_path: Path | None = None,
    local_dir: Path | None = None,
    boards_root: Path | None = None,
    sizes: bool = True,
    size_budget_seconds: float = 1.5,
) -> dict:
    harness_primary = _harness_primary(harness_root)
    cfg_path = _resolve_targets_path(config_path, harness_primary)
    resolved_local = (
        Path(local_dir).expanduser().resolve(strict=False)
        if local_dir is not None
        else (
            Path(os.environ['GEWUYOU_LOCAL_DIR']).expanduser().resolve(strict=False)
            if os.environ.get('GEWUYOU_LOCAL_DIR')
            else (harness_primary / '.local').resolve(strict=False)
        )
    )
    resolved_boards = (
        Path(boards_root).expanduser().resolve(strict=False)
        if boards_root is not None
        else (
            Path(os.environ['GEWUYOU_BOARDS_DIR']).expanduser().resolve(strict=False)
            if local_dir is None and os.environ.get('GEWUYOU_BOARDS_DIR')
            else resolved_local / 'boards'
        )
    )

    harness_git = _git_summary(harness_primary) if (harness_primary / '.git').exists() else {'head': None, 'branch': None, 'dirty': None}
    harness_leases = _read_active_leases(_git_common_dir(harness_primary), only_namespace='harness')
    workspaces = _inspect_workspaces(cfg_path)
    boards = _inspect_boards(resolved_boards)
    queues = _inspect_delivery_queues(resolved_local / 'delivery-queues')
    adapters = wb.adapter_status(harness_primary, cfg_path)
    space = _inspect_local_space(resolved_local, sizes=sizes, budget_seconds=size_budget_seconds)
    client = _inspect_client_drift(harness_primary, cfg_path)

    ws_items = workspaces['items']
    pending_decisions = sum(len(b['pending_decisions']) for b in boards['open'])
    member_leases = sum(w['active_lease_count'] for w in ws_items)
    client_drift_count = len(client['tracked']) + (1 if client['claude_local']['status'] == 'stale' else 0)

    summary = {
        'workspaces_total': len(ws_items),
        'workspaces_ok': sum(1 for w in ws_items if w['status'] == 'ok'),
        'workspaces_dirty': sum(1 for w in ws_items if w['status'] == 'dirty'),
        'workspaces_missing': sum(1 for w in ws_items if w['status'] == 'missing'),
        'workspaces_invalid': sum(1 for w in ws_items if w['status'] == 'invalid'),
        'active_leases': member_leases + len(harness_leases),
        'open_boards': len(boards['open']),
        'pending_decisions': pending_decisions,
        'open_queues': len(queues['open']),
        'adapter_dirty': bool(adapters['dirty']),
        'unregistered_adapters': len(adapters['unregistered_adapters']),
        'broken_adapters': len(adapters['broken_adapters']),
        'client_drift_count': client_drift_count,
        'local_over_threshold': bool(space['over_threshold']),
    }

    return {
        'schema': 1,
        'harness': {
            'primary_checkout': str(harness_primary),
            **harness_git,
            'active_leases': harness_leases,
        },
        'workspaces': workspaces,
        'boards': boards,
        'delivery_queues': queues,
        'adapters': adapters,
        'local_space': space,
        'client_drift': client,
        'summary': summary,
    }


def render_status(report: dict) -> str:
    s = report['summary']
    h = report['harness']
    h_state = 'dirty' if h.get('dirty') else 'clean'
    lines = [
        f"Harness Status · {h['branch'] or '-'}@{h['head'] or '-'} ({h_state})"
        + (f" · self-leases={len(h['active_leases'])}" if h['active_leases'] else ''),
        (
            f"Summary: workspaces {s['workspaces_total']} "
            f"(ok {s['workspaces_ok']}, dirty {s['workspaces_dirty']}, missing {s['workspaces_missing']}, invalid {s['workspaces_invalid']}) · "
            f"leases {s['active_leases']} · boards {s['open_boards']} (D* {s['pending_decisions']}) · "
            f"queues {s['open_queues']}"
        ),
    ]

    # Workspaces
    ws = report['workspaces']
    lines.append('')
    default_label = ws.get('default_workspace') or '(none)'
    env_bit = f" · env={ws['env_override']}" if ws.get('env_override') else ''
    lines.append(f"Workspaces (default: {default_label}{env_bit}):")
    if not ws['items']:
        lines.append('  (none configured)')
    for item in ws['items']:
        badge = item['status'].upper()
        star = ' *' if item['is_default'] else ''
        lease_bit = f" · leases={item['active_lease_count']}" if item['active_lease_count'] else ''
        if item['error']:
            lines.append(f"  [{badge}] {item['workspace']}{star}{lease_bit} — {item['error']}")
        else:
            members = ', '.join(
                f"{m['name']}({m['branch'] or '-'}{'*' if m.get('dirty') else ''})"
                for m in item['members']
            )
            lines.append(f"  [{badge}] {item['workspace']}{star}{lease_bit} · {members}")

    # Open boards & D* decisions
    boards = report['boards']
    lines.append('')
    lines.append(
        f"Boards (open: {len(boards['open'])}, closed: {boards['closed_count']}, archived: {boards['archived_count']}):"
    )
    if not boards['open']:
        lines.append('  (no open boards)')
    for b in boards['open']:
        c = b['counts']
        ws_tag = f"@{b['workspace']}" if b.get('workspace') else ''
        lines.append(
            f"  - {b['id']}{ws_tag}: {b['charter']} "
            f"(▶{c['running']} 审{c['review']} ⛔{c['blocked']} ⚠D*={c['decisions']} ✓{c['done']}/{c['tasks']})"
        )
        for d in b['pending_decisions']:
            rec = f" · 建议: {d['recommendation']}" if d.get('recommendation') else ''
            lines.append(f"      [DECIDE] {d['id']}: {d['question']}{rec}")
    if boards['unreadable']:
        lines.append(f"  [WARN] unreadable boards: {len(boards['unreadable'])}")

    # Delivery queues
    queues = report['delivery_queues']
    lines.append('')
    lines.append(f"Delivery Queues (open: {len(queues['open'])}, finished: {queues['finished_count']}):")
    if not queues['open']:
        lines.append('  (no open delivery queues)')
    for q in queues['open']:
        detail = ', '.join(
            f"{e.get('workspace') or e.get('kind') or '-'}:{e.get('status')}"
            + (f"#{e['pr_number']}" if e.get('pr_number') else '')
            for e in q['entries'][:5]
        )
        lines.append(f"  - {q['name']} ({q['open_count']}/{q['total_count']} active): {detail}")

    # Adapters
    ad = report['adapters']
    lines.append('')
    ad_git = ad.get('git')
    if ad_git:
        git_state = (
            f"dirty (+{ad_git['staged_count']}/~{ad_git['unstaged_count']}/?{ad_git['untracked_count']})"
            if ad_git['dirty'] else 'clean'
        )
        ahead_behind = f", +{ad_git['ahead']}/-{ad_git['behind']}" if ad_git.get('upstream') else ''
        lines.append(f"Adapters ({ad['mode']}): {ad_git['branch']}@{ad_git['head']} {git_state}{ahead_behind}")
    else:
        lines.append(f"Adapters ({ad['mode']}): {len(ad['adapters'])} directory(s)")
    if ad['unregistered_adapters']:
        lines.append('  unbound: ' + ', '.join(ad['unregistered_adapters']))
    if ad['broken_adapters']:
        lines.append('  [INVALID] ' + ', '.join(b['name'] for b in ad['broken_adapters']))

    # .local space
    sp = report['local_space']
    lines.append('')
    if sp['reclaimable_human'] is not None:
        prefix = 'at least ' if sp['partial'] else ''
        badge = '[WARN] ' if sp['over_threshold'] else ''
        lines.append(
            f"Local Space ({sp['path']}): {badge}{prefix}{sp['reclaimable_human']} reclaimable "
            f"({sp.get('reclaimable_entries', 0)} entries, kept {sp['kept_count']})"
        )
        if sp.get('warning'):
            lines.append('  hint: run `python3 scripts/harness.py local reset` to preview cleanup')
    else:
        lines.append(
            f"Local Space ({sp['path']}): {sp.get('reclaimable_entries', 0)} reclaimable entries "
            f"(sizes skipped via --no-size, kept {sp['kept_count']})"
        )

    # Client drift
    cl = report['client_drift']
    claude_status = cl['claude_local']['status']
    tracked_label = 'ok' if not cl['tracked'] else f"{len(cl['tracked'])} drift"
    lines.append('')
    lines.append(
        f"Clients: tracked={tracked_label} · "
        f"claude_local={claude_status} · python3={'ok' if cl['python3_usable'] else 'unavailable'}"
    )
    if claude_status == 'stale':
        lines.append(f"  [DRIFT] {cl['claude_local']['message']} ({cl['claude_local']['recovery']})")
    for item in cl['tracked'][:5]:
        lines.append(f'  [DRIFT] {item}')

    return '\n'.join(lines)


def add_arguments(root_subparsers) -> None:
    p = root_subparsers.add_parser('status', help='read-only global cockpit across workspaces, boards, queues, adapters, .local, and clients')
    p.add_argument('--json', action='store_true')
    p.add_argument('--no-size', action='store_true', help='skip walking .local/ file sizes for instant output')


def run(args) -> int:
    report = collect_status(sizes=not args.no_size)
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_status(report))
    return 0
