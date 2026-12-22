"""Durable local task metadata shared by publication and worktree helpers."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, UTC
import ast
import json
import os
from pathlib import Path
import subprocess
import tempfile

from platform_support import file_lock, replace_file


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def common(root):
    return Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()


def prefix():
    value = os.environ.get('GEWUYOU_MARKER_PREFIX', 'workspace')
    if not value or not value.replace('-', '').replace('_', '').isalnum():
        raise ValueError('Invalid task marker namespace')
    return value


def lease_path(root, namespace=None):
    return common(root) / ((namespace or prefix()) + '-worktree-manager-leases.json')


@contextmanager
def locked(root):
    with file_lock(common(root) / (prefix() + '-worktree-manager.lock')):
        yield


@contextmanager
def command_guard(root, exclusive=False, namespace=None, common_dir=None):
    """Prevent recovery from racing a command in the same registered checkout."""
    import hashlib
    identity=hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:24]
    directory = Path(common_dir) if common_dir is not None else common(root)
    path=directory/((namespace or prefix())+'-checkout-'+identity+'.lock')
    with ExitStack() as stack:
        try:
            stack.enter_context(file_lock(path, shared=not exclusive, blocking=False))
        except BlockingIOError as error:
            raise RuntimeError('Checkout is in use; preserve its task and retry after the active command') from error
        yield


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        replace_file(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read(root, namespace=None):
    path = lease_path(root, namespace)
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    if raw.get('version') not in (1, 2) or not isinstance(raw.get('leases'), dict):
        raise ValueError('Invalid task leases; preserve metadata and repair the registry')
    if any(not str(k).isdigit() or not isinstance(v, dict) for k, v in raw['leases'].items()):
        raise ValueError('Invalid task lease entries')
    # Older helpers stringify every field on a read/write cycle. Decode only
    # known structured fields with literal parsing, never eval or guessed text.
    for lease in raw['leases'].values():
        for field,kind in [('limits',list),('pr',dict),('delivery_proof',dict),('disposition',dict),('legacy_origin',dict)]:
            if field not in lease:
                continue
            if isinstance(lease[field],str):
                lease[field]=ast.literal_eval(lease[field])
            if not isinstance(lease[field],kind):
                raise ValueError(f'Invalid structured task field: {field}')
    return raw['leases']


def write(root, leases):
    path = lease_path(root)
    if path.exists() and json.loads(path.read_text()).get('version') == 1:
        backup = path.with_suffix('.v1-backup.json')
        if not backup.exists():
            atomic_json(backup, json.loads(path.read_text()))
    atomic_json(path, {'version': 2, 'leases': leases})


def current(root, leases=None, namespace=None):
    root = Path(root).resolve()
    leases = read(root,namespace) if leases is None else leases
    for slot, lease in leases.items():
        expected = lease.get('checkout') or str(common(root).parent / '.worktrees' / f'{int(slot):02d}')
        if Path(expected) == root:
            return slot, lease
    return None, None


def receipt(root, lease, outcome='delivered'):
    identity = lease.get('lease_id')
    if not isinstance(identity, str) or not identity.replace('-', '').isalnum():
        raise ValueError('A verified lease identity is required for a closeout receipt')
    path = common(root) / (prefix() + '-task-receipts') / (identity + '.json')
    atomic_json(path, {**lease, 'outcome': outcome, 'completed_at': datetime.now(UTC).isoformat()})
    return str(path)


def manager_command(root, *args):
    """The complete worktree-manager command for the selected target, for errors and reports to print."""
    import shlex
    harness = Path(__file__).resolve().parents[1]
    manager = ['python3', str(harness / '.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py')]
    workspace, member = os.environ.get('GEWUYOU_WORKSPACE'), os.environ.get('GEWUYOU_MEMBER')
    if os.environ.get('GEWUYOU_TARGET_KIND') == 'harness':
        command = [*manager, '--harness', '--repo-dir', str(root)]
    elif workspace and member:
        command = ['python3', str(harness / 'scripts/harness.py'), 'run', '--workspace', workspace,
                   '--member', member, '--', *manager]
    else:
        command = [*manager, '--repo-dir', str(root)]
    return shlex.join([*command, *map(str, args)])


def bind_pr(root, number, base, api=None):
    """Only bind a real, pushed, matching PR. No lease means an independent checkout."""
    from hosting import for_repository, Blocked
    if current(root)[1] is None:
        return {'status': 'not-pooled'}
    with locked(root):
        leases = read(root)
        slot, lease = current(root, leases)
        if lease is None:
            return {'status': 'not-pooled'}
        branch = git(root, 'branch', '--show-current')
        head = git(root, 'rev-parse', 'HEAD')
        api = api or for_repository(root)
        pr = api.get_pull(number)
        if (branch != lease['branch'] or pr['head']['ref'] != branch or pr['head']['sha'] != head
                or pr['head']['repo']['full_name'].casefold() != api.repository.casefold()
                or pr['base']['repo']['full_name'].casefold() != api.repository.casefold()
                or pr['base']['ref'] != base or pr.get('state') != 'open'):
            raise Blocked('Task PR binding does not match the pushed checkout')
        binding = {'number': number, 'repository': api.repository, 'branch': branch, 'base': base,
                   'head': head, 'url': pr['html_url'], 'hosting': api.identity()}
        if lease.get('pr', {}).get('hosting') not in (None, binding['hosting']):
            raise Blocked('Task PR belongs to another hosting server')
        if lease.get('pr', {}).get('url') not in (None, binding['url']):
            raise Blocked('Task PR URL changed; reconcile the server identity')
        if lease.get('pr') and any(lease['pr'].get(k) != binding[k] for k in ('number','repository','branch','base')):
            raise Blocked('Task already belongs to another PR; inspect before rebinding')
        lease.setdefault('goal',branch)
        lease.setdefault('limits',[])
        lease.setdefault('target_branch',base)
        lease.update(pr=binding, final_source=head,
                     next_action='merge deferred by task limit; continue CI without merging' if 'no-merge' in lease['limits'] else 'wait for required CI and reviews')
        write(root, leases)
        return {'status': 'bound', **binding}


def automatic_release(root, proof):
    """The merge succeeded even when cleanup fails. Keep the actual remaining phase."""
    if current(root)[1] is None:
        return {**proof, 'task_release': {'status': 'not-pooled'}}
    with locked(root):
        leases = read(root)
        slot, lease = current(root, leases)
        if not lease:
            return {**proof, 'task_release': {'status': 'not-pooled'}}
        lease['delivery_proof'] = proof
        lease['next_action'] = 'closeout and release merged task'
        write(root, leases)
    if lease.get('hold') or set(lease.get('limits', [])) & {'no-cleanup', 'read-only', 'implement-only', 'prepare-only', 'no-merge'}:
        return {**proof, 'task_release': {'status': 'held', 'next_action': lease.get('next_action')}}
    import sys
    manager = Path(__file__).resolve().parents[1] / '.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py'
    args = [sys.executable, '-B', str(manager), '--repo-dir', str(root)]
    if os.environ.get('GEWUYOU_TARGET_KIND') == 'harness':
        args.append('--harness')
    commands=[] if lease.get('release_phase') else [[*args,'closeout','--worktree',str(root)]]
    commands.append([*args,'release','--worktree',str(root),'--merged-pr',str(proof['number']),'--base',proof['base']])
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            return {**proof, 'task_release': {'status': 'pending', 'error': result.stderr[-1500:],
                                             'next_action': 'recover the recorded task lease'}}
    return {**proof, 'task_release': {'status': 'released'}}
