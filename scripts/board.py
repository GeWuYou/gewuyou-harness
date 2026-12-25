#!/usr/bin/env python3
"""Manager-mode board: durable requirements, tasks, decisions and evidence for one direction.

Only the lead session writes a board; workers return reports and the lead records
them. The board holds references (lease id, branch, PR, worker id), never copies of
worktree, queue or remote state. State lives in the shared harness `.local/boards/`.

    board.py init <board> --charter TEXT [--workspace W] [--member M]... [--max-parallel N]
    board.py bind <board> --vendor V --session ID [--takeover] [--backend MODE]
    board.py add <board> requirement|task|decision --json OBJECT
    board.py update <board> <id> --json OBJECT
    board.py move <board> <id> <status> [--note TEXT]
    board.py decide <board> <decision-id> --answer TEXT
    board.py close <board> [--reason TEXT] [--force]
    board.py archive <board> [--reason TEXT] [--force]
    board.py show <board> [--json]      progress summary, decisions first
    board.py ready <board>              tasks dispatchable now, up to the free slots
    board.py report <board> <requirement-id>
    board.py list [--all | --archived | --open-only] | statusline | brief --session ID
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import shutil
import sys

from platform_support import file_lock
from task_state import atomic_json, common

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 1
# Board workspace value for harness self-maintenance, matching the `--harness` target kind.
HARNESS_TARGET = 'harness'
BOARD_CLOSED_STATES = {'closed', 'archived'}
REQUIREMENT_TERMINAL = {'reported', 'cancelled'}
TASK_TERMINAL = {'done', 'cancelled'}
KINDS = ('bug', 'optimize', 'refactor', 'feature', 'other')
REQUIREMENT_FLOW = {
    'intake': {'planned', 'blocked', 'cancelled'},
    'planned': {'in_progress', 'blocked', 'cancelled'},
    'in_progress': {'verifying', 'blocked', 'cancelled'},
    'verifying': {'delivered', 'in_progress', 'blocked', 'cancelled'},
    'delivered': {'reported', 'in_progress'},
    'blocked': {'intake', 'planned', 'in_progress', 'verifying', 'cancelled'},
    'reported': set(), 'cancelled': set()}
TASK_FLOW = {
    'pending': {'ready', 'blocked', 'cancelled'},
    'ready': {'running', 'blocked', 'cancelled'},
    'running': {'review', 'blocked', 'cancelled'},
    'review': {'accepted', 'correcting', 'blocked', 'cancelled'},
    'correcting': {'review', 'blocked', 'cancelled'},
    'accepted': {'publishing', 'done', 'blocked'},
    'publishing': {'done', 'blocked'},
    'blocked': {'pending', 'ready', 'running', 'review', 'cancelled'},
    'done': set(), 'cancelled': set()}
SATISFIED = {'accepted', 'publishing', 'done'}
ACTIVE = {'ready', 'running', 'review', 'correcting', 'accepted', 'publishing', 'blocked'}
FIELDS = {
    'requirement': {'title', 'kind', 'source', 'priority', 'acceptance', 'before', 'after', 'comparisons', 'notes'},
    'task': {'objective', 'member', 'owned_scope', 'forbidden_scope', 'depends_on', 'validation', 'worker',
             'lease_id', 'checkout', 'branch', 'commits', 'pr', 'delivery_note', 'blockers', 'next_action'},
    'decision': {'question', 'options', 'blocking', 'recommendation'}}


class BoardError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise BoardError(message)


def now():
    return datetime.now(UTC).isoformat(timespec='seconds')


def common_dir(root):
    """The Git common directory, read from `.git` files when possible.

    The status line calls this on every refresh, so the usual layouts (a primary
    `.git` directory or a linked worktree's `gitdir:` file) avoid a git process.
    """
    marker = Path(root) / '.git'
    try:
        if marker.is_dir():
            return marker.resolve()
        text = marker.read_text(encoding='utf-8').strip()
        if text.startswith('gitdir:'):
            gitdir = Path(text[len('gitdir:'):].strip())
            gitdir = gitdir if gitdir.is_absolute() else Path(root) / gitdir
            pointer = gitdir / 'commondir'
            if pointer.is_file():
                value = Path(pointer.read_text(encoding='utf-8').strip())
                return (value if value.is_absolute() else gitdir / value).resolve()
    except OSError:
        pass
    return common(root)


def boards_dir(root=ROOT):
    """Shared across harness worktrees, like delivery queues; GEWUYOU_BOARDS_DIR overrides it for tests."""
    override = os.environ.get('GEWUYOU_BOARDS_DIR')
    return Path(override) if override else common_dir(root).parent / '.local/boards'


def identity(value):
    require(isinstance(value, str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,47}', value or ''),
            'board id must be lowercase letters, digits and hyphens (max 48)')
    return value


def backend_name(value):
    require(isinstance(value, str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,31}', value or ''),
            'backend must be lowercase letters, digits and hyphens (max 32)')
    return value


def is_closed(data):
    """True when a board has been explicitly closed or archived (schema 1 absent status means open)."""
    return (data or {}).get('status') in BOARD_CLOSED_STATES


class Board:
    def __init__(self, board_id, directory=None):
        self.id = identity(board_id)
        self.directory = Path(directory or boards_dir()) / self.id
        self.path = self.directory / 'board.json'
        self.archived_directory = self.directory.parent / '_archived' / self.id
        self.archived_path = self.archived_directory / 'board.json'

    def _load(self, path):
        data = json.loads(path.read_text(encoding='utf-8'))
        require(data.get('schema') == SCHEMA and data.get('id') == self.id, 'unsupported or mismatched board file')
        return data

    def read(self):
        require(self.path.is_file(), f'board {self.id} does not exist; run init first')
        return self._load(self.path)

    def read_any(self):
        if self.path.is_file():
            return self._load(self.path)
        if self.archived_path.is_file():
            return self._load(self.archived_path)
        raise BoardError(f'board {self.id} does not exist; run init first')

    @contextmanager
    def change(self, action, ref=None, note=None, *, allow_closed=False):
        self.directory.mkdir(parents=True, exist_ok=True)
        with file_lock(self.directory / 'board.lock'):
            data = self.read()
            if not allow_closed:
                require(not is_closed(data), f"board {self.id} is {data.get('status')}; mutations are disallowed")
            yield data
            data['revision'] += 1
            data['updated_at'] = now()
            data['events'].append({'revision': data['revision'], 'at': data['updated_at'], 'action': action,
                                   **({'ref': ref} if ref else {}), **({'note': note} if note else {})})
            atomic_json(self.path, data)


def init(board, charter, workspace=None, members=(), max_parallel=3):
    require(charter and charter.strip(), 'a charter describing the direction is required')
    require(1 <= max_parallel <= 8, 'max-parallel must be between 1 and 8')
    board.directory.mkdir(parents=True, exist_ok=True)
    with file_lock(board.directory / 'board.lock'):
        require(not board.path.exists(), f'board {board.id} already exists')
        stamp = now()
        data = {'schema': SCHEMA, 'id': board.id, 'status': 'open', 'charter': charter.strip(), 'workspace': workspace,
                'members': list(members), 'lead': None, 'revision': 0, 'created_at': stamp, 'updated_at': stamp,
                'policy': {'max_parallel': max_parallel, 'correction_budget': 2},
                'requirements': [], 'tasks': [], 'decisions': [],
                'events': [{'revision': 0, 'at': stamp, 'action': 'init'}]}
        atomic_json(board.path, data)
    return data


def bind(board, vendor, session, takeover=False, backend=None):
    require(vendor and session, 'vendor and session are required')
    if backend is not None:
        backend = backend_name(backend)
    note = f'{vendor}:{session}' + (f' backend={backend}' if backend else '')
    with board.change('bind', note=note) as data:
        lead = data.get('lead') or {}
        same_session = bool(lead) and lead.get('session_id') == session
        require(takeover or not lead or same_session,
                f"board is bound to {lead.get('vendor')}:{lead.get('session_id')}; "
                'rebinding needs --takeover after confirming that session no longer leads it')
        effective_backend = backend if backend is not None else (
            lead.get('backend') if same_session and lead.get('vendor') == vendor else None
        )
        new_lead = {'vendor': vendor, 'session_id': session, 'bound_at': now()}
        if effective_backend:
            new_lead['backend'] = effective_backend
        data['lead'] = new_lead
    return data['lead']


def find(data, item_id):
    for kind, items in (('requirement', data['requirements']), ('task', data['tasks']),
                        ('decision', data['decisions'])):
        for item in items:
            if item['id'] == item_id:
                return kind, item
    raise BoardError(f'unknown id {item_id}')


def check_fields(kind, values):
    require(isinstance(values, dict), 'expected a JSON object')
    unknown = set(values) - FIELDS[kind]
    require(not unknown, f'unknown {kind} fields: {sorted(unknown)}')
    if 'kind' in values:
        require(values['kind'] in KINDS, f'kind must be one of {KINDS}')
    for name in ('owned_scope', 'forbidden_scope', 'depends_on', 'validation', 'commits', 'blockers', 'options', 'blocking'):
        if name in values:
            require(isinstance(values[name], list), f'{name} must be a list')
    if 'comparisons' in values:
        require(isinstance(values['comparisons'], list) and all(
            isinstance(c, dict) and set(c) <= {'label', 'before', 'after', 'focus'}
            and all(isinstance(c.get(k), str) and c[k].strip() for k in ('label', 'before', 'after'))
            and isinstance(c.get('focus', ''), str) for c in values['comparisons']),
            'comparisons items need label, before and after image paths, and an optional focus')
    if 'acceptance' in values:
        require(isinstance(values['acceptance'], list) and all(isinstance(a, dict) and a.get('what') and a.get('how')
                for a in values['acceptance']), 'acceptance items need what and how')
        for index, item in enumerate(values['acceptance'], 1):
            item.setdefault('id', f'A{index}')
            item.setdefault('by', 'agent')
            require(item['by'] in ('auto', 'agent', 'human'), 'acceptance by must be auto, agent or human')
            item.setdefault('passes', None)
            item.setdefault('evidence', None)


def overlaps(left, right):
    a, b = left.strip('/').rstrip('*').rstrip('/'), right.strip('/').rstrip('*').rstrip('/')
    return not a or not b or a == b or a.startswith(b + '/') or b.startswith(a + '/')


def scope_conflicts(task, data, directory, statuses=None):
    """Tasks in any open board of the same workspace that own an overlapping scope of the same member.

    `statuses` limits which task states count; by default active and pending tasks do.
    """
    statuses = ACTIVE | {'pending'} if statuses is None else statuses
    conflicts = []
    this_workspace = data.get('workspace')
    for path in sorted(Path(directory).glob('*/board.json')):
        other = json.loads(path.read_text(encoding='utf-8'))
        if is_closed(other):
            continue
        other_workspace = other.get('workspace')
        if this_workspace and other_workspace and this_workspace != other_workspace:
            continue
        for item in other['tasks']:
            if item['id'] == task['id'] and other['id'] == data['id']:
                continue
            if item['status'] in statuses and item.get('member') == task.get('member'):
                if any(overlaps(a, b) for a in task.get('owned_scope', []) for b in item.get('owned_scope', [])):
                    conflicts.append(f"{other['id']}:{item['id']}")
    return conflicts


def add_item(board, kind, values):
    require(kind in ('requirement', 'decision'), 'tasks are added with add_task')
    check_fields(kind, values)
    with board.change(f'add-{kind}') as data:
        if kind == 'requirement':
            require(values.get('title'), 'a requirement needs a title')
            item = {'id': f"R{len(data['requirements']) + 1}", 'status': 'intake', 'kind': 'other', 'priority': 'P2',
                    'acceptance': [], 'before': None, 'after': None, 'report': None, **values}
            data['requirements'].append(item)
        else:
            require(values.get('question'), 'a decision needs a question')
            item = {'id': f"D{len(data['decisions']) + 1}", 'status': 'open', 'answer': None,
                    'options': [], 'blocking': [], **values}
            data['decisions'].append(item)
    return item


def add_task(board, requirement_id, values):
    check_fields('task', values)
    require(values.get('objective') and values.get('member'), 'a task needs objective and member')
    require(values.get('owned_scope'), 'a task needs a non-empty owned_scope')
    with board.change('add-task', ref=requirement_id) as data:
        kind, requirement = find(data, requirement_id)
        require(kind == 'requirement', f'{requirement_id} is not a requirement')
        require(requirement['status'] not in ('reported', 'cancelled'), f'{requirement_id} is closed')
        siblings = [t for t in data['tasks'] if t['requirement'] == requirement_id]
        item = {'id': f'{requirement_id}.T{len(siblings) + 1}', 'requirement': requirement_id, 'status': 'pending',
                'depends_on': [], 'forbidden_scope': [], 'validation': [], 'commits': [], 'blockers': [],
                'worker': None, 'corrections': 0, **values}
        for dependency in item['depends_on']:
            require(find(data, dependency)[0] == 'task', f'{dependency} is not a task')
        data['tasks'].append(item)
        conflicts = scope_conflicts(item, data, board.directory.parent)
    return item, conflicts


def update(board, item_id, values):
    with board.change('update', ref=item_id) as data:
        kind, item = find(data, item_id)
        check_fields(kind, values)
        item.update(values)
    return item


def next_step(flow, start, goal):
    """The first working state on the shortest path to `goal`; blocked and cancelled are never suggested."""
    queue, seen = [(state, state) for state in sorted(flow[start])], {start, 'blocked', 'cancelled'}
    while queue:
        first, state = queue.pop(0)
        if state in seen:
            continue
        if state == goal:
            return first
        seen.add(state)
        queue += [(first, following) for following in sorted(flow[state])]
    return None


def move(board, item_id, status, note=None):
    with board.change(f'move:{status}', ref=item_id, note=note) as data:
        kind, item = find(data, item_id)
        flow = REQUIREMENT_FLOW if kind == 'requirement' else TASK_FLOW if kind == 'task' else None
        require(flow is not None, 'decisions change through decide')
        if kind == 'task' and item['status'] == 'pending' and status == 'running':
            # Dispatching a pending task passes through ready under the same checks `ready` applies.
            reason = wait_reason(item, data, board.directory.parent)
            require(not reason, f'{item_id}: cannot start: {reason}; see `board.py ready {board.id}`')
            item['status'] = 'ready'
            data['revision'] += 1
            data['events'].append({'revision': data['revision'], 'at': now(), 'action': 'move:ready', 'ref': item_id})
        step = next_step(flow, item['status'], status) if status in flow else None
        require(status in flow.get(item['status'], set()),
                f"{item_id}: {item['status']} -> {status} is not allowed; allowed: {sorted(flow[item['status']])}"
                + (f'; next: `board.py move {board.id} {item_id} {step}`' if step else ''))
        if kind == 'task':
            if status == 'running':
                pending = [d for d in item['depends_on'] if find(data, d)[1]['status'] not in SATISFIED]
                require(not pending, f'{item_id} waits for {pending}')
                running = sum(t['status'] in ('running', 'correcting') for t in data['tasks'])
                require(running < data['policy']['max_parallel'],
                        f"max_parallel {data['policy']['max_parallel']} reached; wait for a worker to finish")
            if status == 'correcting':
                require(item['corrections'] < data['policy']['correction_budget'],
                        f'{item_id} used its correction budget; move it to blocked and record a decision')
                item['corrections'] += 1
        else:
            if status == 'delivered':
                open_tasks = [t['id'] for t in data['tasks'] if t['requirement'] == item_id
                              and t['status'] not in ('done', 'cancelled')]
                require(not open_tasks, f'{item_id} still has open tasks {open_tasks}')
                require(item.get('after'), f'{item_id} needs after evidence before delivery')
            if status == 'reported':
                require(item.get('report'), f'{item_id} needs a generated report first')
        item['status'] = status
        if note:
            item.setdefault('notes', [])
            if isinstance(item['notes'], list):
                item['notes'].append({'at': now(), 'status': status, 'note': note})
    return item


def decide(board, decision_id, answer):
    require(answer and answer.strip(), 'an answer is required')
    with board.change('decide', ref=decision_id) as data:
        kind, item = find(data, decision_id)
        require(kind == 'decision' and item['status'] == 'open', f'{decision_id} is not an open decision')
        item.update(status='resolved', answer=answer.strip(), resolved_at=now())
    return item


def _close_data(data, *, reason=None, force=False, allow_already_closed=False):
    if not allow_already_closed:
        require(not is_closed(data), f"board {data['id']} is already {data.get('status')}")
    open_reqs = [r for r in data.get('requirements', []) if r.get('status') not in REQUIREMENT_TERMINAL]
    open_tasks = [t for t in data.get('tasks', []) if t.get('status') not in TASK_TERMINAL]
    open_decisions = [d for d in data.get('decisions', []) if d.get('status') == 'open']
    if (open_reqs or open_tasks or open_decisions) and not force:
        parts = []
        if open_reqs:
            parts.append(f"requirements {[r['id'] for r in open_reqs]}")
        if open_tasks:
            parts.append(f"tasks {[t['id'] for t in open_tasks]}")
        if open_decisions:
            parts.append(f"decisions {[d['id'] for d in open_decisions]}")
        raise BoardError(
            f"board {data['id']} still has open {', '.join(parts)}; finish/cancel them first or pass --force"
        )
    stamp = now()
    cancelled = {'requirements': [], 'tasks': [], 'decisions': []}
    if force:
        note_text = f"board closed: {reason.strip()}" if reason and reason.strip() else 'board closed with --force'
        for r in open_reqs:
            r['status'] = 'cancelled'
            cancelled['requirements'].append(r['id'])
        for t in open_tasks:
            t['status'] = 'cancelled'
            cancelled['tasks'].append(t['id'])
        for d in open_decisions:
            d.update(status='cancelled', resolved_at=stamp, answer=note_text)
            cancelled['decisions'].append(d['id'])
    data['status'] = 'closed'
    data.setdefault('closed_at', stamp)
    if reason and reason.strip():
        data['close_reason'] = reason.strip()
    return cancelled


def close(board, reason=None, force=False):
    """Mark a board explicitly closed so abandoned or completed boards do not stay open."""
    with board.change('close', note=reason.strip() if reason and reason.strip() else None, allow_closed=True) as data:
        cancelled = _close_data(data, reason=reason, force=force, allow_already_closed=False)
    return {
        'id': board.id,
        'status': 'closed',
        'closed_at': data['closed_at'],
        **({'close_reason': data['close_reason']} if data.get('close_reason') else {}),
        'cancelled': cancelled,
    }


def archive(board, reason=None, force=False):
    """Close (if needed), strip non-kept scratch, and move the board into `_archived/<id>`."""
    import local_space

    require(board.path.is_file(), f'board {board.id} does not exist in active boards')
    require(not board.archived_directory.exists(), f'archived board {board.id} already exists at {board.archived_directory}')
    clean_reason = reason.strip() if reason and reason.strip() else None
    with board.change('archive', note=clean_reason, allow_closed=True) as data:
        require(data.get('status') != 'archived', f'board {board.id} is already archived')
        cancelled = _close_data(data, reason=clean_reason, force=force, allow_already_closed=True)
        stamp = now()
        data['status'] = 'archived'
        data['archived_at'] = stamp
        if clean_reason:
            data['archive_reason'] = clean_reason

    removed_scratch = []
    for child in sorted(board.directory.iterdir()):
        if child.name not in local_space.KEEP_IN_BOARD:
            local_space.remove(child)
            removed_scratch.append(child.name)

    board.archived_directory.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(board.directory), str(board.archived_directory))
    return {
        'id': board.id,
        'status': 'archived',
        'archived_at': data['archived_at'],
        'archived_path': str(board.archived_directory),
        **({'archive_reason': data['archive_reason']} if data.get('archive_reason') else {}),
        'cancelled': cancelled,
        'removed_scratch': removed_scratch,
    }


def counts(data):
    tasks = [t['status'] for t in data['tasks']]
    return {'running': sum(s in ('running', 'correcting') for s in tasks), 'review': tasks.count('review'),
            'blocked': tasks.count('blocked'), 'decisions': sum(d['status'] == 'open' for d in data['decisions']),
            'done': tasks.count('done'), 'tasks': len(tasks)}


# Task states whose owned scope still holds the files: work in progress or a PR not yet merged.
SCOPE_HOLDING = ACTIVE - {'ready', 'blocked'}


def wait_reason(task, data, directory, selected=()):
    """Why a task cannot start now apart from free slots, or None. `selected` are tasks starting in the same pass."""
    status = {t['id']: t['status'] for t in data['tasks']}
    blocking = {ref for d in data['decisions'] if d['status'] == 'open' for ref in d['blocking']}
    pending = [d for d in task['depends_on'] if status.get(d) not in SATISFIED]
    if pending:
        return f"depends on {', '.join(pending)}"
    if task['id'] in blocking or task['requirement'] in blocking:
        return 'blocked by an open decision'
    held = scope_conflicts(task, data, directory, SCOPE_HOLDING)
    held += [f"{data['id']}:{other['id']}" for other in selected if other.get('member') == task.get('member')
             and any(overlaps(a, b) for a in task.get('owned_scope', []) for b in other.get('owned_scope', []))]
    return f"scope overlaps {', '.join(held)}" if held else None


def ready(data, directory):
    """Pending or ready tasks that can start now, filling every free slot.

    A task is dispatchable when its dependencies are satisfied, no open decision blocks it,
    and its owned scope overlaps neither a scope-holding task in any open board of the workspace
    nor a task selected earlier in this pass. Selection follows board order and stops at the
    free slot count; the rest are reported with the reason they wait.
    """
    free = max(0, data['policy']['max_parallel'] - counts(data)['running'])
    selected, waiting = [], []
    for task in data['tasks']:
        if task['status'] not in ('pending', 'ready'):
            continue
        reason = wait_reason(task, data, directory, selected) or ('no free slot' if len(selected) >= free else None)
        if reason:
            waiting.append({'id': task['id'], 'reason': reason})
        else:
            selected.append(task)
    return {'board': data['id'], 'max_parallel': data['policy']['max_parallel'], 'free_slots': free,
            'ready': [{'id': t['id'], 'objective': t.get('objective'), 'owned_scope': t.get('owned_scope', [])}
                      for t in selected],
            'waiting': waiting}


def show(data):
    c = counts(data)
    status_tag = f" [{data['status']}]" if is_closed(data) else ''
    lead_backend = (data.get('lead') or {}).get('backend')
    lines = [f"主管台账 {data['id']}{status_tag} · {data['charter']}" + (f" · 产品 {data['workspace']}" if data.get('workspace') else '')
             + (f" · 后端 {lead_backend}" if lead_backend else ''),
             f"任务 {c['tasks']}：进行中 {c['running']} · 待审 {c['review']} · 阻塞 {c['blocked']} · 完成 {c['done']}"
             f" · 需要你决定 {c['decisions']}（rev {data['revision']}，{data['updated_at']}）"]
    open_decisions = [d for d in data['decisions'] if d['status'] == 'open']
    if open_decisions:
        lines.append('需要你决定：')
        lines += [f"  {d['id']} {d['question']}" + (f"（阻塞 {', '.join(d['blocking'])}）" if d['blocking'] else '')
                  + (f" 建议：{d['recommendation']}" if d.get('recommendation') else '') for d in open_decisions]
    for label, states in (('进行中', ('running', 'correcting')), ('待审', ('review',)), ('阻塞', ('blocked',)),
                          ('待交付', ('accepted', 'publishing')), ('待派发', ('pending', 'ready'))):
        rows = [t for t in data['tasks'] if t['status'] in states]
        if rows:
            lines.append(f'{label}：')
            for t in rows:
                extra = [t['status']] + ([f"worker {t['worker'].get('agent_id')}"] if isinstance(t.get('worker'), dict) else [])
                extra += [f"PR {t['pr']}"] if t.get('pr') else []
                extra += [f"阻塞原因 {'; '.join(t['blockers'])}"] if t.get('blockers') else []
                lines.append(f"  {t['id']} {t['objective']}（{' · '.join(extra)}）")
    if data['requirements']:
        lines.append('需求：')
        for r in data['requirements']:
            own = [t for t in data['tasks'] if t['requirement'] == r['id'] and t['status'] != 'cancelled']
            done = sum(t['status'] == 'done' for t in own)
            lines.append(f"  {r['id']} [{r['status']}] {r['title']} — 任务 {done}/{len(own)}")
    return '\n'.join(lines)


def evidence_lines(block):
    if not block:
        return ['  （未记录）']
    lines = [f"  {block.get('summary', '').strip() or '（无摘要）'}"]
    for key in ('sha', 'pr', 'merge_sha'):
        if block.get(key):
            lines.append(f'  {key}: {block[key]}')
    lines += [f'  - {e}' for e in block.get('evidence') or []]
    return lines


STATUS_WORDS = {'intake': '待处理', 'planned': '已计划', 'in_progress': '进行中', 'verifying': '验证中',
                'delivered': '已交付', 'reported': '已交付', 'blocked': '阻塞', 'cancelled': '已取消'}


def image_link(path, directory):
    """A Markdown image target relative to the report, so local previews resolve it."""
    try:
        target = os.path.relpath(Path(path), directory)
    except ValueError:  # another Windows drive has no relative form
        target = str(Path(path))
    target = target.replace(os.sep, '/')
    return f'<{target}>' if re.search(r'[\s()<>]', target) else target


def comparison_lines(comparisons, directory):
    """Paired before/after captures side by side, one scenario per row (docs/reporting.md)."""
    if not comparisons:
        return []
    lines = ['', '### 前后对比', '', '| 场景 | 之前 | 之后 |', '| --- | --- | --- |']
    for c in comparisons:
        label = c['label'].replace('|', '\\|')
        lines.append(f"| {label} | ![{label} 之前]({image_link(c['before'], directory)}) "
                     f"| ![{label} 之后]({image_link(c['after'], directory)}) |")
    focus = [f"- {c['label']}：{c['focus']}" for c in comparisons if c.get('focus')]
    return lines + (['', '看点：', *focus] if focus else [])


def conclusion(item, accepted, unverified):
    after = item.get('after') or {}
    word = STATUS_WORDS.get(item['status'], item['status'])
    if after.get('merge_sha'):
        word += f"（已合并 {after['merge_sha']}）"
    total = len(accepted) + len(unverified)
    text = f'结论：{word} · 验收 {len(accepted)}/{total} 通过'
    return text + (f'，{len(unverified)} 项未验证或未通过' if unverified else '')


def report(board, requirement_id):
    """Render the requirement in the shared report order: before, change, after, verification, open items."""
    with board.change('report', ref=requirement_id) as data:
        kind, item = find(data, requirement_id)
        require(kind == 'requirement', f'{requirement_id} is not a requirement')
        tasks = [t for t in data['tasks'] if t['requirement'] == requirement_id and t['status'] != 'cancelled']
        decisions = [d for d in data['decisions'] if d['status'] == 'open'
                     and (requirement_id in d['blocking'] or any(t['id'] in d['blocking'] for t in tasks))]
        accepted = [a for a in item['acceptance'] if a.get('passes') is True]
        unverified = [a for a in item['acceptance'] if a.get('passes') is not True]
        directory = board.directory / 'reports'
        lines = [f"# {requirement_id} {item['title']}", '', conclusion(item, accepted, unverified),
                 f"类型：{item['kind']} · 优先级：{item['priority']} · 状态：{item['status']}",
                 f"原始需求：{item.get('source') or '（未记录）'}",
                 '', '## 之前', *evidence_lines(item.get('before')), '', '## 改动']
        for t in tasks:
            lines.append(f"- {t['id']} [{t['status']}] {t['objective']} · {t['member']} · "
                         f"{', '.join(t['owned_scope'])}" + (f" · PR {t['pr']}" if t.get('pr') else '')
                         + (f" · commits {', '.join(t['commits'])}" if t.get('commits') else ''))
        if not tasks:
            lines.append('- （无任务记录）')
        lines += ['', '## 之后', *evidence_lines(item.get('after')),
                  *comparison_lines(item.get('comparisons'), directory)]
        lines += ['', '## 验证', '', '已运行且通过：']
        lines += [f"- {a['id']} {a['what']}：{a.get('evidence') or '（无证据记录）'}" for a in accepted] or ['- （无）']
        lines += ['', '未验证或未通过：']
        lines += [f"- {a['id']} {a['what']}（{a['by']}，passes={a.get('passes')}）" for a in unverified] or ['- （无）']
        risks = [b for t in tasks for b in t.get('blockers') or []]
        steps = [f"- {t['id']}: {t['next_action']}" for t in tasks if t.get('next_action')]
        remaining = [('风险与阻塞', [f'- {r}' for r in risks]),
                     ('需要你决定', [f"- {d['id']} {d['question']}" for d in decisions]),
                     ('下一步', steps)]
        if any(entries for _, entries in remaining):
            lines += ['', '## 遗留']
            for title, entries in remaining:
                if entries:
                    lines += ['', f'{title}：', *entries]
        lines += ['', '状态词：已实现 ≠ 已合并 ≠ 已部署 ≠ 已验收；以上只列台账记录的证据。']
        text = '\n'.join(lines) + '\n'
        path = directory / f'{requirement_id}.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
        item['report'] = {'path': path.as_posix(), 'generated_at': now(), 'revision': data['revision'] + 1}
    return text


def all_boards(directory=None, *, include_archived=False):
    directory = Path(directory or boards_dir())
    items = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(directory.glob('*/board.json'))]
    if include_archived and (directory / '_archived').is_dir():
        items += [json.loads(p.read_text(encoding='utf-8')) for p in sorted((directory / '_archived').glob('*/board.json'))]
    return items


def bound(session, directory=None):
    matches = [b for b in all_boards(directory) if not is_closed(b) and (b.get('lead') or {}).get('session_id') == session]
    return matches[0] if len(matches) == 1 else None


def statusline(payload, directory=None):
    model = (payload.get('model') or {}).get('display_name') or ''
    folder = Path((payload.get('workspace') or {}).get('current_dir') or payload.get('cwd') or '.').name
    parts = [p for p in (model, folder) if p]
    try:
        data = bound(payload.get('session_id'), directory) if payload.get('session_id') else None
    except Exception:  # A status line must render even when board state is unreadable.
        return ' · '.join([*parts, '主管[?]'])
    if data:
        c = counts(data)
        label = f"{data['id']}@{data['workspace']}" if data.get('workspace') else data['id']
        parts.append(f"主管[{label}] ▶{c['running']} 审{c['review']} ⛔{c['blocked']} ⚠需你{c['decisions']} ✓{c['done']}")
    return ' · '.join(parts)


def harness_board(data):
    """A board initialized with `--workspace harness` maintains the harness itself, not a product workspace."""
    return (data or {}).get('workspace') == HARNESS_TARGET


def brief(session, directory=None):
    """Bounded board summary for session-start/compaction context, or None."""
    data = bound(session, directory)
    if not data:
        return None
    if harness_board(data):
        scope = ('Harness self-maintenance board: there is no product workspace; use the session receipt and '
                 '`--harness` for worktree, publication and merge helpers.\n')
    elif data.get('workspace'):
        scope = (f"Product workspace `{data['workspace']}`: pass `--workspace {data['workspace']}` to every harness "
                 'command; never rely on the default workspace.\n')
    else:
        scope = ''
    lead_backend = (data.get('lead') or {}).get('backend')
    backend_line = (
        f'Recorded execution backend: `{lead_backend}` (keep using it unless the user changes it).\n'
        if lead_backend else ''
    )
    text = (f"Bound manager board `{data['id']}` (gewuyou-team-lead). Run `python3 scripts/board.py show {data['id']}` "
            'before acting; the board outranks conversation memory.\n' + scope + backend_line + show(data))
    return text if len(text) <= 3000 else text[:3000] + f'\n...[truncated; run `python3 scripts/board.py show {data["id"]}`]'



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('init'); p.add_argument('board'); p.add_argument('--charter', required=True)
    p.add_argument('--workspace', required=True,
                   help='product workspace this direction belongs to; `harness` for harness self-maintenance')
    p.add_argument('--member', action='append', default=[])
    p.add_argument('--max-parallel', type=int, default=3)
    p = sub.add_parser('bind'); p.add_argument('board'); p.add_argument('--vendor', required=True)
    p.add_argument('--session', required=True); p.add_argument('--takeover', action='store_true')
    p.add_argument('--backend', help='optional client execution backend slug (e.g. antigravity-swarm, subagent)')
    p = sub.add_parser('add'); p.add_argument('board'); p.add_argument('kind', choices=sorted(FIELDS))
    p.add_argument('--json', required=True, help='JSON object; tasks need "requirement"')
    p = sub.add_parser('update'); p.add_argument('board'); p.add_argument('id'); p.add_argument('--json', required=True)
    p = sub.add_parser('move'); p.add_argument('board'); p.add_argument('id'); p.add_argument('status')
    p.add_argument('--note')
    p = sub.add_parser('decide'); p.add_argument('board'); p.add_argument('id'); p.add_argument('--answer', required=True)
    p = sub.add_parser('close'); p.add_argument('board'); p.add_argument('--reason'); p.add_argument('--force', action='store_true')
    p = sub.add_parser('archive'); p.add_argument('board'); p.add_argument('--reason'); p.add_argument('--force', action='store_true')
    p = sub.add_parser('show'); p.add_argument('board'); p.add_argument('--json', action='store_true')
    p = sub.add_parser('ready', help='tasks that can be dispatched now, up to the free slots')
    p.add_argument('board')
    p = sub.add_parser('report'); p.add_argument('board'); p.add_argument('id')
    p = sub.add_parser('list')
    p.add_argument('--all', action='store_true', help='include archived boards')
    p.add_argument('--archived', action='store_true', help='list archived boards only')
    p.add_argument('--open-only', action='store_true', help='list open boards only')
    sub.add_parser('statusline')
    p = sub.add_parser('brief'); p.add_argument('--session', required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'statusline':
            raw = sys.stdin.read()
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                payload = {}
            print(statusline(payload if isinstance(payload, dict) else {}))
            return 0
        if args.action == 'brief':
            print(brief(args.session) or '')
            return 0
        if args.action == 'list':
            items = all_boards(include_archived=args.all or args.archived)
            if args.archived:
                items = [b for b in items if b.get('status') == 'archived']
            elif args.open_only:
                items = [b for b in items if not is_closed(b)]
            for data in items:
                c = counts(data)
                lead = data.get('lead') or {}
                tag = f" [{data['status']}]" if is_closed(data) else ''
                print(f"{data['id']}{tag}: {data['charter']} | lead {lead.get('vendor', '-')}:{lead.get('session_id', '-')} | "
                      f"▶{c['running']} 审{c['review']} ⛔{c['blocked']} ⚠{c['decisions']} ✓{c['done']}/{c['tasks']}")
            return 0
        board = Board(args.board)
        values = json.loads(args.json) if getattr(args, 'json', None) and isinstance(args.json, str) else None
        if args.action == 'init':
            result = init(board, args.charter, args.workspace, args.member, args.max_parallel)
        elif args.action == 'bind':
            result = bind(board, args.vendor, args.session, args.takeover, backend=args.backend)
        elif args.action == 'add' and args.kind == 'task':
            require(isinstance(values, dict) and values.get('requirement'), 'task JSON needs "requirement"')
            parent = values.pop('requirement')
            item, conflicts = add_task(board, parent, values)
            result = {**item, 'scope_conflicts': conflicts}
        elif args.action == 'add':
            result = add_item(board, args.kind, values)
        elif args.action == 'update':
            result = update(board, args.id, values)
        elif args.action == 'move':
            result = move(board, args.id, args.status, args.note)
        elif args.action == 'decide':
            result = decide(board, args.id, args.answer)
        elif args.action == 'close':
            result = close(board, args.reason, args.force)
        elif args.action == 'archive':
            result = archive(board, args.reason, args.force)
        elif args.action == 'report':
            print(report(board, args.id), end='')
            return 0
        elif args.action == 'ready':
            result = ready(board.read(), board.directory.parent)
        else:
            data = board.read_any()
            print(json.dumps(data, indent=2, ensure_ascii=False) if args.json else show(data))
            return 0
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (BoardError, json.JSONDecodeError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
