"""Comment-preserving surgical TOML helpers for `.local/targets.toml` and `workspace.toml`.

Every mutation verifies `tomllib.loads(result) == expected` before returning,
falling back to a deterministic canonical serializer if surgical editing does
not round-trip identically.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib

from platform_support import replace_file

BARE_KEY = re.compile(r'^[A-Za-z0-9_-]+$')
DEFAULT_WS_LINE = re.compile(r'^\s*(?:default_workspace|"default_workspace"|\'default_workspace\')\s*=')


class TargetsTomlError(ValueError):
    pass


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


def format_toml_key(key: str) -> str:
    return key if BARE_KEY.fullmatch(key) else json.dumps(key, ensure_ascii=False)


def format_toml_value(value) -> str:
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return '[' + ', '.join(format_toml_value(item) for item in value) + ']'
    if isinstance(value, dict):
        items = [f'{format_toml_key(k)} = {format_toml_value(v)}' for k, v in value.items()]
        return '{' + ', '.join(items) + '}'
    raise TargetsTomlError(f'unsupported TOML value type: {type(value).__name__}')


def _emit_table_lines(lines: list[str], path: tuple[str, ...], table: dict) -> None:
    scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
    subtables = {k: v for k, v in table.items() if isinstance(v, dict)}
    if scalars or not subtables:
        if lines:
            lines.append('')
        header = '.'.join(format_toml_key(part) for part in path)
        lines.append(f'[{header}]')
        for k, v in scalars.items():
            lines.append(f'{format_toml_key(k)} = {format_toml_value(v)}')
    for k, v in subtables.items():
        _emit_table_lines(lines, (*path, k), v)


def dump_targets_toml(data: dict) -> str:
    """Deterministic canonical TOML serializer for targets.toml fallback."""
    lines: list[str] = []
    if 'default_workspace' in data:
        lines.append(f'default_workspace = {format_toml_value(data["default_workspace"])}')
    workspaces = data.get('workspaces') or {}
    if not workspaces:
        if lines:
            lines.append('')
        lines.append('[workspaces]')
    else:
        for ws_name, spec in workspaces.items():
            _emit_table_lines(lines, ('workspaces', ws_name), spec)
    return '\n'.join(lines) + '\n'


def dump_manifest_toml(data: dict) -> str:
    """Deterministic schema-1 TOML serializer for adapter `workspace.toml`."""
    lines: list[str] = []

    def emit_section(path: tuple[str, ...], table: dict) -> None:
        scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
        subtables = {k: v for k, v in table.items() if isinstance(v, dict)}
        if scalars or not subtables:
            if lines:
                lines.append('')
            header = '.'.join(format_toml_key(part) for part in path)
            lines.append(f'[{header}]')
            for k, v in scalars.items():
                lines.append(f'{format_toml_key(k)} = {format_toml_value(v)}')
        for k, v in subtables.items():
            emit_section((*path, k), v)

    if 'workspace' in data:
        emit_section(('workspace',), data['workspace'])
    for name, spec in (data.get('members') or {}).items():
        emit_section(('members', name), spec)
    for relation in data.get('relations') or []:
        if lines:
            lines.append('')
        lines.append('[[relations]]')
        for k, v in relation.items():
            lines.append(f'{format_toml_key(k)} = {format_toml_value(v)}')
    for name, spec in (data.get('capabilities') or {}).items():
        emit_section(('capabilities', name), spec)
    for name, spec in (data.get('workflows') or {}).items():
        emit_section(('workflows', name), spec)
    if data.get('worktree'):
        emit_section(('worktree',), data['worktree'])
    result = '\n'.join(lines) + '\n'
    if tomllib.loads(result) != data:
        raise TargetsTomlError('internal error: serialized workspace.toml failed roundtrip check')
    return result


def remove_workspace_from_toml(text: str, workspace_name: str, new_default: str | None = None) -> str:
    """Remove `workspace_name` from targets.toml text, preserving comments when possible.

    Every output is verified by `tomllib.loads(result) == expected`.
    """
    original = tomllib.loads(text)
    if not isinstance(original.get('workspaces'), dict) or workspace_name not in original['workspaces']:
        raise TargetsTomlError(f'workspace not found in targets.toml: {workspace_name}')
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
                    out_lines.append(f'default_workspace = {format_toml_value(target_default)}\n')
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
        out_lines.insert(0, f'default_workspace = {format_toml_value(target_default)}\n')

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
        raise TargetsTomlError('internal error: serialized targets.toml failed roundtrip check')
    return fallback


def set_default_workspace_in_toml(text: str, workspace_name: str | None) -> str:
    """Set or clear root `default_workspace` in targets.toml, preserving comments."""
    original = tomllib.loads(text) if text.strip() else {}
    workspaces = original.get('workspaces') if isinstance(original.get('workspaces'), dict) else {}
    if workspace_name is not None and workspace_name not in workspaces:
        raise TargetsTomlError(f'workspace not found in targets.toml: {workspace_name}')

    expected = copy.deepcopy(original)
    if workspace_name is None:
        expected.pop('default_workspace', None)
    else:
        expected['default_workspace'] = workspace_name

    out_lines: list[str] = []
    in_multiline: str | None = None
    in_root = True
    default_written = False

    for line in text.splitlines(keepends=True):
        if in_multiline is None:
            header = _parse_table_header(line)
            if header is not None:
                in_root = False
                out_lines.append(line)
            elif in_root and DEFAULT_WS_LINE.match(line):
                if workspace_name is not None:
                    out_lines.append(f'default_workspace = {format_toml_value(workspace_name)}\n')
                    default_written = True
            else:
                out_lines.append(line)
        else:
            out_lines.append(line)
        in_multiline = _advance_multiline_state(line, in_multiline)

    if workspace_name is not None and not default_written:
        prefix = f'default_workspace = {format_toml_value(workspace_name)}\n'
        if out_lines and out_lines[0].strip() != '':
            prefix += '\n'
        out_lines.insert(0, prefix)

    candidate = ''.join(out_lines)
    candidate = re.sub(r'\n{3,}', '\n\n', candidate).lstrip('\n')
    if candidate and not candidate.endswith('\n'):
        candidate += '\n'

    try:
        if tomllib.loads(candidate) == expected:
            return candidate
    except tomllib.TOMLDecodeError:
        pass

    fallback = dump_targets_toml(expected)
    if tomllib.loads(fallback) != expected:
        raise TargetsTomlError('internal error: serialized targets.toml failed roundtrip check')
    return fallback


def upsert_workspace_in_toml(
    text: str,
    workspace_name: str,
    spec: dict,
    *,
    set_default: bool = False,
    replace: bool = False,
) -> str:
    """Insert or replace `[workspaces.<workspace_name>]` in targets.toml, preserving comments."""
    original = tomllib.loads(text) if text.strip() else {}
    workspaces = original.get('workspaces')
    if workspaces is None:
        workspaces = {}
    elif not isinstance(workspaces, dict):
        raise TargetsTomlError('local targets must define a [workspaces] table')

    exists = workspace_name in workspaces
    if exists and not replace:
        raise TargetsTomlError(f'workspace already exists in targets.toml: {workspace_name}')

    expected = copy.deepcopy(original)
    expected.setdefault('workspaces', {})
    expected['workspaces'][workspace_name] = copy.deepcopy(spec)
    if set_default:
        expected['default_workspace'] = workspace_name

    base_text = text
    if exists:
        keep_default = expected.get('default_workspace')
        if keep_default == workspace_name:
            base_text = remove_workspace_from_toml(base_text, workspace_name)
        else:
            base_text = remove_workspace_from_toml(base_text, workspace_name, new_default=keep_default)

    block_lines: list[str] = []
    _emit_table_lines(block_lines, ('workspaces', workspace_name), spec)
    block = '\n'.join(block_lines) + '\n'

    if base_text.strip():
        candidate = base_text.rstrip('\n') + '\n\n' + block
    else:
        candidate = block

    if set_default:
        try:
            candidate = set_default_workspace_in_toml(candidate, workspace_name)
        except (TargetsTomlError, tomllib.TOMLDecodeError):
            candidate = ''

    try:
        if candidate and tomllib.loads(candidate) == expected:
            return candidate
    except tomllib.TOMLDecodeError:
        pass

    fallback = dump_targets_toml(expected)
    if tomllib.loads(fallback) != expected:
        raise TargetsTomlError('internal error: serialized targets.toml failed roundtrip check')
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


def targets_lock_path(config_path: Path) -> Path:
    return Path(config_path).parent / 'targets.toml.lock'
