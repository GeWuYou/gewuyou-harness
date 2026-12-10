#!/usr/bin/env python3
"""Safe, layered removal of a managed workspace (dry-run unless `--apply`).

Default scope (`workspace remove <ws> --apply`) unbinds the workspace from
`.local/targets.toml`, prunes its exclusively owned entries from
`.claude/settings.local.json`, and deletes `.local/<ws>.code-workspace`.
Destructive scopes are opt-in:

  --delete-checkouts   destroy declared worktree.runtime instances, then remove
                       local member checkouts and their pooled `.worktrees/NN`
  --delete-adapter     remove the adapter directory (respecting Git storage modes)
  --clean-local        remove finished `.local/tasks/` and closed `.local/boards/`
                       belonging to this workspace
  --all                shorthand for --delete-checkouts --delete-adapter --clean-local
                       (still dry-run without --apply and still enforces all guards)
"""
from __future__ import annotations

from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

from agent_adapters import prune_claude_directories
import local_space
from platform_support import file_lock, replace_file
from pool_markers import marker_slot
from task_state import command_guard
import workspace as ws_mod

ROOT = Path(__file__).resolve().parents[1]
QUEUE_TERMINAL = {'done', 'removed'}
UNFINISHED_GIT_OPS = (
    'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD',
    'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_START',
)
BARE_KEY = re.compile(r'^[A-Za-z0-9_-]+$')
DEFAULT_WS_LINE = re.compile(r'^\s*(?:default_workspace|"default_workspace"|\'default_workspace\')\s*=')


class WorkspaceRemoveError(ValueError):
    pass


# --- TOML surgical editing + roundtrip verification -----------------------------------

def _strip_toml_comment(line: str) -> str:
    """Return the portion of a single non-multiline TOML line before any `#` comment."""
    in_single = False
    in_double = False
    escaped = False
    for index, ch in enumerate(line):
        if in_double:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '#':
                return line[:index]
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
    return line


def _advance_multiline_state(line: str, state: str | None) -> str | None:
    """Track TOML multiline string delimiters (`\"\"\"` / `'''`) across lines."""
    i = 0
    n = len(line)
    while i < n:
        if state == '"""':
            if line[i] == '\\':
                i += 2
                continue
            if line.startswith('"""', i):
                state = None
                i += 3
                continue
            i += 1
        elif state == "'''":
            if line.startswith("'''", i):
                state = None
                i += 3
                continue
            i += 1
        else:
            ch = line[i]
            if ch == '#':
                break
            if line.startswith('"""', i):
                state = '"""'
                i += 3
            elif line.startswith("'''", i):
                state = "'''"
                i += 3
            elif ch == '"':
                i += 1
                while i < n:
                    if line[i] == '\\':
                        i += 2
                    elif line[i] == '"':
                        i += 1
                        break
                    else:
                        i += 1
            elif ch == "'":
                i += 1
                while i < n and line[i] != "'":
                    i += 1
                i += 1
            else:
                i += 1
    return state


def _parse_dotted_keys(text: str) -> tuple[str, ...] | None:
    """Parse a TOML dotted key path inside `[...]` using tomllib for quoted segments."""
    keys: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i] in ' \t':
            i += 1
        if i >= n:
            break
        if text[i] == '"':
            start = i
            i += 1
            escaped = False
            while i < n:
                if escaped:
                    escaped = False
                elif text[i] == '\\':
                    escaped = True
                elif text[i] == '"':
                    i += 1
                    break
                i += 1
            else:
                return None
            raw = text[start:i]
            try:
                keys.append(tomllib.loads(f'k = {raw}')['k'])
            except tomllib.TOMLDecodeError:
                return None
        elif text[i] == "'":
            start = i
            i += 1
            while i < n and text[i] != "'":
                i += 1
            if i >= n:
                return None
            i += 1
            keys.append(text[start + 1:i - 1])
        else:
            start = i
            while i < n and text[i] not in ' \t.':
                i += 1
            segment = text[start:i]
            if not segment or not BARE_KEY.fullmatch(segment):
                return None
            keys.append(segment)
        while i < n and text[i] in ' \t':
            i += 1
        if i < n:
            if text[i] != '.':
                return None
            i += 1
    return tuple(keys) if keys else None


def _parse_table_header(line: str) -> tuple[str, ...] | None:
    stripped = _strip_toml_comment(line).strip()
    if not stripped.startswith('['):
        return None
    if stripped.startswith('[[') and stripped.endswith(']]'):
        inner = stripped[2:-2].strip()
    elif stripped.endswith(']'):
        inner = stripped[1:-1].strip()
    else:
        return None
    return _parse_dotted_keys(inner)


def _format_toml_key(key: str) -> str:
    return key if BARE_KEY.fullmatch(key) else json.dumps(key, ensure_ascii=False)


def _format_toml_value(value) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return '[' + ', '.join(_format_toml_value(item) for item in value) + ']'
    if isinstance(value, dict):
        items = [f'{_format_toml_key(k)} = {_format_toml_value(v)}' for k, v in value.items()]
        return '{' + ', '.join(items) + '}'
    raise WorkspaceRemoveError(f'unsupported TOML value type: {type(value).__name__}')


def dump_targets_toml(data: dict) -> str:
    """Deterministic canonical TOML serializer for targets.toml fallback."""
    lines: list[str] = []
    if 'default_workspace' in data:
        lines.append(f'default_workspace = {_format_toml_value(data["default_workspace"])}')

    def emit_table(path: tuple[str, ...], table: dict) -> None:
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
        subtables = {k: v for k, v in table.items() if isinstance(v, dict)}
        if scalars or not subtables:
            if lines:
                lines.append('')
            header = '.'.join(_format_toml_key(part) for part in path)
            lines.append(f'[{header}]')
            for k, v in scalars.items():
                lines.append(f'{_format_toml_key(k)} = {_format_toml_value(v)}')
        for k, v in subtables.items():
            emit_table((*path, k), v)

    workspaces = data.get('workspaces') or {}
    if not workspaces:
        if lines:
            lines.append('')
        lines.append('[workspaces]')
    else:
        for ws_name, spec in workspaces.items():
            emit_table(('workspaces', ws_name), spec)
    return '\n'.join(lines) + '\n'


def remove_workspace_from_toml(text: str, workspace_name: str, new_default: str | None = None) -> str:
    """Remove `workspace_name` from targets.toml text, preserving comments when possible.

    Every output is verified by `tomllib.loads(result) == expected`.
    """
    original = tomllib.loads(text)
    if not isinstance(original.get('workspaces'), dict) or workspace_name not in original['workspaces']:
        raise WorkspaceRemoveError(f'workspace not found in targets.toml: {workspace_name}')
    expected = copy.deepcopy(original)
    del expected['workspaces'][workspace_name]
    if new_default is not None:
        expected['default_workspace'] = new_default
    elif expected.get('default_workspace') == workspace_name:
        expected.pop('default_workspace', None)
    target_default = expected.get('default_workspace')

    out_lines: list[str] = []
    pending_comments: list[str] = []
    in_multiline: str | None = None
    in_root = True
    skipping = False
    default_written = False

    for line in text.splitlines(keepends=True):
        if in_multiline is None:
            header = _parse_table_header(line)
            if header is not None:
                in_root = False
                skipping = len(header) >= 2 and header[0] == 'workspaces' and header[1] == workspace_name
                if not skipping:
                    if pending_comments:
                        out_lines.extend(pending_comments)
                        pending_comments.clear()
                    out_lines.append(line)
                else:
                    pending_comments.clear()
            elif in_root and DEFAULT_WS_LINE.match(line):
                if target_default is not None:
                    out_lines.append(f'default_workspace = {_format_toml_value(target_default)}\n')
                    default_written = True
            elif skipping:
                stripped = line.strip()
                if not stripped or stripped.startswith('#'):
                    pending_comments.append(line)
                else:
                    pending_comments.clear()
            else:
                out_lines.append(line)
        else:
            if not skipping:
                out_lines.append(line)
            else:
                pending_comments.clear()
        in_multiline = _advance_multiline_state(line, in_multiline)

    if target_default is not None and not default_written:
        out_lines.insert(0, f'default_workspace = {_format_toml_value(target_default)}\n')

    candidate = ''.join(out_lines)
    candidate = re.sub(r'\n{3,}', '\n\n', candidate).lstrip('\n')
    if candidate and not candidate.endswith('\n'):
        candidate += '\n'
    if not expected['workspaces']:
        try:
            parsed_tmp = tomllib.loads(candidate) if candidate else {}
        except tomllib.TOMLDecodeError:
            parsed_tmp = None
        if isinstance(parsed_tmp, dict) and 'workspaces' not in parsed_tmp:
            candidate = (candidate + '\n' if candidate else '') + '[workspaces]\n'

    try:
        if tomllib.loads(candidate) == expected:
            return candidate
    except tomllib.TOMLDecodeError:
        pass

    fallback = dump_targets_toml(expected)
    if tomllib.loads(fallback) != expected:
        raise WorkspaceRemoveError('internal error: serialized targets.toml failed roundtrip check')
    return fallback


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        replace_file(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


# --- Git & path helpers ---------------------------------------------------------------

def _git(path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(path), *args], capture_output=True, text=True, timeout=30)


def _resolve_raw_path(config_path: Path, value: str | None) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = Path(value).expanduser()
    combined = raw if raw.is_absolute() else config_path.parent / raw
    return combined.resolve(strict=False)


def _norm(path: Path | str) -> str:
    return Path(path).expanduser().resolve(strict=False).as_posix()


def _path_is_under(candidate: Path, ancestor: Path) -> bool:
    c = candidate.resolve(strict=False)
    a = ancestor.resolve(strict=False)
    return c == a or a in c.parents


def _paths_overlap(a: Path, b: Path) -> bool:
    ra = a.resolve(strict=False)
    rb = b.resolve(strict=False)
    return ra == rb or ra in rb.parents or rb in ra.parents


def _harness_primary(harness_root: Path | None = None) -> Path:
    base = Path(harness_root or ROOT).expanduser().resolve(strict=False)
    if (base / '.git').exists():
        try:
            return ws_mod.primary_checkout(base)
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return base


def _git_common_dir(path: Path) -> Path | None:
    result = _git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return Path(result.stdout.strip()).resolve(strict=False)


def _git_toplevel(path: Path) -> Path | None:
    result = _git(path, 'rev-parse', '--show-toplevel')
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return Path(result.stdout.strip()).resolve(strict=False)


def _worktree_paths(repo: Path) -> list[Path]:
    result = _git(repo, 'worktree', 'list', '--porcelain', '-z')
    if result.returncode != 0:
        return [repo]
    paths = []
    for record in result.stdout.split('\0\0'):
        if not record:
            continue
        first = record.split('\0', 1)[0]
        if first.startswith('worktree '):
            paths.append(Path(first[len('worktree '):]).resolve(strict=False))
    return paths or [repo]


def _inspect_git_safety(primary: Path, worktrees: list[Path]) -> dict:
    """Inspect uncommitted changes, stashes, unfinished ops, remote & unpushed commits."""
    dirty_paths: list[str] = []
    unfinished_ops: list[dict] = []
    detached_unpushed: list[str] = []

    has_head = _git(primary, 'rev-parse', '--verify', 'HEAD').returncode == 0
    remotes_res = _git(primary, 'remote')
    remotes = [line.strip() for line in remotes_res.stdout.splitlines() if line.strip()] if remotes_res.returncode == 0 else []
    no_remote = has_head and ('origin' not in remotes)

    stash_res = _git(primary, 'stash', 'list')
    stashes = [line for line in stash_res.stdout.splitlines() if line.strip()] if stash_res.returncode == 0 else []

    nested_wt_rels = set()
    for wt in worktrees:
        if wt != primary and _path_is_under(wt, primary):
            nested_wt_rels.add(wt.relative_to(primary).as_posix().rstrip('/'))

    for wt in worktrees:
        if not wt.is_dir():
            continue
        status = _git(wt, 'status', '--porcelain', '--untracked-files=all')
        if status.returncode == 0 and status.stdout.strip():
            lines = [line for line in status.stdout.splitlines() if line.strip()]
            if wt == primary and nested_wt_rels:
                lines = [
                    line for line in lines
                    if not (line.startswith('?? ') and line[3:].strip().rstrip('/') in nested_wt_rels)
                ]
            if lines:
                dirty_paths.append(str(wt))
        for op in UNFINISHED_GIT_OPS:
            op_res = _git(wt, 'rev-parse', '--path-format=absolute', '--git-path', op)
            if op_res.returncode == 0 and op_res.stdout.strip() and Path(op_res.stdout.strip()).exists():
                unfinished_ops.append({'checkout': str(wt), 'operation': op})
        if has_head:
            branch_res = _git(wt, 'branch', '--show-current')
            if branch_res.returncode == 0 and not branch_res.stdout.strip():
                if remotes:
                    cnt = _git(wt, 'rev-list', '--count', 'HEAD', '--not', '--remotes')
                    if cnt.returncode == 0 and int(cnt.stdout.strip() or '0') > 0:
                        detached_unpushed.append(str(wt))
                else:
                    detached_unpushed.append(str(wt))

    unpushed_branches: list[dict] = []
    if has_head:
        refs = _git(primary, 'for-each-ref', '--format=%(refname:short)', 'refs/heads')
        if refs.returncode == 0:
            for branch in [b.strip() for b in refs.stdout.splitlines() if b.strip()]:
                if marker_slot(branch) is not None:
                    continue
                if remotes:
                    cnt = _git(primary, 'rev-list', '--count', f'refs/heads/{branch}', '--not', '--remotes')
                    count = int(cnt.stdout.strip() or '0') if cnt.returncode == 0 else 0
                    if count > 0:
                        unpushed_branches.append({'branch': branch, 'commits': count})
                else:
                    cnt = _git(primary, 'rev-list', '--count', f'refs/heads/{branch}')
                    count = int(cnt.stdout.strip() or '0') if cnt.returncode == 0 else 0
                    if count > 0:
                        unpushed_branches.append({'branch': branch, 'commits': count})

    has_risk = bool(dirty_paths or unfinished_ops or stashes or no_remote or unpushed_branches or detached_unpushed)
    return {
        'has_risk': has_risk,
        'dirty_worktrees': dirty_paths,
        'unfinished_ops': unfinished_ops,
        'stash_count': len(stashes),
        'no_remote': no_remote,
        'unpushed_branches': unpushed_branches,
        'detached_unpushed': detached_unpushed,
    }


def _inspect_leases(common_dir: Path) -> tuple[list[dict], list[str]]:
    """Return (active_leases, unreadable_lease_files) for a Git common dir."""
    active: list[dict] = []
    unreadable: list[str] = []
    for path in sorted(common_dir.glob('*-worktree-manager-leases.json')):
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
            leases = raw.get('leases')
            if not isinstance(raw, dict) or not isinstance(leases, dict):
                raise ValueError('invalid leases registry')
        except (OSError, ValueError):
            unreadable.append(str(path))
            continue
        namespace = path.name.removesuffix('-worktree-manager-leases.json')
        for slot, lease in leases.items():
            if isinstance(lease, dict):
                active.append({
                    'namespace': namespace,
                    'slot': slot,
                    'lease_file': str(path),
                    'lease_id': lease.get('lease_id'),
                    'branch': lease.get('branch'),
                    'checkout': lease.get('checkout'),
                    'goal': lease.get('goal'),
                    'hold': lease.get('hold'),
                    'pr': lease.get('pr'),
                })
    return active, unreadable


# --- Runtime capability invocation ----------------------------------------------------

def _runtime_env(workspace_name: str, member_name: str, checkout: Path, adapter: Path,
                 manifest: dict, lease_id: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith('GEWUYOU_')}
    env.update(
        GEWUYOU_TARGET_KIND='member',
        GEWUYOU_WORKSPACE=workspace_name,
        GEWUYOU_MEMBER=member_name,
        GEWUYOU_PROJECT_ROOT=str(checkout),
        GEWUYOU_ADAPTER_ROOT=str(adapter),
        GEWUYOU_MARKER_PREFIX=manifest['workspace'].get('marker_prefix', workspace_name),
        GEWUYOU_SHARED_LINKS=json.dumps(manifest.get('worktree', {}).get('shared_links', [])),
        GEWUYOU_DEFAULT_BASE_BRANCH=manifest['workspace'].get('default_base_branch') or '',
        GEWUYOU_POOL_BASE_REF=manifest.get('worktree', {}).get('base_ref', ''),
        PREVIEW_TASK_ID=lease_id,
    )
    return env


def _invoke_runtime(argv: list[str], checkout: Path, env: dict[str, str],
                    expected_task: str, *extra: str) -> dict:
    try:
        result = subprocess.run([*argv, *extra], cwd=str(checkout), env=env,
                                capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as error:
        raise WorkspaceRemoveError(f'runtime capability failed to execute: {error}') from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-400:]
        raise WorkspaceRemoveError(f'runtime capability exited {result.returncode}: {detail}')
    try:
        payload = json.loads(result.stdout)
    except ValueError as error:
        raise WorkspaceRemoveError('runtime capability did not return valid JSON') from error
    if not isinstance(payload, dict) or payload.get('schema') != 1:
        raise WorkspaceRemoveError('runtime capability returned unsupported schema')
    if Path(str(payload.get('checkout') or '')).resolve(strict=False) != checkout.resolve(strict=False):
        raise WorkspaceRemoveError('runtime capability checkout mismatch')
    if payload.get('task') != expected_task:
        raise WorkspaceRemoveError('runtime capability task mismatch')
    if not isinstance(payload.get('instance'), str) or not payload['instance']:
        raise WorkspaceRemoveError('runtime capability missing instance identity')
    return payload


def _destroy_runtime_entry(entry: dict) -> dict:
    checkout = Path(entry['checkout'])
    env = entry['env']
    status_argv = entry['status_argv']
    destroy_argv = entry['destroy_argv']
    task_id = entry['lease_id']

    current = _invoke_runtime(status_argv, checkout, env, task_id)
    if current.get('status') == 'destroyed':
        return {'checkout': str(checkout), 'lease_id': task_id, 'instance': current['instance'], 'status': 'already-destroyed'}
    planned = _invoke_runtime(destroy_argv, checkout, env, task_id, '--dry-run')
    if planned.get('status') != 'planned' or planned.get('instance') != current['instance']:
        raise WorkspaceRemoveError(f'runtime destroy dry-run mismatch for {checkout}')
    destroyed = _invoke_runtime(destroy_argv, checkout, env, task_id, '--confirm-instance', current['instance'])
    if destroyed.get('status') != 'destroyed' or destroyed.get('instance') != current['instance']:
        raise WorkspaceRemoveError(f'runtime destroy failed for {checkout} ({current["instance"]})')
    verify = _invoke_runtime(status_argv, checkout, env, task_id)
    if verify.get('status') != 'destroyed':
        raise WorkspaceRemoveError(f'runtime still not destroyed after cleanup for {checkout}')
    return {'checkout': str(checkout), 'lease_id': task_id, 'instance': current['instance'], 'status': 'destroyed'}


# --- Blocker helper -------------------------------------------------------------------

def _blocker(code: str, subject: str, message: str, *, hard: bool = False,
             override_flag: str | None = None, recovery: str = '') -> dict:
    item = {'code': code, 'subject': subject, 'message': message, 'hard': hard}
    if override_flag:
        item['override_flag'] = override_flag
    if recovery:
        item['recovery'] = recovery
    return item


# --- Inventory & planning -------------------------------------------------------------

def plan_remove(
    workspace_name: str,
    *,
    config_path: Path | None = None,
    local_dir: Path | None = None,
    harness_root: Path | None = None,
    delete_checkouts: bool = False,
    delete_adapter: bool = False,
    clean_local: bool = False,
    default_workspace: str | None = None,
    discard_git_state: bool = False,
    allow_open_state: bool = False,
    allow_external_adapter: bool = False,
    sizes: bool = True,
) -> dict:
    """Inspect everything owned by `workspace_name` and build a removal plan without writing."""
    ws_mod.identifier(workspace_name)
    harness_primary = _harness_primary(harness_root)
    harness_common = _git_common_dir(harness_primary) if (harness_primary / '.git').exists() else None
    collection_root = (harness_primary / '.harness-adapter').resolve(strict=False)

    cfg_path, data = ws_mod.local_config(config_path, allow_empty=True)
    workspaces = data['workspaces']
    if workspace_name not in workspaces:
        raise WorkspaceRemoveError(f'workspace {workspace_name!r} is not configured in {cfg_path}')

    raw = workspaces[workspace_name]
    if not isinstance(raw, dict):
        raise WorkspaceRemoveError(f'invalid workspace mapping for {workspace_name!r}')

    resolved_local = (
        Path(local_dir).expanduser().resolve(strict=False)
        if local_dir is not None
        else local_space.local_root(harness_primary).resolve(strict=False)
    )
    boards_root = (
        Path(os.environ['GEWUYOU_BOARDS_DIR']).expanduser().resolve(strict=False)
        if local_dir is None and os.environ.get('GEWUYOU_BOARDS_DIR')
        else resolved_local / 'boards'
    )

    blockers: list[dict] = []
    warnings: list[str] = []

    remaining = {name: spec for name, spec in workspaces.items() if name != workspace_name}
    if default_workspace is not None:
        try:
            ws_mod.identifier(default_workspace)
        except ValueError as error:
            blockers.append(_blocker('INVALID_DEFAULT', 'default_workspace', str(error), hard=True))
        else:
            if default_workspace == workspace_name or default_workspace not in remaining:
                blockers.append(_blocker(
                    'INVALID_DEFAULT', 'default_workspace',
                    f'--default-workspace {default_workspace!r} must name another remaining workspace',
                    hard=True,
                ))

    # Collect resources owned by remaining workspaces so shared repos/adapters/paths are protected.
    shared_git_commons: dict[Path, list[str]] = {}
    shared_adapters: dict[Path, list[str]] = {}
    keep_claude_dirs: set[str] = set()
    for other_name, other_spec in remaining.items():
        if not isinstance(other_spec, dict):
            continue
        other_adapter = _resolve_raw_path(cfg_path, other_spec.get('adapter'))
        if other_adapter is not None:
            shared_adapters.setdefault(other_adapter, []).append(other_name)
            keep_claude_dirs.add(_norm(other_adapter))
        for other_member in (other_spec.get('members') or {}).values():
            if not isinstance(other_member, dict):
                continue
            mp = _resolve_raw_path(cfg_path, other_member.get('path'))
            if mp is None:
                continue
            keep_claude_dirs.add(_norm(mp))
            if mp.is_dir():
                cdir = _git_common_dir(mp)
                if cdir is not None:
                    shared_git_commons.setdefault(cdir, []).append(other_name)
                    if cdir.name == '.git':
                        keep_claude_dirs.add(_norm(cdir.parent))

    # Inspect adapter.
    adapter_path = _resolve_raw_path(cfg_path, raw.get('adapter'))
    adapter_exists = adapter_path is not None and (adapter_path.exists() or local_space._is_link(adapter_path))
    if not adapter_exists:
        adapter_mode = 'missing'
    elif not _path_is_under(adapter_path, collection_root) or adapter_path == collection_root:
        adapter_mode = 'external'
    elif (adapter_path / '.git').exists():
        adapter_mode = 'independent-git'
    elif (collection_root / '.git').exists():
        adapter_mode = 'collection-git'
    else:
        adapter_mode = 'local'

    manifest = None
    if adapter_exists and adapter_path.is_dir() and (adapter_path / 'workspace.toml').is_file():
        try:
            manifest = ws_mod.validate_manifest(adapter_path)
        except (ValueError, OSError) as error:
            warnings.append(f'adapter manifest is invalid or unreadable: {error}')

    ws_claude_candidates: set[str] = set()
    if adapter_path is not None:
        ws_claude_candidates.add(_norm(adapter_path))

    # Inspect adapter deletion safety.
    adapter_action = None
    if delete_adapter:
        if not adapter_exists:
            warnings.append(f'adapter directory already missing: {adapter_path}')
        else:
            if adapter_path == harness_primary or harness_primary in adapter_path.parents or adapter_path in harness_primary.parents:
                # Allowed ONLY when strictly inside <harness_primary>/.harness-adapter/<ws>
                if not (_path_is_under(adapter_path, collection_root) and adapter_path != collection_root):
                    blockers.append(_blocker(
                        'OVERLAPS_HARNESS', str(adapter_path),
                        'adapter path overlaps the harness repository outside .harness-adapter/',
                        hard=True,
                    ))
            if adapter_path in shared_adapters:
                blockers.append(_blocker(
                    'SHARED_ADAPTER', str(adapter_path),
                    f'adapter directory is also used by remaining workspace(s): {", ".join(shared_adapters[adapter_path])}',
                    hard=True,
                ))
            if adapter_mode == 'external' and not allow_external_adapter:
                blockers.append(_blocker(
                    'EXTERNAL_ADAPTER', str(adapter_path),
                    'adapter lives outside .harness-adapter/; pass --allow-external-adapter to remove it',
                    hard=True,
                    recovery='Pass --allow-external-adapter if you explicitly want to delete this external directory.',
                ))
            if adapter_mode == 'independent-git' and not discard_git_state:
                safety = _inspect_git_safety(adapter_path, _worktree_paths(adapter_path))
                if safety['has_risk']:
                    blockers.append(_blocker(
                        'ADAPTER_GIT_AT_RISK', str(adapter_path),
                        'independent adapter Git repository has uncommitted, stashed, or unpushed changes',
                        override_flag='--discard-git-state',
                        recovery='Commit/push adapter changes first, or pass --discard-git-state.',
                    ))
            elif adapter_mode == 'collection-git' and not discard_git_state:
                rel = adapter_path.relative_to(collection_root).as_posix()
                status = _git(collection_root, 'status', '--porcelain', '--untracked-files=all', '--', rel)
                if status.returncode == 0 and status.stdout.strip():
                    blockers.append(_blocker(
                        'ADAPTER_GIT_AT_RISK', str(adapter_path),
                        f'adapter directory has uncommitted changes inside collection repo {collection_root}',
                        override_flag='--discard-git-state',
                        recovery='Commit or discard edits in .harness-adapter first, or pass --discard-git-state.',
                    ))
            adapter_action = {
                'path': str(adapter_path),
                'storage_mode': adapter_mode,
                'bytes': local_space.size_of(adapter_path) if sizes else None,
            }

    # Inspect members.
    members_report: list[dict] = []
    checkout_actions: list[dict] = []
    runtime_actions: list[dict] = []
    member_roots_for_matching: list[Path] = []
    seen_primaries: set[Path] = set()

    runtime_spec = (manifest or {}).get('worktree', {}).get('runtime', {}) if isinstance(manifest, dict) else {}
    runtime_caps = (manifest or {}).get('capabilities', {}) if isinstance(manifest, dict) else {}
    runtime_owner = runtime_caps[runtime_spec['status']]['member'] if runtime_spec else None

    for member_name, mspec in (raw.get('members') or {}).items():
        if not isinstance(mspec, dict):
            continue
        mapped = _resolve_raw_path(cfg_path, mspec.get('path'))
        if mapped is None:
            continue
        ws_claude_candidates.add(_norm(mapped))
        member_roots_for_matching.append(mapped)

        exists = mapped.exists() or local_space._is_link(mapped)
        if not exists:
            members_report.append({'name': member_name, 'mapped_path': str(mapped), 'state': 'missing'})
            continue

        if _paths_overlap(mapped, harness_primary):
            blockers.append(_blocker(
                'OVERLAPS_HARNESS', str(mapped),
                f'member {member_name!r} overlaps the harness repository',
                hard=True,
            ))
            members_report.append({'name': member_name, 'mapped_path': str(mapped), 'state': 'overlaps-harness'})
            continue

        common_dir = _git_common_dir(mapped) if mapped.is_dir() else None
        if common_dir is None:
            members_report.append({'name': member_name, 'mapped_path': str(mapped), 'state': 'not_git'})
            if delete_checkouts:
                if not discard_git_state:
                    blockers.append(_blocker(
                        'NON_GIT_CHECKOUT', str(mapped),
                        f'member {member_name!r} exists but is not a Git repository; refusing to delete without --discard-git-state',
                        override_flag='--discard-git-state',
                    ))
                checkout_actions.append({
                    'member': member_name,
                    'primary_checkout': str(mapped),
                    'pool_worktrees': [],
                    'mapped_is_worktree': False,
                    'bytes': local_space.size_of(mapped) if sizes else None,
                })
            continue

        if harness_common is not None and common_dir == harness_common:
            blockers.append(_blocker(
                'OVERLAPS_HARNESS', str(mapped),
                f'member {member_name!r} shares Git metadata with this harness',
                hard=True,
            ))
            members_report.append({'name': member_name, 'mapped_path': str(mapped), 'state': 'overlaps-harness'})
            continue

        primary = common_dir.parent if common_dir.name == '.git' else (_git_toplevel(mapped) or mapped)
        if _paths_overlap(primary, harness_primary):
            blockers.append(_blocker(
                'OVERLAPS_HARNESS', str(primary),
                f'member {member_name!r} primary checkout overlaps the harness repository',
                hard=True,
            ))
            members_report.append({'name': member_name, 'mapped_path': str(mapped), 'primary_checkout': str(primary),
                                   'state': 'overlaps-harness'})
            continue

        ws_claude_candidates.add(_norm(primary))
        member_roots_for_matching.extend([primary, common_dir])

        worktrees = _worktree_paths(primary)
        pool_dir = (primary / '.worktrees').resolve(strict=False)
        pool_worktrees = [wt for wt in worktrees if wt != primary and _path_is_under(wt, pool_dir)]
        external_worktrees = [wt for wt in worktrees if wt != primary and not _path_is_under(wt, primary)]
        mapped_is_worktree = mapped != primary
        leases, unreadable_leases = _inspect_leases(common_dir)

        member_info = {
            'name': member_name,
            'mapped_path': str(mapped),
            'primary_checkout': str(primary),
            'mapped_is_worktree': mapped_is_worktree,
            'state': 'git',
            'pool_worktrees': [str(wt) for wt in pool_worktrees],
            'external_worktrees': [str(wt) for wt in external_worktrees],
            'active_leases': len(leases),
        }

        if mapped_is_worktree and delete_checkouts:
            warnings.append(
                f'member {member_name!r} is bound to worktree {mapped}; --delete-checkouts targets full primary checkout {primary}'
            )

        if delete_checkouts and primary not in seen_primaries:
            seen_primaries.add(primary)
            if common_dir in shared_git_commons:
                blockers.append(_blocker(
                    'SHARED_REPOSITORY', str(primary),
                    f'repository is shared with remaining workspace(s): {", ".join(shared_git_commons[common_dir])}',
                    hard=True,
                ))
            if external_worktrees:
                blockers.append(_blocker(
                    'EXTERNAL_WORKTREES', str(primary),
                    'repository has external worktrees outside primary checkout: ' + ', '.join(str(p) for p in external_worktrees),
                    hard=True,
                    recovery='Inspect and remove those external worktrees with `git worktree remove` first.',
                ))
            if unreadable_leases:
                blockers.append(_blocker(
                    'UNREADABLE_LEASES', str(primary),
                    'unreadable worktree lease registry: ' + ', '.join(unreadable_leases),
                    hard=True,
                ))
            if leases and not discard_git_state:
                lease_desc = ', '.join(
                    f"slot {l['slot']} ({l.get('branch') or l.get('lease_id')})" for l in leases
                )
                blockers.append(_blocker(
                    'ACTIVE_LEASES', str(primary),
                    f'active worktree lease(s) still held: {lease_desc}',
                    override_flag='--discard-git-state',
                    recovery='Release or recover active tasks first, or pass --discard-git-state.',
                ))
            safety = _inspect_git_safety(primary, worktrees)
            member_info['git_safety'] = safety
            if safety['has_risk'] and not discard_git_state:
                reasons = []
                if safety['dirty_worktrees']:
                    reasons.append(f"dirty worktrees ({len(safety['dirty_worktrees'])})")
                if safety['unfinished_ops']:
                    reasons.append('unfinished Git operations')
                if safety['stash_count']:
                    reasons.append(f"stashes ({safety['stash_count']})")
                if safety['no_remote']:
                    reasons.append('no origin remote')
                if safety['unpushed_branches']:
                    names = ', '.join(f"{b['branch']} (+{b['commits']})" for b in safety['unpushed_branches'])
                    reasons.append(f'unpushed branches: {names}')
                if safety['detached_unpushed']:
                    reasons.append('unpushed detached HEAD commits')
                blockers.append(_blocker(
                    'GIT_DATA_AT_RISK', str(primary),
                    f'local Git data would be lost: {"; ".join(reasons)}',
                    override_flag='--discard-git-state',
                    recovery='Push/commit/stash-pop your work first, or pass --discard-git-state to discard.',
                ))

            # Probe declared worktree.runtime for active leased slots.
            if runtime_owner == member_name and manifest is not None and adapter_path is not None:
                status_cap = runtime_caps[runtime_spec['status']]
                destroy_cap = runtime_caps[runtime_spec['destroy']]
                for lease in leases:
                    lease_id = lease.get('lease_id')
                    wt_str = lease.get('checkout') or (
                        str(primary / '.worktrees' / f"{int(lease['slot']):02d}")
                        if str(lease.get('slot', '')).isdigit() else None
                    )
                    if not lease_id or not wt_str:
                        continue
                    wt_path = Path(wt_str).resolve(strict=False)
                    if not wt_path.is_dir():
                        continue
                    env = _runtime_env(workspace_name, member_name, wt_path, adapter_path, manifest, lease_id)
                    try:
                        status_report = _invoke_runtime(status_cap['argv'], wt_path, env, lease_id)
                    except WorkspaceRemoveError as error:
                        blockers.append(_blocker(
                            'RUNTIME_STATUS_UNAVAILABLE', str(wt_path), str(error), hard=True,
                        ))
                        continue
                    if status_report.get('status') != 'destroyed':
                        runtime_actions.append({
                            'member': member_name,
                            'checkout': str(wt_path),
                            'lease_id': lease_id,
                            'instance': status_report['instance'],
                            'status': status_report.get('status'),
                            'status_argv': status_cap['argv'],
                            'destroy_argv': destroy_cap['argv'],
                            'env': env,
                        })

            checkout_actions.append({
                'member': member_name,
                'primary_checkout': str(primary),
                'common_dir': str(common_dir),
                'namespace': (manifest or {}).get('workspace', {}).get('marker_prefix', workspace_name),
                'pool_worktrees': [str(wt) for wt in pool_worktrees],
                'mapped_is_worktree': mapped_is_worktree,
                'bytes': local_space.size_of(primary) if sizes else None,
            })

        members_report.append(member_info)

    # Inspect open/closed boards for this workspace.
    open_boards: list[dict] = []
    closed_boards: list[dict] = []
    if boards_root.is_dir():
        for board_dir in sorted(p for p in boards_root.iterdir() if p.is_dir()):
            bdata = local_space._read_json(board_dir / 'board.json')
            if not isinstance(bdata, dict) or bdata.get('workspace') != workspace_name:
                continue
            closed = local_space.board_closed(board_dir)
            entry = {
                'id': bdata.get('id', board_dir.name),
                'path': str(board_dir),
                'bytes': local_space.size_of(board_dir) if sizes else None,
            }
            if closed is True:
                closed_boards.append(entry)
            else:
                open_boards.append(entry)
    if open_boards and not allow_open_state:
        blockers.append(_blocker(
            'OPEN_BOARDS', workspace_name,
            'open manager board(s) reference this workspace: ' + ', '.join(b['id'] for b in open_boards),
            override_flag='--allow-open-state',
            recovery='Finish or cancel those boards first, or pass --allow-open-state.',
        ))

    # Inspect open delivery queues referencing this workspace or its checkouts.
    open_queues: list[dict] = []
    queues_dir = resolved_local / 'delivery-queues'
    if queues_dir.is_dir():
        for qpath in sorted(queues_dir.glob('*.json')):
            qdata = local_space._read_json(qpath)
            if not isinstance(qdata, dict) or not isinstance(qdata.get('entries'), list):
                continue
            matched_entries = []
            for item in qdata['entries']:
                if not isinstance(item, dict) or item.get('status') in QUEUE_TERMINAL:
                    continue
                target = item.get('target') or {}
                if target.get('workspace') == workspace_name:
                    matched_entries.append(item.get('id') or item.get('status'))
                    continue
                q_checkout = target.get('checkout')
                if isinstance(q_checkout, str) and q_checkout:
                    q_path = Path(q_checkout).expanduser().resolve(strict=False)
                    if any(_path_is_under(q_path, mroot) for mroot in member_roots_for_matching):
                        matched_entries.append(item.get('id') or item.get('status'))
            if matched_entries:
                open_queues.append({'path': str(qpath), 'entries': matched_entries})
    if open_queues and not allow_open_state:
        blockers.append(_blocker(
            'OPEN_DELIVERY_QUEUES', workspace_name,
            'open delivery queue(s) reference this workspace: ' + ', '.join(Path(q['path']).name for q in open_queues),
            override_flag='--allow-open-state',
            recovery='Complete or cancel those delivery queue entries first, or pass --allow-open-state.',
        ))

    # Inspect `.local/<ws>.code-workspace`.
    editor_file = resolved_local / f'{workspace_name}.code-workspace'
    editor_action = (
        {'path': str(editor_file), 'bytes': local_space.size_of(editor_file) if sizes else None}
        if editor_file.is_file() or local_space._is_link(editor_file)
        else None
    )

    # Inspect finished task spaces belonging to this workspace's members.
    local_task_actions: list[dict] = []
    tasks_dir = resolved_local / 'tasks'
    if tasks_dir.is_dir() and member_roots_for_matching:
        for tdir in sorted(p for p in tasks_dir.iterdir() if p.is_dir()):
            owner = local_space._read_json(tdir / 'owner.json')
            if not isinstance(owner, dict):
                continue
            matched = False
            for field in ('checkout', 'lease_file'):
                val = owner.get(field)
                if isinstance(val, str) and val:
                    p = Path(val).expanduser().resolve(strict=False)
                    if any(_path_is_under(p, mroot) for mroot in member_roots_for_matching):
                        matched = True
                        break
            if not matched:
                continue
            if local_space.lease_alive(owner) is False:
                local_task_actions.append({
                    'path': str(tdir),
                    'lease_id': owner.get('lease_id', tdir.name),
                    'bytes': local_space.size_of(tdir) if sizes else None,
                })

    # Preview Claude `additionalDirectories` pruning.
    claude_prune_preview: list[str] = []
    claude_settings_path = harness_primary / '.claude/settings.local.json'
    if claude_settings_path.is_file():
        cdata = local_space._read_json(claude_settings_path)
        if isinstance(cdata, dict):
            existing_dirs = (cdata.get('permissions') or {}).get('additionalDirectories') or []
            prune_norm = ws_claude_candidates - keep_claude_dirs
            claude_prune_preview = [
                d for d in existing_dirs if isinstance(d, str) and _norm(d) in prune_norm
            ]

    # Summarize default_workspace transition.
    current_default = data.get('default_workspace')
    if default_workspace is not None:
        default_change = {'before': current_default, 'after': default_workspace}
    elif current_default == workspace_name:
        default_change = {'before': current_default, 'after': None}
    else:
        default_change = {'before': current_default, 'after': current_default}

    local_cleanup_actions = (
        [{'category': 'task', **item} for item in local_task_actions]
        + [{'category': 'board', **item} for item in closed_boards]
    ) if clean_local else []

    total_bytes = 0
    if sizes:
        for item in checkout_actions:
            total_bytes += item.get('bytes') or 0
        if adapter_action:
            total_bytes += adapter_action.get('bytes') or 0
        if editor_action:
            total_bytes += editor_action.get('bytes') or 0
        for item in local_cleanup_actions:
            total_bytes += item.get('bytes') or 0

    return {
        'schema': 1,
        'workspace': workspace_name,
        'status': 'blocked' if blockers else 'planned',
        'config_path': str(cfg_path),
        'local_dir': str(resolved_local),
        'harness_primary': str(harness_primary),
        'scope': {
            'unbind': True,
            'delete_checkouts': delete_checkouts,
            'delete_adapter': delete_adapter,
            'clean_local': clean_local,
        },
        'default_workspace': default_change,
        'adapter': {
            'path': str(adapter_path) if adapter_path else None,
            'storage_mode': adapter_mode,
        },
        'members': members_report,
        'blockers': blockers,
        'warnings': warnings,
        'actions': {
            'targets_toml': str(cfg_path),
            'claude_prune': claude_prune_preview,
            'editor_workspace': editor_action,
            'runtimes': [
                {k: v for k, v in r.items() if k not in ('env', 'status_argv', 'destroy_argv')}
                for r in runtime_actions
            ],
            'checkouts': checkout_actions,
            'adapter': adapter_action,
            'local_cleanup': local_cleanup_actions,
        },
        'total_bytes': total_bytes if sizes else None,
        '_internal': {
            'runtime_exec': runtime_actions,
            'ws_claude_candidates': sorted(ws_claude_candidates),
            'keep_claude_dirs': sorted(keep_claude_dirs),
            'collection_root': str(collection_root),
            'adapter_path': str(adapter_path) if adapter_path else None,
            'adapter_mode': adapter_mode,
        },
    }


def _strip_internal(report: dict) -> dict:
    return {k: v for k, v in report.items() if k != '_internal'}


def remove_workspace(
    workspace_name: str,
    *,
    execute: bool = False,
    config_path: Path | None = None,
    local_dir: Path | None = None,
    harness_root: Path | None = None,
    delete_checkouts: bool = False,
    delete_adapter: bool = False,
    clean_local: bool = False,
    default_workspace: str | None = None,
    discard_git_state: bool = False,
    allow_open_state: bool = False,
    allow_external_adapter: bool = False,
    sizes: bool = True,
) -> dict:
    """Plan and optionally apply safe workspace removal."""
    kwargs = dict(
        config_path=config_path,
        local_dir=local_dir,
        harness_root=harness_root,
        delete_checkouts=delete_checkouts,
        delete_adapter=delete_adapter,
        clean_local=clean_local,
        default_workspace=default_workspace,
        discard_git_state=discard_git_state,
        allow_open_state=allow_open_state,
        allow_external_adapter=allow_external_adapter,
        sizes=sizes,
    )
    plan = plan_remove(workspace_name, **kwargs)
    if not execute or plan['status'] == 'blocked':
        return _strip_internal(plan)

    cfg_path = Path(plan['config_path'])
    lock_path = cfg_path.with_name(cfg_path.name + '.lock')
    removed: list[dict] = []
    failed: list[dict] = []
    next_actions: list[str] = []

    with file_lock(lock_path):
        # TOCTOU recheck under lock.
        fresh = plan_remove(workspace_name, **kwargs)
        if fresh['status'] == 'blocked':
            return _strip_internal(fresh)

        internal = fresh['_internal']
        harness_primary = Path(fresh['harness_primary'])

        # Step 1: Verify no active harness command holds a checkout lock, then destroy runtimes.
        if delete_checkouts:
            try:
                with ExitStack() as stack:
                    for item in fresh['actions']['checkouts']:
                        if item.get('common_dir'):
                            stack.enter_context(command_guard(
                                Path(item['primary_checkout']),
                                exclusive=True,
                                namespace=item.get('namespace') or workspace_name,
                                common_dir=Path(item['common_dir']),
                            ))
                    # Destroy declared runtimes while checkouts are still intact.
                    for rt in internal['runtime_exec']:
                        res = _destroy_runtime_entry(rt)
                        removed.append({'kind': 'runtime', **res})
            except (RuntimeError, WorkspaceRemoveError) as error:
                failed.append({'kind': 'runtime', 'path': workspace_name, 'error': str(error)})
                return _finalize_apply(fresh, removed, failed, [
                    'Resolve the runtime/lock error above, then rerun the same `workspace remove` command.'
                ])

            # Step 2: Remove pool worktrees first, then primary checkout (locks already released).
            for item in fresh['actions']['checkouts']:
                for wt in item.get('pool_worktrees', []):
                    wt_path = Path(wt)
                    if wt_path.exists() or local_space._is_link(wt_path):
                        try:
                            local_space.remove(wt_path)
                            removed.append({'kind': 'worktree', 'path': str(wt_path)})
                        except OSError as error:
                            failed.append({'kind': 'worktree', 'path': str(wt_path), 'error': str(error)})
                primary_path = Path(item['primary_checkout'])
                if not failed and (primary_path.exists() or local_space._is_link(primary_path)):
                    try:
                        local_space.remove(primary_path)
                        removed.append({'kind': 'checkout', 'path': str(primary_path)})
                    except OSError as error:
                        failed.append({'kind': 'checkout', 'path': str(primary_path), 'error': str(error)})

            if failed:
                # Preserve targets.toml so the user can close locking processes and retry idempotently.
                return _finalize_apply(fresh, removed, failed, [
                    'Close any processes holding these files and rerun the same `workspace remove` command; targets.toml was preserved for safe retry.'
                ])

        # Step 3: Atomically update targets.toml.
        original_text = cfg_path.read_text(encoding='utf-8')
        updated_text = remove_workspace_from_toml(original_text, workspace_name, new_default=default_workspace)
        write_text_atomic(cfg_path, updated_text)
        removed.append({'kind': 'binding', 'path': str(cfg_path), 'workspace': workspace_name})

        # Step 4: Prune exclusively owned paths from `.claude/settings.local.json`.
        pruned = prune_claude_directories(
            harness_primary,
            internal['ws_claude_candidates'],
            internal['keep_claude_dirs'],
        )
        for entry in pruned:
            removed.append({'kind': 'claude-permission', 'path': entry})

        # Step 5: Remove `.local/<ws>.code-workspace` if present.
        editor_item = fresh['actions'].get('editor_workspace')
        if editor_item:
            epath = Path(editor_item['path'])
            if epath.exists() or local_space._is_link(epath):
                try:
                    local_space.remove(epath)
                    removed.append({'kind': 'editor-workspace', 'path': str(epath)})
                except OSError as error:
                    failed.append({'kind': 'editor-workspace', 'path': str(epath), 'error': str(error)})

        # Step 6: Optional `--clean-local` for finished task spaces & closed boards.
        for item in fresh['actions'].get('local_cleanup', []):
            lpath = Path(item['path'])
            if lpath.exists() or local_space._is_link(lpath):
                try:
                    local_space.remove(lpath)
                    removed.append({'kind': f"local-{item['category']}", 'path': str(lpath)})
                except OSError as error:
                    failed.append({'kind': f"local-{item['category']}", 'path': str(lpath), 'error': str(error)})

        # Step 7: Optional `--delete-adapter`.
        adapter_item = fresh['actions'].get('adapter')
        if delete_adapter and adapter_item:
            apath = Path(adapter_item['path'])
            if apath.exists() or local_space._is_link(apath):
                try:
                    local_space.remove(apath)
                    removed.append({'kind': 'adapter', 'path': str(apath), 'storage_mode': adapter_item['storage_mode']})
                    if adapter_item['storage_mode'] == 'collection-git':
                        collection_root = Path(internal['collection_root'])
                        rel = apath.relative_to(collection_root).as_posix()
                        next_actions.append(
                            f'Adapter removed inside collection repo {collection_root}: commit/push that removal there to retire it remotely, '
                            f'or run `git -C "{collection_root}" checkout -- "{rel}"` to restore.'
                        )
                except OSError as error:
                    failed.append({'kind': 'adapter', 'path': str(apath), 'error': str(error)})

        return _finalize_apply(fresh, removed, failed, next_actions)


def _finalize_apply(plan: dict, removed: list[dict], failed: list[dict], next_actions: list[str]) -> dict:
    output = _strip_internal(plan)
    output['status'] = 'incomplete' if failed else 'applied'
    output['removed'] = removed
    output['failed'] = failed
    if next_actions:
        output['next_action'] = ' '.join(next_actions)
    return output


# --- Human rendering & CLI ------------------------------------------------------------

def render(output: dict) -> str:
    verb = {
        'planned': 'Would remove',
        'blocked': 'Blocked removal of',
        'applied': 'Removed',
        'incomplete': 'Partially removed',
    }[output['status']]
    total = f" ({local_space.human(output['total_bytes'])})" if output.get('total_bytes') is not None else ''
    lines = [f"{verb} workspace `{output['workspace']}`{total}"]

    scope = output['scope']
    active_scopes = [k for k in ('unbind', 'delete_checkouts', 'delete_adapter', 'clean_local') if scope.get(k)]
    lines.append(f"  scope: {', '.join(active_scopes)}")

    default_info = output['default_workspace']
    if default_info['before'] != default_info['after']:
        after_label = default_info['after'] or '(unset)'
        lines.append(f"  default_workspace: {default_info['before']} -> {after_label}")

    actions = output['actions']
    lines.append(f"  targets.toml: remove `[workspaces.{output['workspace']}]` from {actions['targets_toml']}")
    if actions['claude_prune']:
        lines.append(f"  .claude/settings.local.json: prune {len(actions['claude_prune'])} directory entry(ies)")
        for path in actions['claude_prune']:
            lines.append(f"    - {path}")
    if actions['editor_workspace']:
        lines.append(f"  editor workspace: {actions['editor_workspace']['path']}")
    if actions['runtimes']:
        lines.append(f"  runtimes to destroy: {len(actions['runtimes'])}")
        for rt in actions['runtimes']:
            lines.append(f"    - {rt['instance']} @ {rt['checkout']} ({rt['status']})")
    if actions['checkouts']:
        lines.append(f"  checkouts to delete: {len(actions['checkouts'])}")
        for item in actions['checkouts']:
            size = f" ({local_space.human(item['bytes'])})" if item.get('bytes') is not None else ''
            extra = f" + {len(item['pool_worktrees'])} pool worktree(s)" if item.get('pool_worktrees') else ''
            lines.append(f"    - [{item['member']}] {item['primary_checkout']}{extra}{size}")
    if actions['adapter']:
        size = f" ({local_space.human(actions['adapter']['bytes'])})" if actions['adapter'].get('bytes') is not None else ''
        lines.append(f"  adapter to delete: {actions['adapter']['path']} [{actions['adapter']['storage_mode']}]{size}")
    if actions['local_cleanup']:
        lines.append(f"  .local cleanup: {len(actions['local_cleanup'])} finished entry(ies)")
        for item in actions['local_cleanup']:
            size = f" ({local_space.human(item['bytes'])})" if item.get('bytes') is not None else ''
            lines.append(f"    - [{item['category']}] {item['path']}{size}")

    for warning in output.get('warnings', []):
        lines.append(f"  ! warning: {warning}")

    if output.get('blockers'):
        lines.append(f"Blockers ({len(output['blockers'])}):")
        for b in output['blockers']:
            kind = 'HARD' if b.get('hard') else f"override: {b['override_flag']}"
            lines.append(f"  x [{b['code']}] ({kind}) {b['message']}")
            if b.get('recovery'):
                lines.append(f"      -> {b['recovery']}")

    for failure in output.get('failed', []):
        lines.append(f"  ! failed [{failure['kind']}] {failure['path']}: {failure['error']}")

    if output['status'] == 'planned':
        lines.append('Nothing was removed; rerun with --apply to perform these actions.')
    elif output['status'] == 'blocked':
        lines.append('Nothing was removed; resolve the blockers above before retrying.')
    if output.get('next_action'):
        lines.append(f"Next: {output['next_action']}")
    return '\n'.join(lines)


def add_arguments(work_subparsers) -> None:
    p = work_subparsers.add_parser(
        'remove',
        help='unbind or remove a managed workspace (dry-run unless --apply)',
    )
    p.add_argument('workspace', help='explicit workspace id from .local/targets.toml')
    p.add_argument('--apply', action='store_true', help='execute the planned removal (default is dry-run)')
    p.add_argument('--all', action='store_true', dest='remove_all',
                   help='shorthand for --delete-checkouts --delete-adapter --clean-local (still dry-run without --apply)')
    p.add_argument('--delete-checkouts', action='store_true',
                   help='destroy declared runtimes and delete local member checkouts and pool worktrees')
    p.add_argument('--delete-adapter', action='store_true',
                   help='delete the workspace adapter directory')
    p.add_argument('--clean-local', action='store_true',
                   help='remove finished .local/tasks and closed .local/boards for this workspace')
    p.add_argument('--default-workspace', dest='default_workspace',
                   help='explicitly set a new default_workspace when removing the current default')
    p.add_argument('--discard-git-state', action='store_true',
                   help='allow deleting checkouts/adapters with dirty files, stashes, unpushed commits, or active leases')
    p.add_argument('--allow-open-state', action='store_true',
                   help='allow removing a workspace that still has open boards or open delivery queues')
    p.add_argument('--allow-external-adapter', action='store_true',
                   help='allow --delete-adapter for an adapter outside .harness-adapter/')
    p.add_argument('--json', action='store_true', help='emit machine-readable JSON output')
    p.add_argument('--no-size', action='store_true', help='skip directory size calculation')


def run(args) -> int:
    delete_checkouts = bool(args.delete_checkouts or args.remove_all)
    delete_adapter = bool(args.delete_adapter or args.remove_all)
    clean_local = bool(args.clean_local or args.remove_all)
    output = remove_workspace(
        args.workspace,
        execute=args.apply,
        delete_checkouts=delete_checkouts,
        delete_adapter=delete_adapter,
        clean_local=clean_local,
        default_workspace=args.default_workspace,
        discard_git_state=args.discard_git_state,
        allow_open_state=args.allow_open_state,
        allow_external_adapter=args.allow_external_adapter,
        sizes=not args.no_size,
    )
    print(json.dumps(output, indent=2, ensure_ascii=False) if args.json else render(output))
    if output['status'] == 'blocked':
        return 2
    if output['status'] == 'incomplete':
        return 1
    return 0
