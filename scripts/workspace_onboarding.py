#!/usr/bin/env python3
"""Workspace onboarding and default-selection helpers (`workspace add` / `workspace default`)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib
from urllib.parse import urlsplit

import agent_adapters
import diagnostics
import hosting
from platform_support import file_lock
from targets_toml import (
    TargetsTomlError,
    dump_manifest_toml,
    set_default_workspace_in_toml,
    targets_lock_path,
    upsert_workspace_in_toml,
    write_text_atomic,
)
import workspace as ws_mod

ROOT = Path(__file__).resolve().parents[1]

RECOGNIZED_CHECKS = ('check', 'test', 'lint', 'typecheck', 'build', 'verify', 'ci', 'doctor')
RECOGNIZED_SERVICES = ('dev', 'preview')
RECOGNIZED_GENERATORS = ('fmt', 'format', 'gen', 'generate')
JUST_RECIPE_RE = re.compile(r'^([a-zA-Z0-9][a-zA-Z0-9_-]*)(?:\s+[^:=\n]*)?:(?!=)')
MAKE_TARGET_RE = re.compile(r'^([a-zA-Z0-9][a-zA-Z0-9_-]*)\s*:(?!=)')
SCP_REMOTE_RE = re.compile(r'^(?:[^/@:\s]+@)?([^/:\s]+):([^\s]+)$')


class WorkspaceOnboardingError(ValueError):
    pass


def _git(path: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', str(path), *args], capture_output=True, text=True, timeout=timeout)


def _harness_primary(harness_root: Path | None = None) -> Path:
    base = Path(harness_root or ROOT).expanduser().resolve(strict=False)
    if (base / '.git').exists():
        try:
            return ws_mod.primary_checkout(base)
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return base


def _resolve_targets_path(config_path: Path | None = None, harness_root: Path | None = None) -> Path:
    if config_path is not None:
        return Path(config_path).expanduser().resolve(strict=False)
    if os.environ.get('GEWUYOU_TARGETS_FILE'):
        return Path(os.environ['GEWUYOU_TARGETS_FILE']).expanduser().resolve(strict=False)
    return (_harness_primary(harness_root) / '.local/targets.toml').resolve(strict=False)


def _sanitize_id(value: str, fallback: str = 'app') -> str:
    cleaned = re.sub(r'[^a-z0-9_-]+', '-', value.lower()).strip('-_')
    if cleaned and ws_mod.ID.fullmatch(cleaned):
        return cleaned
    return fallback


def is_remote_url(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    if '://' in value:
        scheme = urlsplit(value).scheme.lower()
        return scheme in {'http', 'https', 'ssh', 'git', 'file'}
    # Avoid misclassifying Windows drive letters (e.g. C:\foo or C:/foo) as SCP remotes.
    if len(value) >= 2 and value[1] == ':' and value[0].isalpha():
        return False
    if Path(value).expanduser().exists():
        return False
    return bool(SCP_REMOTE_RE.fullmatch(value))


def _validate_credential_free_remote(url: str) -> str:
    if '://' in url:
        parsed = urlsplit(url)
        if parsed.scheme in {'http', 'https'} and (parsed.username or parsed.password):
            raise WorkspaceOnboardingError('Use a credential-free HTTPS/SSH repository URL')
        if parsed.password or parsed.query or parsed.fragment:
            raise WorkspaceOnboardingError('Use a credential-free HTTPS/SSH repository URL')
    return url


def _repo_slug_name(target: str) -> str:
    cleaned = target.rstrip('/').removesuffix('.git')
    if '://' in cleaned:
        tail = urlsplit(cleaned).path.rstrip('/').rsplit('/', 1)[-1]
    elif SCP_REMOTE_RE.fullmatch(cleaned):
        tail = cleaned.rsplit(':', 1)[-1].rstrip('/').rsplit('/', 1)[-1]
    else:
        tail = Path(cleaned).expanduser().resolve(strict=False).name
    return tail or 'repo'


def parse_repo_specs(specs: list[str], explicit_member: str | None = None) -> list[tuple[str, str]]:
    if not specs:
        raise WorkspaceOnboardingError('at least one --repo <path-or-url> is required')
    if explicit_member and len(specs) > 1:
        raise WorkspaceOnboardingError('--member can only be used with a single --repo; use --repo <member>=<path-or-url> for multiple repos')
    if explicit_member:
        ws_mod.identifier(explicit_member)

    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in specs:
        member_name = None
        location = raw
        if '=' in raw and not is_remote_url(raw.split('=', 1)[0]):
            prefix, rest = raw.split('=', 1)
            if prefix and rest and ws_mod.ID.fullmatch(prefix) and not Path(raw).expanduser().exists():
                member_name = prefix
                location = rest
        if member_name is None:
            member_name = explicit_member or _sanitize_id(_repo_slug_name(location))
        ws_mod.identifier(member_name)
        if member_name in seen:
            raise WorkspaceOnboardingError(f'duplicate member name: {member_name}')
        seen.add(member_name)
        parsed.append((member_name, location))
    return parsed


def _check_primary_local_repo(path: Path) -> Path:
    root = ws_mod.resolve_project(path)
    common_res = _git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir')
    if common_res.returncode == 0 and common_res.stdout.strip():
        common = Path(common_res.stdout.strip()).resolve(strict=False)
        if common.name == '.git' and common.parent != root:
            raise WorkspaceOnboardingError(
                f'{root} is a linked worktree; pass its primary checkout instead: {common.parent}'
            )
    return root


def _detect_base_branch(root: Path, explicit: str | None = None) -> str | None:
    if explicit:
        if subprocess.run(['git', 'check-ref-format', 'refs/heads/' + explicit],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            raise WorkspaceOnboardingError(f'invalid --base-branch: {explicit}')
        return explicit
    sym = _git(root, 'symbolic-ref', '--quiet', '--short', 'refs/remotes/origin/HEAD')
    if sym.returncode == 0 and sym.stdout.strip().startswith('origin/'):
        return sym.stdout.strip().removeprefix('origin/')
    cur = _git(root, 'branch', '--show-current')
    current = cur.stdout.strip() if cur.returncode == 0 else ''
    if current in {'main', 'master', 'dev', 'develop', 'test'}:
        return current
    for candidate in ('main', 'master'):
        if _git(root, 'show-ref', '--verify', '--quiet', f'refs/heads/{candidate}').returncode == 0:
            return candidate
    return current or None


def _cap_id(member: str, name: str, multi_member: bool) -> str:
    raw = f'{member}-{name}' if multi_member else name
    return _sanitize_id(raw, fallback='check')


def _cap_effect(name: str) -> str:
    if name in RECOGNIZED_SERVICES:
        return 'service'
    if name in RECOGNIZED_GENERATORS:
        return 'generate'
    return 'check'


def detect_capabilities(root: Path, member_name: str, *, multi_member: bool = False) -> dict[str, dict]:
    """Read-only inspection of common repository entrypoints (never executes repo code)."""
    caps: dict[str, dict] = {}
    covered_actions: set[str] = set()

    def register(action_name: str, argv: list[str], effect: str | None = None) -> None:
        cid = _cap_id(member_name, action_name, multi_member)
        if cid in caps:
            return
        caps[cid] = {
            'member': member_name,
            'argv': argv,
            'effect': effect or _cap_effect(action_name),
        }
        covered_actions.add(action_name)

    recognized = set(RECOGNIZED_CHECKS) | set(RECOGNIZED_SERVICES) | set(RECOGNIZED_GENERATORS)

    # 1. Justfile / justfile / .justfile
    for name in ('justfile', 'Justfile', '.justfile'):
        just_path = root / name
        if just_path.is_file():
            try:
                for line in just_path.read_text(encoding='utf-8', errors='ignore').splitlines():
                    match = JUST_RECIPE_RE.match(line)
                    if match:
                        recipe = match.group(1)
                        if recipe in recognized:
                            register(recipe, ['just', recipe])
            except OSError:
                pass
            break

    # 2. package.json
    pkg_path = root / 'package.json'
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding='utf-8'))
            scripts = pkg.get('scripts') if isinstance(pkg, dict) else None
            if isinstance(scripts, dict):
                if (root / 'bun.lock').is_file() or (root / 'bun.lockb').is_file():
                    pm = ['bun', 'run']
                elif (root / 'pnpm-lock.yaml').is_file():
                    pm = ['pnpm', 'run']
                elif (root / 'yarn.lock').is_file():
                    pm = ['yarn']
                else:
                    pm = ['npm', 'run']
                for script in RECOGNIZED_CHECKS:
                    if script in scripts and script not in covered_actions:
                        register(script, [*pm, script], 'check')
        except (OSError, ValueError):
            pass

    # 3. pyproject.toml & scripts/check.py
    pyproj_path = root / 'pyproject.toml'
    if pyproj_path.is_file():
        try:
            pyproj = tomllib.loads(pyproj_path.read_text(encoding='utf-8'))
        except (OSError, tomllib.TOMLDecodeError):
            pyproj = {}
        tools = pyproj.get('tool') if isinstance(pyproj, dict) else {}
        tools = tools if isinstance(tools, dict) else {}
        project = pyproj.get('project') if isinstance(pyproj, dict) else {}
        project = project if isinstance(project, dict) else {}
        deps_blob = json.dumps(project, ensure_ascii=False).lower()
        if (root / 'uv.lock').is_file():
            py_runner = ['uv', 'run']
        elif (root / 'poetry.lock').is_file():
            py_runner = ['poetry', 'run']
        else:
            py_runner = None
        if ('pytest' in tools or 'pytest' in deps_blob) and 'test' not in covered_actions:
            argv = [*py_runner, 'pytest'] if py_runner else ['python3', '-m', 'pytest']
            register('test', argv, 'check')
        if ('ruff' in tools or 'ruff' in deps_blob) and 'lint' not in covered_actions:
            argv = [*py_runner, 'ruff', 'check', '.'] if py_runner else ['ruff', 'check', '.']
            register('lint', argv, 'check')

    if (root / 'scripts/check.py').is_file() and 'check' not in covered_actions:
        register('check', ['python3', 'scripts/check.py'], 'check')

    # 4. Fallbacks: Makefile, Cargo.toml, go.mod, composer.json
    if not covered_actions:
        for name in ('Makefile', 'GNUmakefile'):
            mk_path = root / name
            if mk_path.is_file():
                try:
                    for line in mk_path.read_text(encoding='utf-8', errors='ignore').splitlines():
                        match = MAKE_TARGET_RE.match(line)
                        if match and match.group(1) in RECOGNIZED_CHECKS:
                            register(match.group(1), ['make', match.group(1)], 'check')
                except OSError:
                    pass
                break

    if (root / 'Cargo.toml').is_file() and 'test' not in covered_actions:
        register('test', ['cargo', 'test'], 'check')

    if (root / 'go.mod').is_file() and 'test' not in covered_actions:
        register('test', ['go', 'test', './...'], 'check')

    composer_path = root / 'composer.json'
    if composer_path.is_file():
        try:
            comp = json.loads(composer_path.read_text(encoding='utf-8'))
            scripts = comp.get('scripts') if isinstance(comp, dict) else None
            if isinstance(scripts, dict):
                for script in ('check', 'test', 'lint', 'analyse'):
                    if script in scripts and script not in covered_actions:
                        register(script, ['composer', 'run-script', script], 'check')
        except (OSError, ValueError):
            pass

    return caps


def inspect_hosting_from_remote(
    remote: str | None,
    *,
    provider: str | None = None,
    api_url: str | None = None,
    merge_method: str | None = None,
    root: Path | None = None,
) -> tuple[dict | None, list[str]]:
    """Infer or validate hosting settings from a credential-free remote URL without network calls."""
    warnings: list[str] = []
    if not remote:
        if provider or api_url or merge_method:
            raise WorkspaceOnboardingError('hosting flags require an origin remote URL')
        return None, warnings
    _validate_credential_free_remote(remote)

    try:
        host, _ = hosting.remote_identity(remote)
    except hosting.Blocked as error:
        if provider or api_url or merge_method:
            raise WorkspaceOnboardingError(str(error)) from error
        warnings.append(f'origin remote is not a standard hosting URL ({error}); hosting omitted')
        return None, warnings

    detected = next((name for name, cls in hosting.PROVIDERS.items() if host in cls.public_hosts), None)
    selected = provider or detected
    if not selected:
        if api_url or merge_method:
            raise WorkspaceOnboardingError('specify --provider when setting --api-url or --merge-method for a self-hosted origin')
        warnings.append(
            f'unknown hosting server {host!r}; hosting omitted (pass --provider gitea|github|gitlab to configure remote PR/CI tooling)'
        )
        return None, warnings

    spec: dict[str, str] = {'provider': selected}
    if api_url:
        spec['api_url'] = api_url
    if merge_method:
        spec['merge_method'] = merge_method
    ws_mod.validate_hosting(spec)

    if root is not None:
        try:
            hosting.configuration(root, provider=selected, api_url=api_url, merge_method=merge_method, settings={})
        except hosting.Blocked as error:
            raise WorkspaceOnboardingError(str(error)) from error
    return spec, warnings


def inspect_local_repo(
    root: Path,
    member_name: str,
    *,
    role: str | None = None,
    multi_member: bool = False,
    provider: str | None = None,
    api_url: str | None = None,
    merge_method: str | None = None,
    base_branch: str | None = None,
) -> dict:
    origin_res = _git(root, 'config', '--get', 'remote.origin.url')
    origin = origin_res.stdout.strip() if origin_res.returncode == 0 and origin_res.stdout.strip() else None
    hosting_spec, warnings = inspect_hosting_from_remote(
        origin, provider=provider, api_url=api_url, merge_method=merge_method, root=root,
    )
    detected_branch = _detect_base_branch(root, explicit=base_branch)
    has_agents = (root / 'AGENTS.md').is_file()
    if not has_agents:
        warnings.append(f'{member_name}: AGENTS.md is absent; workspace doctor will flag INSTRUCTIONS_MISSING')
    capabilities = detect_capabilities(root, member_name, multi_member=multi_member)
    member_spec: dict = {
        'role': role or ('primary repository' if not multi_member else f'{member_name} repository'),
        'required_files': ['AGENTS.md'] if has_agents else [],
    }
    if origin:
        member_spec['repository'] = origin
    if hosting_spec:
        member_spec['hosting'] = hosting_spec
    return {
        'member': member_name,
        'path': root,
        'origin': origin,
        'base_branch': detected_branch,
        'member_spec': member_spec,
        'capabilities': capabilities,
        'warnings': warnings,
    }


def _render_adapter_readme(workspace_name: str, manifest: dict) -> str:
    lines = [
        f'# {workspace_name} workspace adapter',
        '',
        'This adapter maps repository topology and public entrypoints for the',
        f'`{workspace_name}` workspace. Each member repository remains the sole',
        'authority for its `AGENTS.md`, source code, tests, contracts, and release rules.',
        '',
        '## Members',
        '',
    ]
    for name, spec in manifest['members'].items():
        repo = spec.get('repository')
        hosting_provider = (spec.get('hosting') or {}).get('provider')
        details = [spec['role']]
        if hosting_provider:
            details.append(f'hosting: {hosting_provider}')
        if repo:
            details.append(f'remote: `{repo}`')
        lines.append(f'- `{name}`: {" · ".join(details)}')
    caps = manifest.get('capabilities') or {}
    if caps:
        lines += ['', '## Detected capabilities', '']
        for name, spec in caps.items():
            cmd = ' '.join(spec['argv'])
            lines.append(f'- `{name}` (`{spec["member"]}`, `{spec["effect"]}`): `{cmd}`')
    lines += [
        '',
        '## Policy references',
        '',
        '- Read each member repository\'s `AGENTS.md` (including nested instructions) before editing.',
        '- Edit `workspace.toml` directly to refine capabilities, `worktree.shared_links`, or `worktree.runtime`.',
        '',
    ]
    return '\n'.join(lines)


def _format_adapter_target_path(adapter_dir: Path, cfg_path: Path, harness_primary: Path) -> str:
    collection_root = (harness_primary / '.harness-adapter').resolve(strict=False)
    resolved_adapter = adapter_dir.resolve(strict=False)
    if (resolved_adapter == collection_root or collection_root in resolved_adapter.parents) and cfg_path.parent.resolve(strict=False) == (harness_primary / '.local').resolve(strict=False):
        rel = os.path.relpath(resolved_adapter, cfg_path.parent).replace('\\', '/')
        return rel
    return resolved_adapter.as_posix()


# --- `workspace default` --------------------------------------------------------------

def workspace_default(
    workspace_name: str | None = None,
    *,
    clear: bool = False,
    config_path: Path | None = None,
    harness_root: Path | None = None,
) -> dict:
    if workspace_name and clear:
        raise WorkspaceOnboardingError('pass either a workspace name or --clear, not both')
    cfg_path = _resolve_targets_path(config_path, harness_root)

    if workspace_name is None and not clear:
        if not cfg_path.is_file():
            return {
                'schema': 1,
                'status': 'ok',
                'default_workspace': None,
                'env_override': os.environ.get('GEWUYOU_WORKSPACE') or None,
                'workspaces': [],
                'targets_toml': str(cfg_path),
                'exists': False,
            }
        _, data = ws_mod.local_config(cfg_path, allow_empty=True)
        return {
            'schema': 1,
            'status': 'ok',
            'default_workspace': data.get('default_workspace'),
            'env_override': os.environ.get('GEWUYOU_WORKSPACE') or None,
            'workspaces': sorted(data['workspaces']),
            'targets_toml': str(cfg_path),
            'exists': True,
        }

    if workspace_name is not None:
        ws_mod.identifier(workspace_name)

    if not cfg_path.is_file():
        raise WorkspaceOnboardingError(f'missing targets configuration: {cfg_path}')

    with file_lock(targets_lock_path(cfg_path)):
        text = cfg_path.read_text(encoding='utf-8')
        parsed = tomllib.loads(text) if text.strip() else {}
        previous = parsed.get('default_workspace')
        try:
            updated = set_default_workspace_in_toml(text, None if clear else workspace_name)
        except TargetsTomlError as error:
            raise WorkspaceOnboardingError(str(error)) from error
        write_text_atomic(cfg_path, updated)

    return {
        'schema': 1,
        'status': 'cleared' if clear else 'updated',
        'previous': previous,
        'default_workspace': None if clear else workspace_name,
        'env_override': os.environ.get('GEWUYOU_WORKSPACE') or None,
        'targets_toml': str(cfg_path),
    }


def render_default(report: dict) -> str:
    if report['status'] == 'ok':
        current = report['default_workspace'] or '(none)'
        lines = [f"Default workspace: {current}"]
        if report.get('env_override'):
            lines.append(f"Env override (GEWUYOU_WORKSPACE): {report['env_override']}")
        if report.get('workspaces'):
            lines.append('Configured workspaces: ' + ', '.join(report['workspaces']))
        else:
            lines.append('Configured workspaces: (none)')
        return '\n'.join(lines)
    if report['status'] == 'cleared':
        return f"Cleared default_workspace (was: {report['previous'] or '(none)'}) in {report['targets_toml']}"
    return (
        f"Set default_workspace = {report['default_workspace']} "
        f"(was: {report['previous'] or '(none)'}) in {report['targets_toml']}"
    )


# --- `workspace add` ------------------------------------------------------------------

def workspace_add(
    workspace_name: str,
    repos: list[str],
    *,
    member: str | None = None,
    role: str | None = None,
    clone_dir: Path | None = None,
    provider: str | None = None,
    api_url: str | None = None,
    merge_method: str | None = None,
    base_branch: str | None = None,
    adapter_dir: Path | None = None,
    use_existing_adapter: bool = False,
    set_default: bool = False,
    claude_setup: bool = True,
    dry_run: bool = False,
    config_path: Path | None = None,
    harness_root: Path | None = None,
) -> dict:
    ws_mod.identifier(workspace_name)
    harness_primary = _harness_primary(harness_root)
    cfg_path = _resolve_targets_path(config_path, harness_primary)

    existing_targets_text = cfg_path.read_text(encoding='utf-8') if cfg_path.is_file() else ''
    existing_targets = tomllib.loads(existing_targets_text) if existing_targets_text.strip() else {}
    existing_workspaces = existing_targets.get('workspaces') if isinstance(existing_targets.get('workspaces'), dict) else {}
    if workspace_name in existing_workspaces:
        raise WorkspaceOnboardingError(f'workspace {workspace_name!r} already exists in {cfg_path}')

    resolved_adapter = (
        Path(adapter_dir).expanduser().resolve(strict=False)
        if adapter_dir is not None
        else (harness_primary / '.harness-adapter' / workspace_name).resolve(strict=False)
    )
    manifest_path = resolved_adapter / 'workspace.toml'
    if use_existing_adapter:
        if not manifest_path.is_file():
            raise WorkspaceOnboardingError(f'--use-existing-adapter requires an existing manifest at {manifest_path}')
        existing_manifest = ws_mod.validate_manifest(resolved_adapter)
        if existing_manifest['workspace']['id'] != workspace_name:
            raise WorkspaceOnboardingError(
                f"existing adapter workspace.id {existing_manifest['workspace']['id']!r} does not match {workspace_name!r}"
            )
    else:
        if manifest_path.exists():
            raise WorkspaceOnboardingError(
                f'adapter manifest already exists at {manifest_path}; pass --use-existing-adapter or choose another workspace id'
            )

    repo_specs = parse_repo_specs(repos, explicit_member=member)
    multi_member = len(repo_specs) > 1
    clone_base = Path(clone_dir).expanduser().resolve(strict=False) if clone_dir is not None else harness_primary.parent

    # Phase 1: Validate all targets before any clone or file write.
    planned_repos: list[dict] = []
    seen_paths: set[Path] = set()
    for member_name, location in repo_specs:
        if is_remote_url(location):
            url = _validate_credential_free_remote(location)
            dest = (clone_base / _repo_slug_name(url)).resolve(strict=False)
            if dest.exists():
                raise WorkspaceOnboardingError(
                    f'clone destination already exists: {dest}; pass that local path directly or choose --clone-dir'
                )
            if dest in seen_paths:
                raise WorkspaceOnboardingError(f'duplicate clone destination: {dest}')
            seen_paths.add(dest)
            planned_repos.append({'member': member_name, 'remote': url, 'path': dest, 'clone': True})
        else:
            local_root = _check_primary_local_repo(Path(location))
            if local_root in seen_paths:
                raise WorkspaceOnboardingError(f'duplicate member checkout: {local_root}')
            if local_root == resolved_adapter or local_root in resolved_adapter.parents or resolved_adapter in local_root.parents:
                raise WorkspaceOnboardingError('member checkout overlaps adapter directory')
            seen_paths.add(local_root)
            planned_repos.append({'member': member_name, 'remote': None, 'path': local_root, 'clone': False})

    # Phase 2: Inspect repositories (or preview remote URLs during --dry-run).
    warnings: list[str] = []
    inspected: list[dict] = []
    cloned: list[dict] = []

    if not dry_run:
        for item in planned_repos:
            if item['clone']:
                item['path'].parent.mkdir(parents=True, exist_ok=True)
                proc = subprocess.run(
                    ['git', 'clone', item['remote'], str(item['path'])],
                    capture_output=True, text=True, timeout=300,
                )
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout).strip()[-400:]
                    raise WorkspaceOnboardingError(f"git clone failed for {item['remote']}: {detail}")
                cloned.append({'member': item['member'], 'remote': item['remote'], 'path': str(item['path'])})

    for item in planned_repos:
        if dry_run and item['clone']:
            hosting_spec, h_warn = inspect_hosting_from_remote(
                item['remote'], provider=provider, api_url=api_url, merge_method=merge_method, root=None,
            )
            warnings.extend(h_warn)
            member_spec: dict = {
                'role': role or ('primary repository' if not multi_member else f"{item['member']} repository"),
                'required_files': [],
                'repository': item['remote'],
            }
            if hosting_spec:
                member_spec['hosting'] = hosting_spec
            inspected.append({
                'member': item['member'],
                'path': item['path'],
                'origin': item['remote'],
                'base_branch': base_branch or 'deferred_until_clone',
                'member_spec': member_spec,
                'capabilities': {},
                'warnings': ['capabilities and default_base_branch will be inspected after cloning'],
            })
            warnings.append(f"{item['member']}: capabilities and default_base_branch will be detected after cloning")
        else:
            info = inspect_local_repo(
                item['path'],
                item['member'],
                role=role,
                multi_member=multi_member,
                provider=provider,
                api_url=api_url,
                merge_method=merge_method,
                base_branch=base_branch,
            )
            inspected.append(info)
            warnings.extend(info['warnings'])

    # Phase 3: Assemble manifest & targets.toml entry.
    if use_existing_adapter:
        manifest = ws_mod.validate_manifest(resolved_adapter)
        declared_members = set(manifest['members'])
        provided_members = {item['member'] for item in inspected}
        if declared_members != provided_members:
            raise WorkspaceOnboardingError(
                f'--use-existing-adapter member mismatch: manifest declares {sorted(declared_members)}, got {sorted(provided_members)}'
            )
        manifest_toml = manifest_path.read_text(encoding='utf-8')
        readme_text = None
    else:
        default_member = inspected[0]['member']
        detected_branches = [
            item['base_branch'] for item in inspected
            if item['base_branch'] and item['base_branch'] != 'deferred_until_clone'
        ]
        chosen_base = base_branch or (detected_branches[0] if detected_branches else None)
        ws_header: dict = {
            'id': workspace_name,
            'schema': 1,
            'default_member': default_member,
            'marker_prefix': workspace_name,
        }
        if chosen_base:
            ws_header['default_base_branch'] = chosen_base
        members_table = {item['member']: item['member_spec'] for item in inspected}
        capabilities_table: dict = {}
        for item in inspected:
            capabilities_table.update(item['capabilities'])
        manifest = {'workspace': ws_header, 'members': members_table}
        if capabilities_table:
            manifest['capabilities'] = capabilities_table
        manifest_toml = dump_manifest_toml(manifest)
        readme_text = _render_adapter_readme(workspace_name, manifest)

    target_spec: dict = {
        'adapter': _format_adapter_target_path(resolved_adapter, cfg_path, harness_primary),
        'default_member': manifest['workspace'].get('default_member') or inspected[0]['member'],
        'members': {
            item['member']: {'path': item['path'].resolve(strict=False).as_posix()}
            for item in inspected
        },
    }

    if dry_run:
        return {
            'schema': 1,
            'status': 'planned',
            'workspace': workspace_name,
            'adapter': str(resolved_adapter),
            'use_existing_adapter': use_existing_adapter,
            'targets_toml': str(cfg_path),
            'set_default': set_default,
            'claude_setup': claude_setup,
            'clones': [
                {'member': item['member'], 'remote': item['remote'], 'path': str(item['path'])}
                for item in planned_repos if item['clone']
            ],
            'members': [
                {
                    'name': item['member'],
                    'path': str(item['path']),
                    'origin': item['origin'],
                    'base_branch': item['base_branch'],
                    'hosting': item['member_spec'].get('hosting'),
                }
                for item in inspected
            ],
            'capabilities': sorted((manifest.get('capabilities') or {}).keys()),
            'manifest_toml': manifest_toml,
            'warnings': warnings,
        }

    # Phase 4: Write adapter, validate manifest, update targets.toml, sync Claude, run doctor.
    if not use_existing_adapter:
        resolved_adapter.mkdir(parents=True, exist_ok=True)
        write_text_atomic(manifest_path, manifest_toml)
        readme_path = resolved_adapter / 'README.md'
        if not readme_path.exists() and readme_text is not None:
            write_text_atomic(readme_path, readme_text)
        ws_mod.validate_manifest(resolved_adapter)

    with file_lock(targets_lock_path(cfg_path)):
        current_text = cfg_path.read_text(encoding='utf-8') if cfg_path.is_file() else ''
        updated_toml = upsert_workspace_in_toml(
            current_text, workspace_name, target_spec, set_default=set_default, replace=False,
        )
        write_text_atomic(cfg_path, updated_toml)

    claude_result = None
    if claude_setup:
        old_env = os.environ.get('GEWUYOU_TARGETS_FILE')
        os.environ['GEWUYOU_TARGETS_FILE'] = str(cfg_path)
        try:
            settings_path, _ = agent_adapters.setup(harness_primary, 'claude')
            claude_result = {'status': 'updated', 'path': settings_path.as_posix()}
        finally:
            if old_env is None:
                os.environ.pop('GEWUYOU_TARGETS_FILE', None)
            else:
                os.environ['GEWUYOU_TARGETS_FILE'] = old_env

    ws = ws_mod.load_workspace(workspace_name, config_path=cfg_path)
    doctor_report = diagnostics.diagnose(ws)

    return {
        'schema': 1,
        'status': 'added',
        'workspace': workspace_name,
        'adapter': str(resolved_adapter),
        'use_existing_adapter': use_existing_adapter,
        'targets_toml': str(cfg_path),
        'set_default': set_default,
        'cloned': cloned,
        'members': [
            {
                'name': item['member'],
                'path': str(item['path']),
                'origin': item['origin'],
                'base_branch': item['base_branch'],
                'hosting': item['member_spec'].get('hosting'),
            }
            for item in inspected
        ],
        'capabilities': sorted((manifest.get('capabilities') or {}).keys()),
        'claude_setup': claude_result,
        'doctor': doctor_report,
        'warnings': warnings,
    }


def render_add(report: dict) -> str:
    verb = 'Would add' if report['status'] == 'planned' else 'Added'
    lines = [f"{verb} workspace `{report['workspace']}`", f"  adapter: {report['adapter']}", f"  targets.toml: {report['targets_toml']}"]
    for member in report.get('members', []):
        hosting_name = (member.get('hosting') or {}).get('provider') or 'none'
        lines.append(
            f"  member `{member['name']}`: {member['path']} "
            f"(base={member.get('base_branch') or '-'}, hosting={hosting_name})"
        )
    if report.get('capabilities'):
        lines.append('  capabilities: ' + ', '.join(report['capabilities']))
    if report.get('set_default'):
        lines.append(f"  default_workspace: {report['workspace']}")
    if isinstance(report.get('claude_setup'), dict):
        lines.append(f"  claude setup: {report['claude_setup']['status']} ({report['claude_setup']['path']})")
    if report.get('doctor'):
        lines.append(f"  doctor: {report['doctor']['status']}")
    for warning in report.get('warnings', []):
        lines.append(f'  ! {warning}')
    if report['status'] == 'planned':
        lines.append('Dry run only; rerun without --dry-run to write files.')
    return '\n'.join(lines)


def add_arguments(work_subparsers) -> None:
    p_def = work_subparsers.add_parser('default', help='query, set, or clear default_workspace in .local/targets.toml')
    p_def.add_argument('workspace', nargs='?', help='workspace id to set as default')
    p_def.add_argument('--clear', action='store_true', help='clear default_workspace')
    p_def.add_argument('--json', action='store_true')

    p_add = work_subparsers.add_parser('add', help='scaffold adapter, bind .local/targets.toml, sync Claude, and run doctor')
    p_add.add_argument('workspace', help='new workspace identifier')
    p_add.add_argument('--repo', action='append', required=True, metavar='[MEMBER=]PATH_OR_URL',
                       help='local primary checkout path or cloneable Git URL (repeatable)')
    p_add.add_argument('--member', help='explicit member name when adding a single --repo')
    p_add.add_argument('--role', help='member role description')
    p_add.add_argument('--clone-dir', type=Path, help='parent directory for cloning remote URLs (default: harness parent)')
    p_add.add_argument('--provider', choices=sorted(hosting.PROVIDERS), help='explicit hosting provider for self-hosted remotes')
    p_add.add_argument('--api-url', help='credential-free hosting API base URL')
    p_add.add_argument('--merge-method', choices=('merge', 'squash', 'rebase'))
    p_add.add_argument('--base-branch', help='override auto-detected default_base_branch')
    p_add.add_argument('--adapter-dir', type=Path, help='custom adapter directory (default: .harness-adapter/<workspace>)')
    p_add.add_argument('--use-existing-adapter', action='store_true', help='bind an already-existing adapter directory')
    p_add.add_argument('--set-default', action='store_true', help='also set default_workspace to this workspace')
    p_add.add_argument('--no-claude-setup', action='store_true', help='skip updating .claude/settings.local.json')
    p_add.add_argument('--dry-run', action='store_true', help='preview without cloning or writing files')
    p_add.add_argument('--json', action='store_true')


def run_default(args) -> int:
    try:
        report = workspace_default(args.workspace, clear=args.clear)
    except (WorkspaceOnboardingError, ValueError, OSError) as error:
        if args.json:
            print(json.dumps({'schema': 1, 'status': 'blocked', 'error': str(error)}, indent=2, ensure_ascii=False))
        else:
            print(f'harness: {error}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_default(report))
    return 0


def run_add(args) -> int:
    try:
        report = workspace_add(
            args.workspace,
            args.repo,
            member=args.member,
            role=args.role,
            clone_dir=args.clone_dir,
            provider=args.provider,
            api_url=args.api_url,
            merge_method=args.merge_method,
            base_branch=args.base_branch,
            adapter_dir=args.adapter_dir,
            use_existing_adapter=args.use_existing_adapter,
            set_default=args.set_default,
            claude_setup=not args.no_claude_setup,
            dry_run=args.dry_run,
        )
    except (WorkspaceOnboardingError, ValueError, OSError) as error:
        if args.json:
            print(json.dumps({'schema': 1, 'status': 'blocked', 'error': str(error)}, indent=2, ensure_ascii=False))
        else:
            print(f'harness: {error}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else render_add(report))
    return 0
