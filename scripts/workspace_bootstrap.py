#!/usr/bin/env python3
"""Private adapter collection health check (`adapter status`) and new-machine restore (`workspace bootstrap`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib
from typing import Callable

import agent_adapters
import diagnostics
from platform_support import file_lock, python3_usable
from targets_toml import (
    set_default_workspace_in_toml,
    targets_lock_path,
    upsert_workspace_in_toml,
    write_text_atomic,
)
import workspace as ws_mod
from workspace_onboarding import (
    _format_adapter_target_path,
    _harness_primary,
    _repo_slug_name,
    _resolve_targets_path,
    is_remote_url,
)

ROOT = Path(__file__).resolve().parents[1]


class BootstrapError(ValueError):
    pass


def _git(path: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(path), *args], capture_output=True, text=True, timeout=timeout)


def _git_repo_status(path: Path) -> dict:
    """Read-only offline Git health snapshot for an adapter repository."""
    branch_res = _git(path, 'branch', '--show-current')
    branch = (branch_res.stdout.strip() or '(detached)') if branch_res.returncode == 0 else None
    head = ws_mod.head(path)
    origin_res = _git(path, 'config', '--get', 'remote.origin.url')
    origin = origin_res.stdout.strip() if origin_res.returncode == 0 and origin_res.stdout.strip() else None

    status_res = _git(path, 'status', '--porcelain=v1', '--untracked-files=all')
    staged, unstaged, untracked = [], [], []
    if status_res.returncode == 0:
        for line in status_res.stdout.splitlines():
            if len(line) < 4:
                continue
            x, y, rel = line[0], line[1], line[3:]
            if x == '?' and y == '?':
                untracked.append(rel)
            else:
                if x != ' ':
                    staged.append(rel)
                if y != ' ':
                    unstaged.append(rel)

    upstream = None
    ahead = 0
    behind = 0
    up_res = _git(path, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')
    if up_res.returncode == 0 and up_res.stdout.strip():
        upstream = up_res.stdout.strip()
        counts = _git(path, 'rev-list', '--left-right', '--count', f'{upstream}...HEAD')
        if counts.returncode == 0:
            parts = counts.stdout.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                behind, ahead = int(parts[0]), int(parts[1])

    return {
        'path': str(path),
        'branch': branch,
        'head': head,
        'origin': origin,
        'has_remote': origin is not None,
        'dirty': bool(staged or unstaged or untracked),
        'staged_count': len(staged),
        'unstaged_count': len(unstaged),
        'untracked_count': len(untracked),
        'staged': staged,
        'unstaged': unstaged,
        'untracked': untracked,
        'upstream': upstream,
        'ahead': ahead,
        'behind': behind,
    }


def _resolve_raw_path(config_path: Path, value: str | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = Path(value).expanduser()
    combined = raw if raw.is_absolute() else config_path.parent / raw
    return combined.resolve(strict=False)


# --- `adapter status` -----------------------------------------------------------------

def adapter_status(harness_root: Path | None = None, config_path: Path | None = None) -> dict:
    """Pure read-only, offline inspection of `.harness-adapter/` and bound external adapters."""
    harness_primary = _harness_primary(harness_root)
    collection_root = (harness_primary / '.harness-adapter').resolve(strict=False)
    cfg_path = _resolve_targets_path(config_path, harness_primary)

    bound_map: dict[str, Path | None] = {}
    if cfg_path.is_file():
        try:
            raw_targets = tomllib.loads(cfg_path.read_text(encoding='utf-8'))
            for ws_name, spec in (raw_targets.get('workspaces') or {}).items():
                if isinstance(spec, dict):
                    bound_map[ws_name] = _resolve_raw_path(cfg_path, spec.get('adapter'))
        except (OSError, tomllib.TOMLDecodeError):
            pass

    collection_exists = collection_root.is_dir()
    collection_git = None
    adapters: list[dict] = []
    unregistered: list[str] = []
    broken: list[dict] = []

    if collection_exists:
        if (collection_root / '.git').exists():
            collection_git = _git_repo_status(collection_root)
        subdirs = sorted(
            p for p in collection_root.iterdir()
            if p.is_dir() and not p.name.startswith('.')
        )
        independent_count = 0
        for subdir in subdirs:
            has_git = (subdir / '.git').exists()
            if has_git:
                independent_count += 1
            entry: dict = {
                'name': subdir.name,
                'path': str(subdir),
                'storage_mode': 'independent-git' if has_git else ('collection-git' if collection_git else 'local'),
                'readme_exists': (subdir / 'README.md').is_file(),
            }
            if has_git:
                entry['git'] = _git_repo_status(subdir)
            try:
                manifest = ws_mod.validate_manifest(subdir)
            except (ValueError, OSError) as error:
                entry.update(valid=False, workspace_id=None, members=[], bound=False, error=str(error))
                broken.append({'name': subdir.name, 'path': str(subdir), 'error': str(error)})
            else:
                ws_id = manifest['workspace']['id']
                bound_path = bound_map.get(ws_id)
                bound = ws_id in bound_map
                bound_matches = bound and bound_path is not None and bound_path == subdir.resolve(strict=False)
                entry.update(
                    valid=True,
                    workspace_id=ws_id,
                    bound=bound,
                    bound_path_matches=bound_matches,
                    members=[
                        {
                            'name': m_name,
                            'role': m_spec.get('role'),
                            'repository': m_spec.get('repository'),
                            'hosting_provider': (m_spec.get('hosting') or {}).get('provider'),
                        }
                        for m_name, m_spec in manifest['members'].items()
                    ],
                )
                if not bound:
                    unregistered.append(ws_id)
            adapters.append(entry)

        if collection_git:
            mode = 'collection-git'
        elif not subdirs:
            mode = 'local'
        elif independent_count == len(subdirs):
            mode = 'independent-git'
        elif independent_count == 0:
            mode = 'local'
        else:
            mode = 'mixed'
    else:
        mode = 'absent'

    # Inspect bound external adapters outside `.harness-adapter/`.
    external_adapters: list[dict] = []
    for ws_id, apath in sorted(bound_map.items()):
        if apath is None:
            continue
        if collection_exists and (apath == collection_root or collection_root in apath.parents):
            continue
        ext: dict = {'workspace_id': ws_id, 'path': str(apath), 'exists': apath.is_dir()}
        if apath.is_dir():
            try:
                ws_mod.validate_manifest(apath)
                ext['valid'] = True
            except (ValueError, OSError) as error:
                ext['valid'] = False
                ext['error'] = str(error)
                broken.append({'name': ws_id, 'path': str(apath), 'error': str(error)})
            if (apath / '.git').exists():
                ext['git'] = _git_repo_status(apath)
        else:
            ext['valid'] = False
            ext['error'] = 'adapter directory is missing'
        external_adapters.append(ext)

    any_dirty = bool(
        (collection_git and collection_git['dirty'])
        or any((a.get('git') or {}).get('dirty') for a in adapters)
        or any((e.get('git') or {}).get('dirty') for e in external_adapters)
    )

    return {
        'schema': 1,
        'status': 'invalid' if broken else 'ok',
        'collection_root': str(collection_root),
        'mode': mode,
        'git': collection_git,
        'dirty': any_dirty,
        'adapters': adapters,
        'unregistered_adapters': unregistered,
        'broken_adapters': broken,
        'external_adapters': external_adapters,
    }


def render_adapter_status(report: dict) -> str:
    lines = [f"Adapters ({report['mode']}): {report['collection_root']}"]
    git_info = report.get('git')
    if git_info:
        sync_bits = [f"branch={git_info['branch']}", f"head={git_info['head']}"]
        if git_info['dirty']:
            sync_bits.append(
                f"dirty (+{git_info['staged_count']} staged, ~{git_info['unstaged_count']} unstaged, ?{git_info['untracked_count']} untracked)"
            )
        else:
            sync_bits.append('clean')
        if git_info.get('upstream'):
            sync_bits.append(f"ahead {git_info['ahead']} / behind {git_info['behind']} vs {git_info['upstream']}")
        elif not git_info['has_remote']:
            sync_bits.append('no remote')
        lines.append('  git: ' + ' · '.join(sync_bits))

    if not report['adapters']:
        lines.append('  (no adapter directories found in .harness-adapter/)')
    for item in report['adapters']:
        if item['valid']:
            tag = 'bound' if item['bound'] else 'unbound'
            members = ', '.join(m['name'] for m in item['members'])
            extra = ''
            if item.get('git'):
                g = item['git']
                extra = f" · git:{g['branch']}({'dirty' if g['dirty'] else 'clean'})"
            lines.append(f"  [OK] {item['workspace_id']} ({tag}) · members: {members}{extra}")
        else:
            lines.append(f"  [INVALID] {item['name']}: {item['error']}")

    for ext in report.get('external_adapters', []):
        badge = 'OK' if ext.get('valid') else 'INVALID'
        lines.append(f"  [{badge}] {ext['workspace_id']} (external): {ext['path']}")

    if report.get('unregistered_adapters'):
        lines.append(
            'Unbound adapters: ' + ', '.join(report['unregistered_adapters'])
            + ' (run `python3 scripts/harness.py workspace bootstrap` to preview binding)'
        )
    if git_info and git_info['dirty']:
        lines.append('Hint: inspect private adapter changes with `git -C .harness-adapter status`.')
    return '\n'.join(lines)


# --- `workspace bootstrap` ------------------------------------------------------------

def _cloneable_url(repository: str | None) -> str | None:
    if not isinstance(repository, str) or not repository.strip():
        return None
    repo = repository.strip()
    if is_remote_url(repo):
        return repo
    if '/' in repo and '.' in repo.split('/', 1)[0]:
        return f'https://{repo.removesuffix(".git")}.git'
    return None


def _matches_repo(candidate: Path, expected_repository: str | None) -> bool:
    if not candidate.is_dir():
        return False
    top = _git(candidate, 'rev-parse', '--show-toplevel')
    if top.returncode != 0 or Path(top.stdout.strip()).resolve(strict=False) != candidate.resolve(strict=False):
        return False
    if not expected_repository:
        return True
    remote = _git(candidate, 'remote', 'get-url', 'origin')
    if remote.returncode != 0 or not remote.stdout.strip():
        return False
    return ws_mod.repo_identity(remote.stdout.strip()) == ws_mod.repo_identity(expected_repository)


def _find_existing_checkout(
    projects_dir: Path,
    workspace_id: str,
    member_name: str,
    expected_repository: str | None,
    single_member: bool,
) -> Path | None:
    candidates: list[Path] = []
    if expected_repository:
        candidates.append(projects_dir / _repo_slug_name(expected_repository))
    candidates.append(projects_dir / f'{workspace_id}-{member_name}')
    if single_member:
        candidates.append(projects_dir / workspace_id)
    candidates.append(projects_dir / member_name)

    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        if _matches_repo(resolved, expected_repository):
            return resolved
    return None


def bootstrap_workspaces(
    *,
    projects_dir: Path | None = None,
    workspaces_filter: list[str] | None = None,
    default_workspace: str | None = None,
    no_clone: bool = False,
    client_setup: bool = True,
    interactive: bool = False,
    apply: bool = False,
    config_path: Path | None = None,
    harness_root: Path | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> dict:
    """Restore `.local/targets.toml`, missing member clones, and client setup from `.harness-adapter/`."""
    harness_primary = _harness_primary(harness_root)
    cfg_path = _resolve_targets_path(config_path, harness_primary)
    projects_root = (
        Path(projects_dir).expanduser().resolve(strict=False)
        if projects_dir is not None
        else harness_primary.parent.resolve(strict=False)
    )

    if default_workspace is not None:
        ws_mod.identifier(default_workspace)

    status = adapter_status(harness_primary, cfg_path)
    existing_text = cfg_path.read_text(encoding='utf-8') if cfg_path.is_file() else ''
    existing_data = tomllib.loads(existing_text) if existing_text.strip() else {}
    existing_ws = existing_data.get('workspaces') if isinstance(existing_data.get('workspaces'), dict) else {}

    filter_set = set(workspaces_filter or [])
    discovered = {item['workspace_id']: item for item in status['adapters'] if item.get('valid')}
    if filter_set:
        unknown = sorted(filter_set - set(discovered))
        if unknown:
            raise BootstrapError(f'unknown adapter workspace(s) in .harness-adapter/: {", ".join(unknown)}')

    warnings: list[str] = [
        f"skipping invalid adapter {b['name']}: {b['error']}" for b in status.get('broken_adapters', [])
    ]
    blockers: list[dict] = []
    workspace_plans: list[dict] = []

    for ws_id in sorted(discovered):
        if filter_set and ws_id not in filter_set:
            continue
        adapter_entry = discovered[ws_id]
        adapter_path = Path(adapter_entry['path'])
        manifest = ws_mod.validate_manifest(adapter_path)
        members_manifest = manifest['members']
        single_member = len(members_manifest) == 1

        if interactive:
            answer = input_fn(f"Include workspace `{ws_id}` ({len(members_manifest)} member(s))? [Y/n]: ").strip().lower()
            if answer in {'n', 'no'}:
                continue

        existing_mapping = existing_ws.get(ws_id) if isinstance(existing_ws.get(ws_id), dict) else {}
        existing_members = existing_mapping.get('members') if isinstance(existing_mapping.get('members'), dict) else {}

        member_plans: list[dict] = []
        ws_ready = True
        for m_name, m_spec in members_manifest.items():
            expected_repo = m_spec.get('repository')
            clone_url = _cloneable_url(expected_repo)

            # 1. Check existing valid targets.toml binding.
            bound_raw = (existing_members.get(m_name) or {}).get('path') if isinstance(existing_members.get(m_name), dict) else None
            bound_path = _resolve_raw_path(cfg_path, bound_raw) if bound_raw else None
            if bound_path is not None and _matches_repo(bound_path, expected_repo):
                member_plans.append({
                    'member': m_name, 'action': 'keep', 'path': str(bound_path), 'repository': expected_repo,
                })
                continue

            # 2. Search projects_dir for existing matching checkout.
            found = _find_existing_checkout(projects_root, ws_id, m_name, expected_repo, single_member)
            if found is not None:
                member_plans.append({
                    'member': m_name, 'action': 'bind_existing', 'path': str(found), 'repository': expected_repo,
                })
                continue

            # 3. Interactive path/clone choice if requested.
            default_dest = (projects_root / (_repo_slug_name(clone_url) if clone_url else (ws_id if single_member else f'{ws_id}-{m_name}'))).resolve(strict=False)
            if interactive:
                prompt = f"  {ws_id}.{m_name} missing. Local path, 'skip', or Enter to clone into {default_dest}: "
                reply = input_fn(prompt).strip()
                if reply.lower() == 'skip':
                    member_plans.append({'member': m_name, 'action': 'skip_missing', 'path': None, 'repository': expected_repo})
                    ws_ready = False
                    continue
                if reply:
                    chosen = Path(reply).expanduser().resolve(strict=False)
                    if _matches_repo(chosen, expected_repo):
                        member_plans.append({'member': m_name, 'action': 'bind_existing', 'path': str(chosen), 'repository': expected_repo})
                        continue
                    default_dest = chosen

            # 4. Plan clone if URL available and cloning allowed.
            if clone_url and not no_clone:
                if default_dest.exists():
                    blockers.append({
                        'code': 'TARGET_EXISTS_CONFLICT',
                        'subject': f'{ws_id}.{m_name}',
                        'path': str(default_dest),
                        'message': f'destination {default_dest} already exists and does not match {expected_repo}',
                    })
                    member_plans.append({
                        'member': m_name, 'action': 'conflict', 'path': str(default_dest), 'repository': clone_url,
                    })
                    ws_ready = False
                else:
                    member_plans.append({
                        'member': m_name, 'action': 'clone', 'path': str(default_dest), 'repository': clone_url,
                    })
            else:
                reason = '--no-clone specified' if no_clone else 'no cloneable repository URL declared in manifest'
                member_plans.append({
                    'member': m_name, 'action': 'skip_missing', 'path': None, 'repository': expected_repo, 'reason': reason,
                })
                ws_ready = False

        workspace_plans.append({
            'workspace': ws_id,
            'adapter': str(adapter_path),
            'default_member': manifest['workspace'].get('default_member') or next(iter(members_manifest)),
            'ready_to_bind': ws_ready and all(m['action'] in {'keep', 'bind_existing', 'clone'} for m in member_plans),
            'members': member_plans,
        })

    selected_default = default_workspace
    if interactive and selected_default is None and not existing_data.get('default_workspace'):
        bindable = [p['workspace'] for p in workspace_plans if p['ready_to_bind']]
        if bindable:
            reply = input_fn(f"Select default_workspace ({'/'.join(bindable)}, or Enter for none): ").strip()
            if reply:
                if reply not in bindable:
                    raise BootstrapError(f'selected default_workspace {reply!r} is not among ready workspaces')
                selected_default = reply

    if selected_default is not None:
        all_target_ws = set(existing_ws) | {p['workspace'] for p in workspace_plans if p['ready_to_bind']}
        if selected_default not in all_target_ws:
            raise BootstrapError(f'--default-workspace {selected_default!r} is not configured or ready to bind')

    if not apply:
        return {
            'schema': 1,
            'status': 'blocked' if blockers else 'planned',
            'projects_dir': str(projects_root),
            'targets_toml': str(cfg_path),
            'default_workspace': selected_default or existing_data.get('default_workspace'),
            'workspaces': workspace_plans,
            'blockers': blockers,
            'warnings': warnings,
            'client_setup': {'planned': client_setup, 'codex_ready': (harness_primary / 'AGENTS.md').is_file(), 'python3_usable': python3_usable()},
        }

    if blockers:
        return {
            'schema': 1,
            'status': 'blocked',
            'projects_dir': str(projects_root),
            'targets_toml': str(cfg_path),
            'default_workspace': selected_default or existing_data.get('default_workspace'),
            'workspaces': workspace_plans,
            'blockers': blockers,
            'warnings': warnings,
        }

    # Execute clones first; only write targets.toml for workspaces whose members all succeeded.
    clone_failures: list[dict] = []
    bound_workspaces: list[str] = []
    for plan in workspace_plans:
        if not plan['ready_to_bind']:
            continue
        failed = False
        for member in plan['members']:
            if member['action'] == 'clone':
                dest = Path(member['path'])
                dest.parent.mkdir(parents=True, exist_ok=True)
                proc = subprocess.run(
                    ['git', 'clone', member['repository'], str(dest)],
                    capture_output=True, text=True, timeout=300,
                )
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout).strip()[-400:]
                    clone_failures.append({
                        'workspace': plan['workspace'],
                        'member': member['member'],
                        'remote': member['repository'],
                        'path': str(dest),
                        'error': detail,
                    })
                    member['clone_status'] = 'failed'
                    failed = True
                else:
                    member['clone_status'] = 'cloned'
        if failed:
            plan['bound'] = False
            continue

        target_spec = {
            'adapter': _format_adapter_target_path(Path(plan['adapter']), cfg_path, harness_primary),
            'default_member': plan['default_member'],
            'members': {
                m['member']: {'path': Path(m['path']).resolve(strict=False).as_posix()}
                for m in plan['members']
            },
        }
        with file_lock(targets_lock_path(cfg_path)):
            current_text = cfg_path.read_text(encoding='utf-8') if cfg_path.is_file() else ''
            updated = upsert_workspace_in_toml(current_text, plan['workspace'], target_spec, replace=True)
            write_text_atomic(cfg_path, updated)
        plan['bound'] = True
        bound_workspaces.append(plan['workspace'])

    if selected_default is not None and cfg_path.is_file():
        with file_lock(targets_lock_path(cfg_path)):
            current_text = cfg_path.read_text(encoding='utf-8')
            parsed_now = tomllib.loads(current_text) if current_text.strip() else {}
            if selected_default in (parsed_now.get('workspaces') or {}):
                write_text_atomic(cfg_path, set_default_workspace_in_toml(current_text, selected_default))

    client_report: dict = {
        'codex_ready': (harness_primary / 'AGENTS.md').is_file() and (harness_primary / '.agents/skills').is_dir(),
        'python3_usable': python3_usable(),
        'claude': {'status': 'skipped'},
    }
    if client_setup:
        old_env = os.environ.get('GEWUYOU_TARGETS_FILE')
        os.environ['GEWUYOU_TARGETS_FILE'] = str(cfg_path)
        try:
            settings_path, _ = agent_adapters.setup(harness_primary, 'claude')
            client_report['claude'] = {'status': 'updated', 'path': settings_path.as_posix()}
        finally:
            if old_env is None:
                os.environ.pop('GEWUYOU_TARGETS_FILE', None)
            else:
                os.environ['GEWUYOU_TARGETS_FILE'] = old_env

    doctors: dict[str, dict] = {}
    for ws_id in bound_workspaces:
        try:
            ws = ws_mod.load_workspace(ws_id, config_path=cfg_path)
            doctors[ws_id] = diagnostics.diagnose(ws)
        except (ValueError, OSError) as error:
            doctors[ws_id] = {'status': 'blocked', 'error': str(error)}

    return {
        'schema': 1,
        'status': 'incomplete' if clone_failures else 'applied',
        'projects_dir': str(projects_root),
        'targets_toml': str(cfg_path),
        'default_workspace': selected_default or existing_data.get('default_workspace'),
        'bound_workspaces': bound_workspaces,
        'workspaces': workspace_plans,
        'clone_failures': clone_failures,
        'client_setup': client_report,
        'doctors': doctors,
        'warnings': warnings,
    }


def render_bootstrap(report: dict) -> str:
    verb = {'planned': 'Bootstrap plan (dry-run)', 'applied': 'Bootstrapped', 'incomplete': 'Partially bootstrapped', 'blocked': 'Bootstrap blocked'}[report['status']]
    lines = [f"{verb} · projects_dir={report['projects_dir']} · targets={report['targets_toml']}"]
    for ws in report.get('workspaces', []):
        actions = ', '.join(f"{m['member']}:{m['action']}" for m in ws['members'])
        tag = 'ready' if ws.get('ready_to_bind') else 'skipped'
        if ws.get('bound'):
            tag = 'bound'
        lines.append(f"  - {ws['workspace']} [{tag}]: {actions}")
    for b in report.get('blockers', []):
        lines.append(f"  ! [{b['code']}] {b['subject']}: {b['message']}")
    for f in report.get('clone_failures', []):
        lines.append(f"  ! clone failed {f['workspace']}.{f['member']}: {f['error']}")
    for w in report.get('warnings', []):
        lines.append(f'  ~ {w}')
    if report.get('doctors'):
        summary = ', '.join(f"{k}={v['status']}" for k, v in report['doctors'].items())
        lines.append(f'  doctor: {summary}')
    if report['status'] == 'planned':
        lines.append('Nothing was cloned or written; rerun with --apply to execute.')
    return '\n'.join(lines)


def add_adapter_arguments(root_subparsers) -> None:
    adapter = root_subparsers.add_parser('adapter', help='inspect private adapter collection health').add_subparsers(
        dest='action', required=True,
    )
    p_status = adapter.add_parser('status', help='read-only adapter collection & Git sync health')
    p_status.add_argument('--json', action='store_true')


def add_bootstrap_arguments(work_subparsers) -> None:
    p = work_subparsers.add_parser('bootstrap', help='restore local checkouts, targets.toml, and AI client setup from .harness-adapter/')
    p.add_argument('--projects-dir', type=Path, help='directory containing/receiving member checkouts (default: harness parent)')
    p.add_argument('--workspace', action='append', dest='workspaces', help='limit bootstrap to specific adapter workspace id (repeatable)')
    p.add_argument('--default-workspace', help='set default_workspace after binding')
    p.add_argument('--no-clone', action='store_true', help='bind existing local checkouts only; skip missing repos')
    p.add_argument('--no-client-setup', action='store_true', help='skip updating .claude/settings.local.json')
    p.add_argument('--interactive', action='store_true', help='interactively select workspaces, paths, and default workspace')
    p.add_argument('--apply', action='store_true', help='execute planned clones and configuration writes (default: dry-run)')
    p.add_argument('--json', action='store_true')


def run_adapter_status(args) -> int:
    report = adapter_status()
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_adapter_status(report))
    return 2 if report['status'] != 'ok' else 0


def run_bootstrap(args) -> int:
    try:
        report = bootstrap_workspaces(
            projects_dir=args.projects_dir,
            workspaces_filter=args.workspaces,
            default_workspace=args.default_workspace,
            no_clone=args.no_clone,
            client_setup=not args.no_client_setup,
            interactive=args.interactive,
            apply=args.apply,
        )
    except (BootstrapError, ValueError, OSError) as error:
        if args.json:
            print(json.dumps({'schema': 1, 'status': 'blocked', 'error': str(error)}, indent=2, ensure_ascii=False))
        else:
            print(f'harness: {error}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_bootstrap(report))
    if report['status'] == 'blocked':
        return 2
    if report['status'] == 'incomplete':
        return 1
    return 0
