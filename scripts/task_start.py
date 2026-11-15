"""Synchronize the canonical primary checkout before a new task is analyzed."""
from contextlib import ExitStack
from pathlib import Path
import subprocess

from platform_support import file_lock
from task_state import command_guard
from workspace import primary_checkout


class StartBlocked(ValueError):
    """A failed start carries the observed state for safe resumption."""

    def __init__(self, report, reason):
        super().__init__(reason)
        self.report = {**report, 'status': 'blocked', 'reason': reason}


def git(root, *args):
    result = subprocess.run(['git', '-C', str(root), *args], capture_output=True,
                            text=True, timeout=60)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f'Git {args[0]} failed ({result.returncode})')
    return result.stdout.strip()


def state(root):
    return {'branch': git(root, 'branch', '--show-current'),
            'head': git(root, 'rev-parse', 'HEAD'),
            'dirty': bool(git(root, 'status', '--porcelain', '--untracked-files=all'))}


def preflight(primary, current=None):
    current = current if current is not None else state(primary)
    if current['dirty']:
        raise ValueError('Primary checkout has staged, unstaged or untracked changes; resolve them before starting.')
    if not current['branch']:
        raise ValueError('Primary checkout has detached HEAD; preserve and select its branch before starting.')
    for operation in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge',
                      'rebase-apply', 'sequencer', 'BISECT_START'):
        path = Path(git(primary, 'rev-parse', '--path-format=absolute', '--git-path', operation))
        if path.exists():
            raise ValueError(f'Primary checkout has an unfinished Git operation ({operation}).')
    return current


def synchronize(checkout, branch='main', namespace='workspace'):
    """Fetch one origin branch and fast-forward its clean primary checkout.

    Branches and task worktrees are retained. Failures report actual state,
    including a branch switch completed before a later fast-forward failed.
    """
    report = {'schema': 1, 'selected_checkout': str(checkout), 'target_branch': branch,
              'remote_ref': f'origin/{branch}'}
    primary = None
    try:
        primary = primary_checkout(checkout)
        report['primary_checkout'] = str(primary)
        common = Path(git(primary, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
        # The namespace-independent start lock also serializes alternate adapter bindings.
        with ExitStack() as stack:
            stack.enter_context(file_lock(common / 'harness-task-start.lock', blocking=False))
            stack.enter_context(command_guard(primary, exclusive=True, namespace=namespace))
            if git(primary, 'check-ref-format', '--branch', branch) != branch:
                raise ValueError('Startup branch must be a literal branch name.')
            before = state(primary)
            report['before'] = before
            preflight(primary, before)
            origin = git(primary, 'remote', 'get-url', 'origin')
            target_ref = f'refs/remotes/origin/{branch}'
            git(primary, 'fetch', '--no-tags', 'origin', f'refs/heads/{branch}:{target_ref}')
            remote_head = git(primary, 'rev-parse', '--verify', target_ref + '^{commit}')
            report['remote_head'] = remote_head
            if git(primary, 'remote', 'get-url', 'origin') != origin:
                raise ValueError('Origin identity changed during startup.')
            if preflight(primary) != before:
                raise ValueError('Primary checkout changed during startup; inspect it before retrying.')
            local = subprocess.run(['git', '-C', str(primary), 'show-ref', '--verify', '--quiet',
                                    f'refs/heads/{branch}'], capture_output=True, text=True, timeout=60)
            if local.returncode not in (0, 1):
                raise ValueError('Cannot inspect the local startup branch.')
            if local.returncode == 0:
                for record in git(primary, 'worktree', 'list', '--porcelain').split('\n\n'):
                    lines = record.splitlines()
                    if (f'branch refs/heads/{branch}' in lines
                            and f'worktree {primary}' not in lines):
                        raise ValueError('Startup branch is checked out in another worktree.')
                ancestor = subprocess.run(['git', '-C', str(primary), 'merge-base', '--is-ancestor',
                                          f'refs/heads/{branch}', remote_head],
                                         capture_output=True, text=True, timeout=60)
                if ancestor.returncode:
                    raise ValueError('Local startup branch is ahead of or diverged from origin; preserve its commits before retrying.')
                if before['branch'] != branch:
                    # An ancestor-only branch update avoids checking out its stale intermediate tree.
                    # Git updates the branch only after the protected checkout can succeed.
                    git(primary, 'switch', '--no-guess', '--no-overwrite-ignore',
                        '--force-create', branch, remote_head)
                else:
                    git(primary, 'merge', '--ff-only', '--no-autostash', '--no-overwrite-ignore', remote_head)
            else:
                git(primary, 'switch', '--no-guess', '--no-overwrite-ignore', '--create', branch,
                    '--track', target_ref)
            after = preflight(primary)
            if after['branch'] != branch or after['head'] != remote_head:
                raise ValueError('Primary checkout does not match the fetched remote branch.')
            return {**report, 'status': 'synchronized', 'after': after}
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        if primary is not None:
            try:
                report['after'] = state(primary)
            except (ValueError, OSError, subprocess.SubprocessError):
                report['after'] = {'status': 'unavailable'}
        raise StartBlocked(report, str(error)) from error
