#!/usr/bin/env python3
"""Fail-closed hosting merge and exact merged-source proof. No force or polling."""
import argparse
import fnmatch
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import quote

from publication import command, save
from hosting import Blocked, for_repository, add_arguments, configure_arguments
from workspace import resolve_project, configure_harness_environment


def source(root, api, number, expected_base, branch_override=None, head_override=None, merged=False, namespace=None):
    if command(['git', 'status', '--porcelain'], root):
        raise Blocked('Local changes remain; commit and validate the task scope first')
    branch = branch_override or command(['git', 'branch', '--show-current'], root)
    head = head_override or command(['git', 'rev-parse', branch if branch_override else 'HEAD'], root)
    pr = api.get_pull(number)
    from task_state import current
    _, lease = current(root, namespace=namespace)
    binding = (lease or {}).get('pr', {})
    if binding.get('hosting') not in (None, api.identity()):
        raise Blocked('Task PR hosting identity changed')
    if binding and any(binding.get(k) not in (None, v) for k, v in
                       [('number', number), ('repository', api.repository), ('branch', branch), ('base', expected_base)]):
        raise Blocked('Task is bound to another PR identity')
    if binding.get('url') and binding['url'] != pr.get('html_url'):
        raise Blocked('Task PR URL changed; reconcile the server identity')
    retained = (merged and pr.get('merged') is True and pr.get('state') == 'closed'
                and pr['head']['ref'] == f'refs/pull/{number}/head' and pr['head'].get('label') == branch)
    if (not branch or pr['head']['sha'] != head or (pr['head']['ref'] != branch and not retained)
            or pr['head']['repo']['full_name'].casefold() != api.repository.casefold()
            or pr['base']['repo']['full_name'].casefold() != api.repository.casefold()
            or pr['base']['ref'] != expected_base):
        raise Blocked('PR source/base identity does not match the selected local task')
    return pr


def contains(root, ancestor, descendant):
    """Whether descendant contains ancestor; exit 1 is a negative answer, anything else is a tooling failure."""
    try:
        result = subprocess.run(['git', 'merge-base', '--is-ancestor', ancestor, descendant],
                                cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        raise Blocked('git unavailable; inspect the selected repository tooling') from error
    if result.returncode not in (0, 1):
        raise Blocked(f'Cannot compare {ancestor[:12]} with {descendant[:12]} (git exit {result.returncode}); '
                      'fetch the base branch and the PR head, then retry')
    return result.returncode == 0


def merged_proof(root, api, number, base, branch_override=None, head_override=None, namespace=None):
    pr = source(root, api, number, base, branch_override, head_override, merged=True, namespace=namespace)
    if pr.get('merged') is not True or pr.get('state') != 'closed' or not pr.get('merge_commit_sha'):
        raise Blocked('PR is not confirmed merged')
    target = api.branch_head(base)
    # Fetch only the intended base, never switch the main checkout.
    command(['git', 'fetch', 'origin', 'refs/heads/' + base], root)
    fetched = command(['git', 'rev-parse', 'FETCH_HEAD'], root)
    if fetched != target:
        raise Blocked('Hosting API target differs from fetched origin; reconcile server mapping or branch movement')
    if not contains(root, pr['merge_commit_sha'], target):
        raise Blocked(f'Merge commit {pr["merge_commit_sha"][:12]} is not contained in fetched {base}')
    if api.config.get('merge_method') == 'merge' and not contains(root, pr['head']['sha'], target):
        raise Blocked(f'PR head {pr["head"]["sha"][:12]} is not contained in fetched {base}')
    return {'schema': 1, 'status': 'merged', 'repository': api.repository, 'hosting': api.identity(), 'number': number,
            'head': pr['head']['sha'], 'branch': branch_override or command(['git', 'branch', '--show-current'], root), 'base': base,
            'merge_commit': pr['merge_commit_sha'], 'target': target, 'url': pr['html_url']}


def readiness(root, api, number, base, expected_contexts=(), namespace=None):
    pr = source(root, api, number, base, merged=True, namespace=namespace)
    if pr.get('merged'):
        return merged_proof(root, api, number, base, namespace=namespace)
    if pr.get('state') != 'open' or pr.get('draft') or pr.get('mergeable') is not True:
        raise Blocked('PR is draft, closed, conflicting, or mergeability is unknown')
    repo = api.repository_info()
    base_sha = api.branch_head(base)
    if pr['base']['sha'] != base_sha:
        raise Blocked('PR base changed; refresh the PR and affected validation')
    if not contains(root, base_sha, pr['head']['sha']):
        raise Blocked(f"PR head {pr['head']['sha'][:12]} does not contain the current {base} head {base_sha[:12]}; "
                      f'merge {base} into the PR branch without force-pushing, push, and wait for CI on the new head')
    applicable = api.protections(base)
    contexts = set(expected_contexts)
    for protection in applicable:
        if protection.get('enable_status_check'):
            contexts.update(protection.get('status_check_contexts') or [])
    statuses = api.checks(pr['head']['sha'])
    latest = {(s['context'], s.get('kind'), s.get('app_id')): s for s in statuses}
    if not contexts:
        raise Blocked('Declare repository-required CI contexts; an empty inventory is not acceptance')
    missing = [pattern for pattern in contexts if not any(fnmatch.fnmatchcase(s['context'], pattern) for s in statuses)]
    for protection in applicable:
        missing += [name for name, app in protection.get('required_checks', []) if not any(
            s['context'] == name and (app is None or app == -1 or s.get('app_id') == app)
            and s.get('status') == 'success' for s in statuses)]
    bad = [s['context'] for s in latest.values() if s.get('status') != 'success']
    if missing or bad:
        raise Blocked(f'CI incomplete: missing={missing}; non-success={bad}')
    if hasattr(api, 'readiness_evidence'):
        api.readiness_evidence(number, pr['head']['sha'])
    reviews = api.reviews(number)
    relevant = [r for r in reviews if not r.get('dismissed')]
    if any(r.get('state') in ('REQUEST_CHANGES', 'REQUEST_REVIEW', 'PENDING') for r in relevant):
        raise Blocked('Review changes or requests remain outstanding')
    if pr.get('requested_reviewers') or pr.get('requested_reviewers_teams'):
        raise Blocked('Requested review is outstanding')
    required = max([p.get('required_approvals', 0) for p in applicable] or [0])
    approvals = {r['user']['id'] for r in relevant if r.get('state') == 'APPROVED'
                 and r.get('official') and not r.get('stale') and r.get('commit_id') == pr['head']['sha']
                 and r['user']['id'] != pr['user']['id']}
    if not hasattr(api, 'readiness_evidence') and len(approvals) < required:
        raise Blocked('Required current official approvals are missing')
    method = api.merge_method(repo)
    return {'schema': 1, 'status': 'ready', 'number': number, 'head': pr['head']['sha'],
            'base': base, 'base_sha': base_sha, 'method': method, 'url': pr['html_url'],
            'contexts': sorted(contexts)}


def merge(root, api, number, base, contexts, execute=False, *, bypass_merge_queue=False):
    if execute:
        from task_state import current, read
        _, lease = current(root)
        if lease and (lease.get('hold') or set(lease.get('limits', [])) & {'read-only', 'implement-only', 'prepare-only', 'no-merge'}):
            raise Blocked('Task limits or a human handoff prevent automatic merge')
        if lease and lease.get('release_phase') and lease.get('delivery_proof',{}).get('status') == 'merged':
            if lease['delivery_proof']['number'] != number or lease['delivery_proof']['base'] != base:
                raise Blocked('Recorded delivery belongs to another PR')
            proof=merged_proof(root,api,number,base,lease['branch'],lease['closeout_commit'])
            from task_state import automatic_release
            return automatic_release(root,proof)
    report = readiness(root, api, number, base, contexts)
    if not execute:
        return report
    if report['status'] == 'merged':
        from task_state import automatic_release
        return automatic_release(root, report)
    if api.config.get('merge_queue') and not bypass_merge_queue:
        raise Blocked('Repository is managed by a merge queue; let the merge queue merge this PR or pass --bypass-merge-queue for an explicit emergency override')
    again = readiness(root, api, number, base, contexts)
    if report != again:
        raise Blocked('Merge inputs changed during preflight; retry after revalidation')
    delete_branch = bool(api.repository_info().get('default_delete_branch_after_merge', False))
    try:
        api.merge_pull(number, report['head'], report['method'], delete_branch=delete_branch)
    except Blocked:
        # An uncertain write must be reconciled, never blindly retried.
        proof = merged_proof(root, api, number, base)
    else:
        proof = merged_proof(root, api, number, base)
    from task_state import automatic_release
    return automatic_release(root, proof)


def watch_probe(api, number, base, failure_labels=()):
    """Read-only task_watch probe for a PR that a merge queue or auto-merge delivers.

    The target is the PR identity, not its head: a merge queue may update the branch.
    `merged` completes; closed without merge cancels; a retarget supersedes; a failure
    label (for example a queue's ejection label) or a merge conflict fails; otherwise
    pending. The owner reads authoritative evidence and runs `--merged-proof` on wake-up.
    """
    pr = api.get_pull(number)
    target = {'repository': api.repository, 'number': number, 'base': base}
    labels = sorted({label.get('name') for label in pr.get('labels') or []} & set(failure_labels))
    if pr.get('merged'):
        status, reason = 'completed', 'merged'
    elif pr.get('state') != 'open':
        status, reason = 'cancelled', 'closed_without_merge'
    elif (pr.get('base') or {}).get('ref') != base:
        status, reason = 'superseded', 'base_changed'
    elif labels:
        status, reason = 'failed', 'label:' + ','.join(labels)
    elif pr.get('mergeable') is False:
        status, reason = 'failed', 'conflict'
    else:
        status, reason = 'pending', 'open'
    return {'target': target, 'status': status, 'reason': reason,
            'head': (pr.get('head') or {}).get('sha'), 'url': pr.get('html_url')}


def _parse_json_output(raw):
    text = (raw or '').strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def wait_merge_queue(api, number, base, timeout_sec=900, cli='mergerail'):
    """Wait for a merge-queue PR via zero-polling SSE CLI, returning structured status.

    Requires `hosting.merge_queue: true`. Maps CLI terminal exit codes cleanly:
    - 0: completed (merged)
    - 2: failed (ejected/removed, preserving queue diagnostics/failed_jobs)
    - 124 / TimeoutExpired: timeout
    - missing CLI or transport/auth error: fallback hint for `--watch-probe`
    """
    if not api.config.get('merge_queue'):
        raise Blocked('Repository is not configured with hosting.merge_queue: true')
    if timeout_sec <= 0:
        raise Blocked('Timeout must be a positive number of seconds')
    target = {'repository': api.repository, 'number': number, 'base': base}
    binary = shutil.which(cli)
    if not binary:
        return {
            'target': target, 'status': 'fallback', 'reason': 'cli_unavailable',
            'fallback': 'watch-probe',
            'error': f'{cli} CLI not found in PATH; fall back to --watch-probe',
        }
    argv = [binary, 'queues', 'wait', api.repository, str(number),
            '--timeout', f'{int(timeout_sec)}s', '--json']
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                timeout=max(int(timeout_sec) + 30, 60))
    except subprocess.TimeoutExpired as error:
        payload = _parse_json_output(error.stdout if isinstance(error.stdout, str) else '')
        return {'target': target, 'status': 'timeout', 'reason': 'timeout',
                'timeout_sec': int(timeout_sec), 'queue_event': payload}
    except OSError as error:
        return {'target': target, 'status': 'fallback', 'reason': 'cli_exec_error',
                'fallback': 'watch-probe', 'error': str(error)}
    payload = _parse_json_output(result.stdout)
    if result.returncode == 0:
        return {'target': target, 'status': 'completed', 'reason': 'merged',
                'queue_event': payload}
    if result.returncode == 2:
        state = (payload or {}).get('state') or (payload or {}).get('status')
        reason = (payload or {}).get('failure_reason') or (payload or {}).get('reason') or (
            str(state).lower() if state else 'ejected')
        report = {'target': target, 'status': 'failed', 'reason': reason,
                  'queue_event': payload}
        for key in ('diagnostics', 'failed_jobs'):
            if payload and key in payload:
                report[key] = payload[key]
        return report
    if result.returncode == 124:
        return {'target': target, 'status': 'timeout', 'reason': 'timeout',
                'timeout_sec': int(timeout_sec), 'queue_event': payload}
    detail = (result.stderr or result.stdout or '').strip()
    return {'target': target, 'status': 'fallback', 'reason': f'cli_error_{result.returncode}',
            'fallback': 'watch-probe', 'error': detail[:500], 'queue_event': payload}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('number', type=int)
    parser.add_argument('--repo-dir', type=Path, default=Path.cwd())
    parser.add_argument('--base')
    parser.add_argument('--required-context', action='append', default=[])
    parser.add_argument('--harness', action='store_true', help='Explicit harness self-maintenance target')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--bypass-merge-queue', action='store_true', help='Explicitly override merge-queue direct-merge protection')
    parser.add_argument('--merged-proof', action='store_true')
    parser.add_argument('--watch-probe', action='store_true',
                        help='Read-only task_watch probe: merged, closed, retargeted, failure-labelled or conflicting')
    parser.add_argument('--wait-merge-queue', action='store_true',
                        help='Stream merge-queue terminal state via zero-polling SSE CLI (falls back cleanly to --watch-probe hint)')
    parser.add_argument('--timeout', type=int, default=900,
                        help='Timeout in seconds for --wait-merge-queue (default: 900)')
    parser.add_argument('--queue-cli', default='mergerail',
                        help='Merge-queue CLI executable for --wait-merge-queue (default: mergerail)')
    parser.add_argument('--failure-label', action='append', default=[],
                        help='PR label that marks failure for --watch-probe (repeatable)')
    parser.add_argument('--json-output', type=Path)
    add_arguments(parser)
    args = parser.parse_args()
    try:
        root = (configure_harness_environment if args.harness else resolve_project)(args.repo_dir)
        args.base = args.base or os.environ.get('GEWUYOU_DEFAULT_BASE_BRANCH')
        if not args.base or args.number <= 0:
            raise Blocked('Explicit target branch and positive PR number are required')
        configure_arguments(args)
        api = for_repository(root)
        if args.watch_probe:
            print(json.dumps(watch_probe(api, args.number, args.base, args.failure_label)))
            return 0
        if args.wait_merge_queue:
            report = wait_merge_queue(api, args.number, args.base, timeout_sec=args.timeout, cli=args.queue_cli)
            if args.json_output:
                save(args.json_output, report)
            print(json.dumps(report, indent=2))
            return {'completed': 0, 'failed': 2, 'timeout': 124}.get(report['status'], 1)
        report = (merged_proof(root, api, args.number, args.base) if args.merged_proof else
                  merge(root, api, args.number, args.base, args.required_context, args.execute,
                        bypass_merge_queue=args.bypass_merge_queue))
        if args.merged_proof:
            from task_state import current, manager_command
            slot, _ = current(root)
            if slot:
                report['next_command'] = manager_command(root, 'recover', slot, '--execute')
        if args.json_output:
            save(args.json_output, report)
        print(json.dumps(report, indent=2))
        return 0
    except (Blocked, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'blocked', 'error': str(error)}))
        return 1


if __name__ == '__main__':
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
