"""Read-only workspace diagnostics. Never execute a declared capability."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

from platform_support import python3_usable
from workspace import contained, head, instruction_context, hosting_context


def git_state(path):
    def read(*args):
        result = subprocess.run(['git', '-C', str(path), *args], text=True,
                                capture_output=True, check=True)
        return result.stdout.strip()
    return {'head': head(path), 'branch': read('branch', '--show-current') or '(detached)',
            'dirty': bool(read('status', '--porcelain'))}


def finding(code, subject, status, message, recovery=''):
    return dict(code=code, subject=subject, status=status, message=message, recovery=recovery)


def claude_setup_finding(root=None):
    """Machine-local Claude settings drift; informational, never blocks the workspace."""
    from agent_adapters import ROOT, SETUP_HINT, local_drift
    root = Path(root or ROOT)
    path = root / '.claude/settings.local.json'
    if not path.is_file():
        return finding('CLAUDE_SETUP_ABSENT', 'claude', 'not_configured',
                       'No machine-local Claude settings in this checkout.',
                       f'For Claude Code sessions started here, run `{SETUP_HINT}`.')
    stale = local_drift(root)
    if stale:
        return finding('CLAUDE_SETUP_STALE', 'claude', 'stale', '; '.join(stale), f'Run `{SETUP_HINT}`.')
    return finding('CLAUDE_SETUP_CURRENT', 'claude', 'ok', path.as_posix())


def local_space_finding(root=None):
    """Soft `.local/` disk-usage warning; informational, never blocks the workspace."""
    try:
        import local_space
        base = local_space.local_root(Path(root)) if root is not None else local_space.local_root()
        warn = local_space.space_warning(base)
    except Exception:
        return None
    if not warn:
        return None
    return finding('LOCAL_SPACE_HIGH', '.local', 'warn', warn['message'], warn['recovery'])


def diagnose(ws, selected=None):
    findings = [finding('WORKSPACE_VALID', ws.name, 'ok',
                        'Local mapping, repository identities and manifest are valid.')]
    for member in ws.members.values():
        if selected and member.name != selected:
            continue
        if not (member.path / 'AGENTS.md').is_file():
            findings.append(finding('INSTRUCTIONS_MISSING', member.name, 'missing',
                                    'Repository AGENTS.md is absent.',
                                    'Locate the repository contribution instructions before editing.'))
        for name, cap in ws.data.get('capabilities', {}).items():
            if cap['member'] != member.name:
                continue
            subject = f'{member.name}:{name}'
            directory = contained(member.path, cap.get('cwd', '.'))
            if not directory.is_dir():
                findings.append(finding('CWD_MISSING', subject, 'missing', str(directory),
                                        'Repair the capability cwd in its adapter.'))
                continue
            executable = cap['argv'][0]
            if '/' in executable or '\\' in executable:
                candidate = Path(executable)
                if not candidate.is_absolute():
                    candidate = directory / candidate
                available = candidate.is_file() and os.access(candidate, os.X_OK)
            else:
                available = shutil.which(executable) is not None
            findings.append(finding('EXECUTABLE_AVAILABLE' if available else 'EXECUTABLE_MISSING',
                                    subject, 'ok' if available else 'missing', executable,
                                    '' if available else 'Use the member-owned toolchain setup guidance.'))
    if python3_usable():
        findings.append(finding('HARNESS_PYTHON', 'python3', 'ok', sys.executable))
    else:
        findings.append(finding('HARNESS_PYTHON', 'python3', 'unavailable',
                                f'`python3` does not run Python 3 here; this harness runs with {sys.executable}.',
                                f'Use "{sys.executable}" wherever harness documentation says python3.'))
    findings.append(claude_setup_finding())
    space = local_space_finding()
    if space:
        findings.append(space)
    findings.append(finding('RUNTIME_NOT_PROBED', ws.name, 'not_probed',
                            'Dependencies, services, authentication and capability behavior were not executed.',
                            'Use the member-owned diagnostic entrypoint when needed.'))
    return {'schema': 1, 'workspace': ws.name,
            'status': 'blocked' if any(f['status'] == 'missing' for f in findings) else 'ready',
            'findings': findings}


def compact_context(ws, selected):
    return {'workspace': ws.name, 'adapter': str(ws.adapter), **instruction_context(ws),
            'members': [{'name': m.name, 'checkout': str(m.path), **git_state(m.path),
                         'instructions': str(m.path / 'AGENTS.md'),
                         'hosting': hosting_context(m, ws.data['members'][m.name])}
                        for m in ws.members.values() if m.name == selected],
            'capabilities': {name: {'member': cap['member'], 'effect': cap['effect']}
                             for name, cap in ws.data.get('capabilities', {}).items()
                             if cap['member'] == selected}}
