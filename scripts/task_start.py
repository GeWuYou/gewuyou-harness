"""Synchronize the canonical primary checkout before a new task is analyzed."""
from contextlib import ExitStack
from functools import partial
from pathlib import Path
import subprocess
import time

from platform_support import file_lock
from task_state import command_guard
from workspace import primary_checkout


class StartBlocked(ValueError):
    """A failed start carries the observed state for safe resumption."""

    def __init__(self, report, reason):
        super().__init__(reason)
        self.report = {**report, 'status': 'blocked', 'reason': reason}


def remaining_timeout(timeout, deadline=None):
    remaining = timeout if deadline is None else min(timeout, deadline - time.monotonic())
    if remaining <= 0:
        raise TimeoutError('Harness refresh deadline exceeded.')
    return remaining


def git(root, *args, timeout=60, deadline=None):
    result = subprocess.run(['git', '-C', str(root), *args], capture_output=True,
                            text=True, timeout=remaining_timeout(timeout, deadline))
    if result.returncode:
        raise ValueError(result.stderr.strip() or f'Git {args[0]} failed ({result.returncode})')
    return result.stdout.strip()


def state(root, timeout=60, deadline=None):
    return {'branch': git(root, 'branch', '--show-current', timeout=timeout, deadline=deadline),
            'head': git(root, 'rev-parse', 'HEAD', timeout=timeout, deadline=deadline),
            'dirty': bool(git(root, 'status', '--porcelain', '--untracked-files=all', timeout=timeout, deadline=deadline))}


def preflight(primary, current=None, timeout=60, deadline=None):
    current = current if current is not None else state(primary, timeout, deadline)
    if current['dirty']:
        raise ValueError('Primary checkout has staged, unstaged or untracked changes; resolve them before starting.')
    if not current['branch']:
        raise ValueError('Primary checkout has detached HEAD; preserve and select its branch before starting.')
    for operation in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge',
                      'rebase-apply', 'sequencer', 'BISECT_START'):
        path = Path(git(primary, 'rev-parse', '--path-format=absolute', '--git-path', operation,
                        timeout=timeout, deadline=deadline))
        if path.exists():
            raise ValueError(f'Primary checkout has an unfinished Git operation ({operation}).')
    return current


def default_branch(primary, timeout=60, deadline=None):
    output = git(primary, 'ls-remote', '--symref', 'origin', 'HEAD', timeout=timeout, deadline=deadline)
    references = [line.split()[1] for line in output.splitlines()
                  if line.startswith('ref: ') and line.endswith('	HEAD')]
    if len(references) != 1 or not references[0].startswith('refs/heads/'):
        raise ValueError('Origin does not advertise an unambiguous default branch.')
    return references[0].removeprefix('refs/heads/')


def synchronize(checkout, branch='main', namespace='workspace', *,
                allow_switch=True, network_timeout=60, command_timeout=60, deadline=None):
    """Fetch one origin branch and fast-forward its clean primary checkout.

    Branches and task worktrees are retained. Failures report actual state,
    including a branch switch completed before a later fast-forward failed.
    A None branch resolves origin's default under the same mutation lock.
    Session refresh sets allow_switch=False to preserve the primary branch.
    """
    report = {'schema': 1, 'selected_checkout': str(checkout)}
    if branch is not None:
        report.update(target_branch=branch, remote_ref=f'origin/{branch}')
    primary = None
    run_git = partial(git, timeout=command_timeout, deadline=deadline)
    try:
        primary = primary_checkout(checkout, timeout=command_timeout, deadline=deadline)
        report['primary_checkout'] = str(primary)
        common = Path(run_git(primary, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
        # The namespace-independent start lock also serializes alternate adapter bindings.
        with ExitStack() as stack:
            stack.enter_context(file_lock(common / 'harness-task-start.lock', blocking=False))
            stack.enter_context(command_guard(primary, exclusive=True, namespace=namespace, common_dir=common))
            before = state(primary, command_timeout, deadline)
            report['before'] = before
            preflight(primary, before, command_timeout, deadline)
            origin = run_git(primary, 'remote', 'get-url', 'origin')
            branch = branch if branch is not None else default_branch(primary, network_timeout, deadline)
            report.update(target_branch=branch, remote_ref=f'origin/{branch}')
            if run_git(primary, 'check-ref-format', '--branch', branch) != branch:
                raise ValueError('Startup branch must be a literal branch name.')
            if not allow_switch and before['branch'] != branch:
                raise ValueError('Primary checkout is not on the origin default branch; preserve its branch.')
            target_ref = f'refs/remotes/origin/{branch}'
            run_git(primary, 'fetch', '--no-tags', 'origin', f'refs/heads/{branch}:{target_ref}',
                timeout=network_timeout)
            remote_head = run_git(primary, 'rev-parse', '--verify', target_ref + '^{commit}')
            report['remote_head'] = remote_head
            if run_git(primary, 'remote', 'get-url', 'origin') != origin:
                raise ValueError('Origin identity changed during startup.')
            if preflight(primary, timeout=command_timeout, deadline=deadline) != before:
                raise ValueError('Primary checkout changed during startup; inspect it before retrying.')
            local = subprocess.run(['git', '-C', str(primary), 'show-ref', '--verify', '--quiet',
                                    f'refs/heads/{branch}'], capture_output=True, text=True,
                                   timeout=remaining_timeout(command_timeout, deadline))
            if local.returncode not in (0, 1):
                raise ValueError('Cannot inspect the local startup branch.')
            if local.returncode == 0:
                # NUL delimiters preserve paths without Git's C-style quoting.
                for record in run_git(primary, 'worktree', 'list', '--porcelain', '-z').split('\0\0'):
                    lines = record.split('\0')
                    if (f'branch refs/heads/{branch}' in lines
                            and Path(lines[0].removeprefix('worktree ')).resolve() != primary):
                        raise ValueError('Startup branch is checked out in another worktree.')
                ancestor = subprocess.run(['git', '-C', str(primary), 'merge-base', '--is-ancestor',
                                          f'refs/heads/{branch}', remote_head],
                                         capture_output=True, text=True,
                                         timeout=remaining_timeout(command_timeout, deadline))
                if ancestor.returncode:
                    raise ValueError('Local startup branch is ahead of or diverged from origin; preserve its commits before retrying.')
                if before['branch'] != branch:
                    # An ancestor-only branch update avoids checking out its stale intermediate tree.
                    # Git updates the branch only after the protected checkout can succeed.
                    run_git(primary, 'switch', '--no-guess', '--no-overwrite-ignore',
                            '--force-create', branch, remote_head)
                else:
                    run_git(primary, 'merge', '--ff-only', '--no-autostash',
                            '--no-overwrite-ignore', remote_head)
            else:
                run_git(primary, 'switch', '--no-guess', '--no-overwrite-ignore', '--create', branch,
                    '--track', target_ref)
            after = preflight(primary, timeout=command_timeout, deadline=deadline)
            if after['branch'] != branch or after['head'] != remote_head:
                raise ValueError('Primary checkout does not match the fetched remote branch.')
            return {**report, 'status': 'synchronized', 'after': after}
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        if primary is not None:
            try:
                report['after'] = state(primary, command_timeout, deadline)
            except (ValueError, OSError, subprocess.SubprocessError):
                report['after'] = {'status': 'unavailable'}
        raise StartBlocked(report, str(error)) from error
