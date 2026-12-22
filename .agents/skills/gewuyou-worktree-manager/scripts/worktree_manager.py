#!/usr/bin/env python3
"""Manage selected workspace's reusable, numbered AI-agent worktree pool."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'scripts'))
import local_space
import task_state
from platform_support import file_lock, utf8_entry
from hosting import Blocked
from pool_markers import (
    MAX_POOL_SLOT, MIN_POOL_SLOT, RECYCLE_PHASES, legacy_branch, marker_slot, pool_branch, recycle_marker,
    reserved_task_branch,
)


POOL_SLOT = re.compile(r"(?P<slot>\d{2})$")
LEGACY_POOL_SUFFIX = re.compile(r"-wt-(?P<slot>\d{2})$")
DEFAULT_MARKER_PREFIX = "workspace"


def marker_prefix() -> str:
    value = os.environ.get("GEWUYOU_MARKER_PREFIX", DEFAULT_MARKER_PREFIX)
    if not value or not value.replace("-", "").replace("_", "").isalnum():
        raise WorktreeManagerError("GEWUYOU_MARKER_PREFIX must contain only letters, digits, '-' or '_'")
    return value


def lease_file_name() -> str:
    return f"{marker_prefix()}-worktree-manager-leases.json"


def lock_file_name() -> str:
    return f"{marker_prefix()}-worktree-manager.lock"


def allowed_shared_links() -> set[tuple[str, str]]:
    try:
        links = json.loads(os.environ.get("GEWUYOU_SHARED_LINKS", "[]"))
    except json.JSONDecodeError as error:
        raise WorktreeManagerError("GEWUYOU_SHARED_LINKS must be a JSON list") from error
    if not isinstance(links, list):
        raise WorktreeManagerError("GEWUYOU_SHARED_LINKS must be a JSON list")
    result = set()
    for link in links:
        if not isinstance(link, list) or len(link) != 2 or not all(isinstance(item, str) for item in link):
            raise WorktreeManagerError("Invalid shared link")
        for item in link:
            path = Path(item)
            if path.is_absolute() or ".." in path.parts or not path.parts or ".git" in path.parts:
                raise WorktreeManagerError("Shared links must stay within a checkout")
        result.add(tuple(link))
    return result


class WorktreeManagerError(RuntimeError):
    pass


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str | None
    head: str


@dataclass(frozen=True)
class Slot:
    number: int
    path: Path
    worktree: Worktree | None
    marker: str | None
    marker_head: str | None
    directory_exists: bool
    kind: str
    reason: str | None


def git(repo_dir: Path, *args: str, check: bool = True) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=repo_dir, check=False, capture_output=True, text=True
    )
    if check and completed.returncode:
        message = completed.stderr.strip() or completed.stdout.strip() or "git command failed"
        raise WorktreeManagerError(message)
    return completed.stdout.strip()


def git_common_dir(root: Path) -> Path:
    return Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()


def repo_root(path: Path) -> Path:
    from workspace import primary_checkout
    try:
        return primary_checkout(path)
    except ValueError as error:
        raise WorktreeManagerError(str(error)) from error


def parse_worktrees(repo_dir: Path) -> list[Worktree]:
    records = git(repo_dir, "worktree", "list", "--porcelain").split("\n\n")
    result: list[Worktree] = []
    for record in records:
        values: dict[str, str] = {}
        for line in record.splitlines():
            key, _, value = line.partition(" ")
            if value:
                values[key] = value
        if "worktree" in values:
            branch = values.get("branch", "").removeprefix("refs/heads/") or None
            result.append(Worktree(Path(values["worktree"]), branch, values.get("HEAD", "")))
    return result


def pool_root(root: Path) -> Path:
    return root / ".worktrees"


def pool_slot(root: Path, path: Path) -> int | None:
    if path.parent != pool_root(root):
        return None
    match = POOL_SLOT.fullmatch(path.name)
    return int(match.group("slot")) if match else None


def pool_path(root: Path, number: int) -> Path:
    validate_pool_slot(number)
    return pool_root(root) / f"{number:02d}"


def validate_pool_slot(number: int) -> None:
    if not MIN_POOL_SLOT <= number <= MAX_POOL_SLOT:
        raise WorktreeManagerError(
            f"pool slot must be between {MIN_POOL_SLOT:02d} and {MAX_POOL_SLOT:02d}"
        )


def legacy_pool_slot(root: Path, path: Path) -> int | None:
    if path.parent != root.parent:
        return None
    match = LEGACY_POOL_SUFFIX.search(path.name)
    if match is None or not path.name.startswith(f"{root.name}-"):
        return None
    return int(match.group("slot"))


def changes(path: Path) -> int:
    return len([line for line in git(path, "status", "--porcelain").splitlines() if line])


def pool_base(root: Path) -> str:
    value = os.environ.get("GEWUYOU_POOL_BASE_REF")
    if value:
        if value.startswith("-") or any(c.isspace() for c in value):
            raise WorktreeManagerError("Invalid pool base ref")
        return value
    value = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
    if not value:
        raise WorktreeManagerError("Declare worktree.base_ref or configure origin/HEAD")
    return value


def pool_base_sha(root: Path, ref: str | None = None) -> str:
    return git(root, "rev-parse", "--verify", f"{ref or pool_base(root)}^{{commit}}")


def is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    completed = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    return completed.returncode == 0


def is_published(root: Path, commit: str) -> bool:
    """Return True when a remote-tracking ref already contains ``commit``."""
    return bool(git(root, "for-each-ref", "--count=1", "--format=%(refname)",
                    "--contains", commit, "refs/remotes", check=False))


def is_recyclable_baseline(root: Path, head: str, current: str | None = None) -> bool:
    """A slot head is recyclable when resetting it to the pool base loses no local-only commits.

    Heads reachable from the current pool base qualify, and so do heads already
    published on any remote branch, such as an earlier pool base after a
    repository changes its default base branch.
    """
    return is_ancestor(root, head, current or pool_base_sha(root)) or is_published(root, head)


def marker_branches(root: Path) -> dict[int, list[tuple[str, str]]]:
    result: dict[int, list[tuple[str, str]]] = {}
    for line in git(root, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads").splitlines():
        ref, _, head = line.partition(" ")
        branch = ref.removeprefix("refs/heads/")
        number = marker_slot(branch)
        if number is not None:
            result.setdefault(number, []).append((branch, head))
    return result


def numbered_directories(root: Path) -> set[int]:
    directory = pool_root(root)
    if not directory.is_dir():
        return set()
    result: set[int] = set()
    for item in directory.iterdir():
        match = POOL_SLOT.fullmatch(item.name)
        if match:
            result.add(int(match.group("slot")))
    return result


def inspect_slots(
    root: Path,
    parsed_worktrees: list[Worktree] | None = None,
    current: str | None = None,
) -> list[Slot]:
    registered = parsed_worktrees if parsed_worktrees is not None else parse_worktrees(root)
    worktrees = {
        pool_slot(root, item.path): item
        for item in registered
        if pool_slot(root, item.path) is not None
    }
    marker_owners = {}
    for item in registered:
        if marker_slot(item.branch) is not None:
            marker_owners.setdefault(item.branch, []).append(item.path)
    markers = marker_branches(root)
    directories = numbered_directories(root)
    current = current or pool_base_sha(root)
    slots = set(worktrees) | set(markers) | directories
    result: list[Slot] = []
    for number in sorted(slot for slot in slots if slot is not None):
        path = pool_path(root, number)
        worktree = worktrees.get(number)
        candidates = markers.get(number, [])
        marker, marker_head = candidates[0] if len(candidates) == 1 else (None, None)
        directory_exists = number in directories
        if len(candidates) > 1:
            kind, reason = "broken", f"conflicting pool markers: {legacy_branch(number)} and {pool_branch(number)}"
        elif any(owner != path for owner in marker_owners.get(marker, [])):
            kind, reason = "broken", f"pool marker {marker} is checked out outside its slot"
        elif worktree and not directory_exists:
            kind, reason = "broken", "registered worktree directory is missing"
        elif directory_exists and not worktree:
            kind, reason = "broken", "numbered directory is not a registered worktree"
        elif worktree:
            kind, reason = "registered", "registered legacy slot has no local marker branch" if marker is None else None
        elif marker_head and is_ancestor(root, marker_head, current):
            kind, reason = "recoverable", "safe marker exists but worktree directory is absent"
        else:
            kind, reason = "broken", "marker branch contains commits outside the configured pool base"
        result.append(Slot(number, path, worktree, marker, marker_head, directory_exists, kind, reason))
    return result


def lease_path(root: Path) -> Path:
    return git_common_dir(root) / lease_file_name()


def load_leases(root: Path) -> dict[str, dict[str, str]]:
    try:
        return task_state.read(root)
    except (OSError, ValueError) as error:
        raise WorktreeManagerError(f'invalid local lease metadata: {lease_path(root)}') from error


def save_leases(root: Path, leases: dict[str, dict[str, str]]) -> None:
    task_state.write(root, leases)


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def baseline_state(worktree: Worktree, root: Path, current: str | None = None) -> str:
    current = current or pool_base_sha(root)
    if worktree.head == current:
        return "current"
    if is_ancestor(root, worktree.head, current):
        return "stale"
    return "unknown"


def is_reusable_slot(
    slot: Slot,
    root: Path,
    current: str | None = None,
    change_count: int | None = None,
) -> bool:
    worktree = slot.worktree
    if slot.kind != "registered" or worktree is None:
        return False
    is_dirty = change_count if change_count is not None else changes(worktree.path)
    if is_dirty:
        return False
    if str(slot.number) in load_leases(root):
        return False
    if worktree.branch is not None and worktree.branch != slot.marker:
        return False
    if not is_recyclable_baseline(root, worktree.head, current):
        return False
    return slot.marker_head in (None, worktree.head) or is_recyclable_baseline(root, slot.marker_head, current)


def lifecycle(
    slot: Slot,
    root: Path,
    leases: dict[str, dict[str, str]],
    current: str | None = None,
    change_count: int | None = None,
) -> str:
    worktree = slot.worktree
    if slot.kind == "recoverable":
        return "recoverable"
    if slot.kind == "broken":
        return "broken"
    if worktree is None:
        return "free"
    if is_reusable_slot(slot, root, current, change_count):
        return "idle"
    lease = leases.get(str(slot.number))
    if lease is None:
        return "legacy-untracked"
    if lease.get("branch") != (worktree.branch or ""):
        return "lease-mismatch"
    is_dirty = change_count if change_count is not None else changes(worktree.path)
    if is_dirty:
        return "in-progress"
    if lease.get("closeout_commit") == worktree.head:
        return "release-ready"
    return "in-progress" if lease.get("base") != worktree.head else "acquired"


def state(
    slot: Slot,
    root: Path,
    current: str | None = None,
    change_count: int | None = None,
) -> str:
    worktree = slot.worktree
    if slot.kind == "recoverable":
        return "recoverable"
    if slot.kind == "broken":
        return "broken"
    if worktree is None:
        return "free"
    is_dirty = change_count if change_count is not None else changes(worktree.path)
    if is_dirty:
        return "dirty"
    return "available" if is_reusable_slot(slot, root, current, change_count) else "occupied"


def status_rows(root: Path, current: str | None = None) -> list[dict[str, object]]:
    leases = load_leases(root)
    parsed_worktrees = parse_worktrees(root)
    current = current or pool_base_sha(root)
    slots = inspect_slots(root, parsed_worktrees, current)
    change_counts = {root: changes(root)}
    for slot in slots:
        if slot.kind == 'registered' and slot.worktree:
            change_counts[slot.worktree.path] = changes(slot.worktree.path)
    rows: list[dict[str, object]] = [{
        "path": str(root), "branch": next(item.branch for item in parsed_worktrees if item.path == root),
        "head": git(root, "rev-parse", "HEAD"), "changes": change_counts[root], "state": "integration",
        "slot": None, "slot_state": None, "lifecycle": None, "baseline": None, "reason": None,
    }]
    for slot in slots:
        worktree = slot.worktree
        change_count = change_counts.get(worktree.path) if worktree else 0
        rows.append({
            "path": str(slot.path),
            "branch": worktree.branch if worktree else slot.marker,
            "head": worktree.head if worktree else slot.marker_head,
            "changes": change_count,
            "state": state(slot, root, current, change_count),
            "slot": slot.number,
            "slot_state": slot.kind,
            "lifecycle": lifecycle(slot, root, leases, current, change_count),
            "baseline": baseline_state(worktree, root, current) if worktree else None,
            "reason": slot.reason,
            "lease": leases.get(str(slot.number)),
        })
    return rows


def print_status(root: Path, as_json: bool, doctor: bool = False) -> None:
    base = pool_base(root)
    head = pool_base_sha(root, base)
    rows = status_rows(root, head)
    if as_json:
        print(json.dumps({"repo": str(root), "pool_base_ref": base, "pool_base_sha": head, "worktrees": rows}, indent=2))
        return
    print(f"Pool base: {base} @ {head}")
    for row in rows:
        ref = row["branch"] or f"detached@{str(row['head'])[:12]}"
        baseline = f" | baseline={row['baseline']}" if row["baseline"] else ""
        lifecycle_value = f" | lifecycle={row['lifecycle']}" if row["lifecycle"] else ""
        reason = f" | reason={row['reason']}" if doctor and row["reason"] else ""
        print(f"{row['state']}: {row['path']} | {ref} | changes={row['changes']}{baseline}{lifecycle_value}{reason}")


@contextmanager
def manager_lock(root: Path):
    with file_lock(git_common_dir(root) / lock_file_name()):
        yield


def fetch(root: Path) -> None:
    git(root, "fetch", "origin", "--prune")
    if os.environ.get('GEWUYOU_TARGET_KIND') == 'harness':
        if not git(root, 'symbolic-ref', '--quiet', '--short', 'refs/remotes/origin/HEAD', check=False):
            git(root, 'remote', 'set-head', 'origin', '--auto')
        base = pool_base(root)
        os.environ['GEWUYOU_POOL_BASE_REF'] = base
        os.environ['GEWUYOU_DEFAULT_BASE_BRANCH'] = base.removeprefix('origin/')
    pool_base_sha(root)


def branch_exists(root: Path, branch: str) -> bool:
    return any(
        subprocess.run(["git", "show-ref", "--verify", "--quiet", ref], cwd=root, capture_output=True, text=True, check=False).returncode == 0
        for ref in (f"refs/heads/{branch}", f"refs/remotes/origin/{branch}")
    )


def load_links(root: Path) -> list[dict[str, object]]:
    manifest = root / ".worktree-shared.json"
    if manifest.is_file():
        raw = json.loads(manifest.read_text(encoding="utf-8"))
    else:
        raw = {"links": [{"source": source, "target": target, "required": False}
                         for source, target in sorted(allowed_shared_links())]}
    links = raw.get("links", []) if isinstance(raw, dict) else None
    if not isinstance(links, list) or not all(isinstance(link, dict) for link in links):
        raise WorktreeManagerError(f"invalid shared-link manifest: {manifest}")
    normalized: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for link in links:
        source = link.get("source")
        target = link.get("target")
        pair = (source, target)
        if not isinstance(source, str) or not isinstance(target, str) or pair not in allowed_shared_links():
            raise WorktreeManagerError(f"shared resource is not allowed: {source!r} -> {target!r}")
        if link.get("required", False) is not False:
            raise WorktreeManagerError(f"shared resource must remain optional: {source}")
        if pair in seen:
            raise WorktreeManagerError(f"duplicate shared resource: {source} -> {target}")
        seen.add(pair)
        normalized.append({"source": source, "target": target, "required": False})
    return normalized


def apply_links(root: Path, target: Path) -> None:
    for link in load_links(root):
        source = root / str(link["source"])
        destination = target / str(link["target"])
        if not source.exists():
            if link.get("required", True):
                raise WorktreeManagerError(f"required shared resource missing: {link['source']}")
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        relative = Path(os.path.relpath(source, destination.parent))
        if destination.is_symlink() and destination.resolve() == source.resolve():
            continue
        if destination.exists() or destination.is_symlink():
            raise WorktreeManagerError(f"shared resource destination already exists: {destination}")
        destination.symlink_to(relative)


def validate_link_rebuild(root: Path, target: Path) -> None:
    for link in load_links(root):
        source = root / str(link["source"])
        destination = target / str(link["target"])
        if not source.exists() and link.get("required", True):
            raise WorktreeManagerError(f"required shared resource missing: {link['source']}")
        if destination.exists() and not destination.is_symlink():
            raise WorktreeManagerError(f"shared resource destination is not a symlink: {destination}")


def rebuild_links(root: Path, target: Path) -> None:
    links = load_links(root)
    previous: dict[Path, str] = {}
    try:
        previous = {
            target / str(link["target"]): os.readlink(target / str(link["target"]))
            for link in links
            if (target / str(link["target"])).is_symlink()
        }
        for link in links:
            source = root / str(link["source"])
            destination = target / str(link["target"])
            if destination.is_symlink():
                destination.unlink()
            if not source.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.symlink_to(Path(os.path.relpath(source, destination.parent)))
    except OSError as exc:
        rollback_errors: list[str] = []
        for link in links:
            destination = target / str(link["target"])
            try:
                if destination.is_symlink():
                    destination.unlink()
                if destination in previous:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.symlink_to(previous[destination])
            except OSError as rollback_exc:
                rollback_errors.append(f"{destination}: {rollback_exc}")
        suffix = f"; rollback failed: {'; '.join(rollback_errors)}" if rollback_errors else ""
        raise WorktreeManagerError(f"rebuild_links failed for {target}: {exc}{suffix}") from exc


def check_marker_name(root: Path, marker: str) -> None:
    desired = marker.casefold()
    for ref in git(root, "for-each-ref", "--format=%(refname)", "refs/heads").splitlines():
        branch = ref.removeprefix("refs/heads/")
        candidate = branch.casefold()
        if branch != marker and (candidate == desired or candidate.startswith(desired + "/")
                                 or desired.startswith(candidate + "/")):
            raise WorktreeManagerError(f"pool marker {marker} conflicts with local branch {branch}")


def check_marker_restore(root: Path, slot: Slot, marker: str, head: str) -> None:
    if slot.kind == "broken":
        raise WorktreeManagerError(f"cannot restore marker for {slot.path}: {slot.reason}")
    check_marker_name(root, marker)
    if slot.marker not in (None, marker, legacy_branch(slot.number)):
        raise WorktreeManagerError(f"cannot restore {marker} over unexpected marker {slot.marker}")
    if slot.marker_head and not is_recyclable_baseline(root, slot.marker_head, head):
        raise WorktreeManagerError(f"pool marker {slot.marker} contains unpublished commits: {slot.path}")


def restore_marker(root: Path, slot: Slot, marker: str, head: str) -> None:
    check_marker_restore(root, slot, marker, head)
    if slot.marker and slot.marker != marker:
        git(root, "branch", "-m", slot.marker, marker)
    git(slot.path, "switch", "-C" if slot.marker else "-c", marker, head)
    git(slot.path, "branch", "--unset-upstream", check=False)


def sync_pool_slot(root: Path, target: Path, *, head: str | None = None, refresh_links: bool = False) -> None:
    head = head or pool_base_sha(root)
    slot = next((item for item in inspect_slots(root, current=head) if item.path == target), None)
    if slot is None or slot.worktree is None or slot.kind != "registered":
        raise WorktreeManagerError(f"unregistered pool worktree: {target}")
    if not is_reusable_slot(slot, root, head):
        raise WorktreeManagerError(f"pool slot is dirty, occupied or contains unpublished commits: {target}")
    restore_marker(root, slot, pool_branch(slot.number), head)
    if refresh_links:
        rebuild_links(root, target)
    else:
        apply_links(root, target)


def first_free_slot(slots: list[Slot]) -> int:
    used = {slot.number for slot in slots}
    number = 1
    while number in used:
        number += 1
    validate_pool_slot(number)
    return number


def recover_slot(root: Path, slot: Slot, head: str) -> Path:
    if slot.kind != "recoverable" or slot.marker is None:
        raise WorktreeManagerError(f"slot is not safely recoverable: {slot.path}")
    if str(slot.number) in load_leases(root):
        raise WorktreeManagerError('Missing checkout still has a task lease; reconcile its code and runtime resources before recovery')
    check_marker_restore(root, slot, pool_branch(slot.number), head)
    slot.path.parent.mkdir(parents=True, exist_ok=True)
    git(root, "worktree", "add", str(slot.path), slot.marker)
    sync_pool_slot(root, slot.path, head=head)
    return slot.path


def capacity_message(root: Path, slots: list[Slot], maximum: int, base: str, head: str) -> str:
    """Name what occupies each slot and the exact commands that can free one."""
    leases = load_leases(root)
    lines = [f'Pool capacity reached ({len(slots)}/{maximum}); no slot was changed. Occupied slots:']
    for slot in slots:
        lease = leases.get(str(slot.number), {})
        count = changes(slot.path)
        if count:
            state = f'{count} uncommitted changes; preserve'
        elif lease.get('hold'):
            state = 'held for a human; preserve'
        elif lease.get('release_phase'):
            state = 'release interrupted; recover can resume it'
        elif slot.worktree.head == lease.get('base'):
            state = 'acquired, no commits yet'
        elif is_ancestor(root, slot.worktree.head, head):
            state = f'commits contained in {base}; recover can release it'
        else:
            state = f'commits not contained in {base}; needs a merged PR or a disposition'
        lines.append(f'  {slot.number:02d} {lease.get("branch") or slot.worktree.branch}: {state}')
    lines += ['Next:',
              f'  1. preview (read-only): {task_state.manager_command(root, "recover")}',
              f'  2. release one slot the preview marks "recover": {task_state.manager_command(root, "recover", "<slot>", "--execute")}',
              'Recover only tasks you own or were asked to clean up; `preserve` slots stay as they are.']
    return '\n'.join(lines)


def assign_slot(root: Path, target: Path, pool_head: str, fields: dict) -> dict:
    """Move a slot to the task branch, save its lease, then bind its runtime; undo all of it when that fails.

    The lease is saved before binding, so an interrupted process leaves a recorded task, not an orphan checkout.
    """
    branch = fields['branch']
    with task_state.command_guard(target,exclusive=True):
        sync_pool_slot(root, target, head=pool_head)
        number = pool_slot(root, target)
        if number is None:
            raise WorktreeManagerError(f"allocated path is not a numbered pool slot: {target}")
        git(target, "switch", "-c", branch, pool_head)
        try:
            lease = {**fields, "base": git(target,'rev-parse','HEAD'), "acquired_at": now(),
                     "lease_id": uuid.uuid4().hex, "checkout": str(target),
                     "next_action": "implement and verify task-owned changes"}
            leases = load_leases(root)
            leases[str(number)] = lease
            save_leases(root, leases)
            runtime_bind(target, lease)
        except Exception:
            slot = next(item for item in inspect_slots(root, current=pool_head) if item.path == target)
            restore_marker(root, slot, pool_branch(number), pool_head)
            git(root, "branch", "-D", branch)
            leases = load_leases(root)
            if leases.pop(str(number), None) is not None:
                save_leases(root, leases)
            raise
    return lease


def blocked_slot_message(target: Path, error: Exception) -> str:
    capabilities = _runtime_capabilities()
    return (f'Skipped idle slot {target.name}: {error}\n'
            f'  To free it, run in {target} with the recorded task as PREVIEW_TASK_ID (unset it for standalone): '
            f'`{shlex.join(capabilities["status"])}`, then `{shlex.join(capabilities["destroy"])} '
            '--confirm-instance <instance>`. Destroy only a runtime you own.')


def acquire(root: Path, branch: str, owner: str | None, goal=None, limits=None) -> None:
    if branch.lower().startswith("codex/"):
        raise WorktreeManagerError(
            "new task branches cannot start with codex/; choose a task type such as fix/ or feature/"
        )
    # Acquisition owns one local slot. Remote audit and other tasks' recovery are explicit.
    if any(lease['branch']==branch for lease in load_leases(root).values()):
        raise WorktreeManagerError('branch already exists: resume its recorded task checkout')
    with manager_lock(root):
        if branch.startswith("-") or reserved_task_branch(branch) or subprocess.run(
                ["git", "check-ref-format", "--branch", branch],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise WorktreeManagerError("invalid or reserved task branch")
        fetch(root)
        pool_ref = pool_base(root)
        pool_head = pool_base_sha(root, pool_ref)
        existing = next((slot for slot, lease in load_leases(root).items() if lease['branch'] == branch), None)
        if existing:
            raise WorktreeManagerError(f'branch already exists: task recorded in slot {int(existing):02d}; resume it instead of allocating another checkout')
        if branch_exists(root, branch):
            raise WorktreeManagerError(f"branch already exists locally or on origin: {branch}")
        slots = inspect_slots(root, current=pool_head)
        broken = [slot for slot in slots if slot.kind == "broken"]
        if broken:
            details = "; ".join(f"{slot.path}: {slot.reason}" for slot in broken)
            raise WorktreeManagerError(f"repair broken pool slots before acquire: {details}")
        available = sorted((slot for slot in slots if is_reusable_slot(slot, root, pool_head)), key=lambda slot: slot.number)
        lease_fields = {"branch": branch, "owner": owner or branch, "goal": goal or branch, "limits": limits or [],
                        "target_branch": os.environ.get('GEWUYOU_DEFAULT_BASE_BRANCH') or pool_ref.removeprefix('origin/')}
        blocked: list[str] = []
        target = None
        for slot in available:
            try:
                lease = assign_slot(root, slot.path, pool_head, lease_fields)
            except RuntimeBindError as error:
                # One slot's leftover runtime must not block the others.
                blocked.append(blocked_slot_message(slot.path, error))
                continue
            target = slot.path
            break
        if target is None:
            recoverable = sorted((slot for slot in slots if slot.kind == "recoverable"), key=lambda slot: slot.number)
            if recoverable:
                target = recover_slot(root, recoverable[0], pool_head)
            else:
                maximum = int(os.environ.get('GEWUYOU_MAX_WORKTREE_SLOTS', '8'))
                if maximum < 1 or maximum > MAX_POOL_SLOT:
                    raise WorktreeManagerError('worktree.max_slots must be between 1 and 99')
                if len(slots) >= maximum:
                    if blocked:
                        raise WorktreeManagerError('\n'.join(
                            [f'Pool capacity reached ({len(slots)}/{maximum}) and no idle slot could be bound:', *blocked]))
                    raise WorktreeManagerError(capacity_message(root, slots, maximum, pool_ref, pool_head))
                number = first_free_slot(slots)
                target = pool_path(root, number)
                check_marker_name(root, pool_branch(number))
                target.parent.mkdir(parents=True, exist_ok=True)
                git(root, "worktree", "add", "--detach", str(target), pool_head)
            try:
                lease = assign_slot(root, target, pool_head, lease_fields)
            except RuntimeBindError as error:
                raise WorktreeManagerError('\n'.join(
                    ['No slot could be bound:', *blocked, blocked_slot_message(target, error)])) from error
        for message in blocked:
            print(message)
        print(f"Using Worktree: {target}")
        print(f"Branch: {branch}")
        print(f"Pool base: {pool_ref} @ {pool_head}")
        workspace, member = os.environ.get('GEWUYOU_WORKSPACE'), os.environ.get('GEWUYOU_MEMBER')
        if os.environ.get('GEWUYOU_RUNTIME_CAPABILITIES') and workspace and member:
            bridge = Path(__file__).resolve().parents[4] / 'scripts/harness.py'
            print(f"Runtime identity: PREVIEW_TASK_ID={lease['lease_id']}. "
                  f"Start the product through the bridge, which sets it: python3 {bridge} run --workspace {workspace} "
                  f"--member {member} --checkout {target} -- <command>")
        try:
            space = local_space.task_space(lease['lease_id'], target, lease_path(root))
            print(f"Task evidence: {space['evidence']}")
            print(f"Task scratch: {space['scratch']}")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Task local space unavailable: {error}; run harness.py local dir --checkout {target}")


def closeout(root: Path, target: Path) -> None:
    with manager_lock(root):
        slot = next((item for item in inspect_slots(root) if item.path == target), None)
        if slot is None or slot.worktree is None or slot.kind != "registered":
            raise WorktreeManagerError("closeout only accepts a registered numbered pool worktree")
        branch = slot.worktree.branch
        if branch is None or marker_slot(branch) is not None:
            raise WorktreeManagerError("closeout requires an active task branch")
        if changes(target):
            raise WorktreeManagerError("closeout requires a clean worktree")
        leases = load_leases(root)
        lease = leases.get(str(slot.number))
        if lease is None or lease.get("branch") != branch:
            raise WorktreeManagerError("closeout requires a lease created by acquire; legacy branches may use confirmed release")
        if lease.get('hold'):
            raise WorktreeManagerError('Task is held for a necessary human operation; record its resolution before closeout')
        lease["closeout_commit"] = slot.worktree.head
        lease["closed_at"] = now()
        leases[str(slot.number)] = lease
        save_leases(root, leases)
        print(f"Closeout ready: {target}")
        print(f"Commit: {slot.worktree.head}")


def recovery_report(root, target, runtime_checkout, execute=False):
    """Use the declared product implementation, including for historical checkouts."""
    capabilities = json.loads(os.environ.get('GEWUYOU_RUNTIME_CAPABILITIES', '{}'))
    argv = capabilities.get('recover')
    if runtime_checkout and not argv:
        raise WorktreeManagerError('This member declares no recover capability; retry without --runtime-checkout. '
                                   'Tasks with a lease id release through the declared status/destroy capabilities')
    if not argv or not runtime_checkout:
        raise WorktreeManagerError('Historical recovery needs a declared recover capability and --runtime-checkout')
    maintenance = Path(runtime_checkout).resolve()
    if maintenance not in {item.path for item in parse_worktrees(root)} or git_common_dir(maintenance) != git_common_dir(root):
        raise WorktreeManagerError('Runtime maintenance checkout must be registered in this repository')
    env = dict(os.environ)
    env.pop('PREVIEW_TASK_ID', None)
    arguments = [*argv, '--target-checkout', str(target), '--dry-run']
    if execute:
        arguments = [*argv, '--target-checkout', str(target), '--confirm-checkout', str(target)]
    result = subprocess.run(arguments, cwd=maintenance, env=env, text=True, capture_output=True, timeout=360)
    try:
        report = json.loads(result.stdout)
    except ValueError as error:
        raise WorktreeManagerError('Product recovery returned no valid JSON evidence') from error
    if (result.returncode or report.get('schema') != 1 or report.get('checkout') != str(target)
            or report.get('status') != ('destroyed' if execute else 'planned')):
        raise WorktreeManagerError('Product recovery blocked; inspect its bounded report: ' + json.dumps(report))
    return report


def product_error(result):
    """The bounded tail of what the product printed, so its reason is not lost."""
    detail = (result.stderr or '').strip()[-500:]
    return f' (exit {result.returncode}): {detail}' if detail else f' (exit {result.returncode}, no error output)'


RUNTIME_CAPABILITY_KEYS = frozenset({'status', 'destroy', 'recover', 'bind'})


def _runtime_capabilities() -> dict[str, list[str]]:
    raw = os.environ.get('GEWUYOU_RUNTIME_CAPABILITIES')
    if not raw:
        return {}
    capabilities = json.loads(raw)
    if not isinstance(capabilities, dict):
        raise WorktreeManagerError('Invalid declared runtime capabilities')
    if not capabilities:
        return {}
    if (set(capabilities) - RUNTIME_CAPABILITY_KEYS
            or not {'status', 'destroy'} <= set(capabilities)
            or any(not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv)
                   for argv in capabilities.values())):
        raise WorktreeManagerError('Invalid declared runtime capabilities')
    return capabilities


def _invoke_runtime_action(capabilities: dict[str, list[str]], target: Path, lease_id: str,
                           action: str, *args: str, allow_unhealthy_status: bool = False) -> dict:
    env = {**os.environ, 'PREVIEW_TASK_ID': lease_id}
    result = subprocess.run([*capabilities[action], *args], cwd=target, env=env,
                            capture_output=True, text=True, timeout=360)
    suffix = '; preserve lease' if action != 'bind' else ''
    try:
        report = json.loads(result.stdout)
    except ValueError as error:
        raise WorktreeManagerError(f'Runtime {action} returned no valid report{suffix}'
                                   + product_error(result)) from error
    if (not isinstance(report, dict) or report.get('schema') != 1
            or not isinstance(report.get('instance'), str) or not report['instance']
            or not isinstance(report.get('checkout'), str) or Path(report['checkout']).resolve() != Path(target).resolve()
            or report.get('task') != lease_id):
        raise WorktreeManagerError('Runtime identity does not match task lease')
    if result.returncode and not (allow_unhealthy_status and action == 'status'
                                  and report.get('status') in ('failed', 'unhealthy', 'cleanup_failed')):
        raise WorktreeManagerError(f'Runtime {action} failed{suffix}; inspect product logs'
                                   + product_error(result))
    return report


class RuntimeBindError(WorktreeManagerError):
    """The product refused to bind this checkout; another slot may still work."""


def runtime_bind(target: Path, lease: dict) -> None:
    capabilities = _runtime_capabilities()
    if 'bind' not in capabilities:
        return
    if not lease or not lease.get('lease_id'):
        raise WorktreeManagerError('Lease identity is required to bind runtime checkout')
    try:
        report = _invoke_runtime_action(capabilities, target, lease['lease_id'], 'bind')
    except WorktreeManagerError as error:
        raise RuntimeBindError(str(error)) from error
    if report.get('status') not in ('bound', 'stopped', 'running'):
        raise RuntimeBindError(f"Runtime bind returned unexpected status: {report.get('status')!r}")


def runtime_cleanup(target, lease, runtime_checkout=None):
    if runtime_checkout:
        root = repo_root(target)
        recovery_report(root, target, runtime_checkout)
        report = recovery_report(root, target, runtime_checkout, execute=True)
        if report.get('resources_cleared') is not True:
            raise WorktreeManagerError('Product did not confirm resources cleared')
        return
    capabilities = _runtime_capabilities()
    if not capabilities:
        return
    if not lease or not lease.get('lease_id'):
        raise WorktreeManagerError('Legacy lease cannot authorize runtime cleanup; inspect resources explicitly')
    has_bind = 'bind' in capabilities
    lease_id = lease['lease_id']
    report = _invoke_runtime_action(capabilities, target, lease_id, 'status', allow_unhealthy_status=True)
    if report.get('status') == 'destroyed':
        return
    if not has_bind and report.get('status') == 'stopped' and report.get('resources_created') is False:
        return
    planned = _invoke_runtime_action(capabilities, target, lease_id, 'destroy', '--dry-run')
    if planned.get('instance') != report.get('instance') or planned.get('status') != 'planned':
        raise WorktreeManagerError('Runtime destruction plan changed identity')
    result = _invoke_runtime_action(capabilities, target, lease_id, 'destroy', '--confirm-instance', report['instance'])
    if result.get('status') != 'destroyed' or result.get('instance') != report['instance']:
        raise WorktreeManagerError('Runtime destruction was not confirmed')
    if _invoke_runtime_action(capabilities, target, lease_id, 'status').get('status') != 'destroyed':
        raise WorktreeManagerError('Runtime destruction readback failed')


def release(root: Path, target: Path, confirmation: str | None, merged_pr=None, base=None,
            runtime_checkout=None, disposition_file=None) -> None:
    with task_state.command_guard(target,exclusive=True):
        try:
            return release_locked(root,target,confirmation,merged_pr,base,runtime_checkout,disposition_file)
        except (WorktreeManagerError,OSError,ValueError,subprocess.SubprocessError) as error:
            with manager_lock(root):
                leases=load_leases(root)
                slot,lease=task_state.current(target,leases)
                if lease:
                    lease.update(last_error=str(error),next_action='resolve the recorded release failure and retry recovery')
                    save_leases(root,leases)
            raise


DISPOSITION_FIELDS = ('outcome (superseded|cancelled), branch, head (exact task commit), replacement (commit in the '
                      'pool base that carries the work), reason, evidence')


def read_disposition(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise WorktreeManagerError(f'Cannot read disposition file {path}: {error}') from error
    if not isinstance(value, dict):
        raise WorktreeManagerError(f'Disposition file must be a JSON object with: {DISPOSITION_FIELDS}')
    return value


def disposition_problems(root, disposition, branch, head):
    replacement = disposition.get('replacement')
    checks = [
        (disposition.get('outcome') in ('superseded', 'cancelled'), 'outcome must be superseded or cancelled'),
        (disposition.get('branch') == branch, f'branch must be {branch}'),
        (disposition.get('head') == head, f'head must be the exact task commit {head}'),
        (bool(disposition.get('reason')), 'reason is empty'),
        (bool(disposition.get('evidence')), 'evidence is empty'),
        (isinstance(replacement, str) and bool(replacement) and is_ancestor(root, replacement, pool_base_sha(root)),
         f'replacement must be a commit contained in {pool_base(root)}'),
    ]
    return [problem for passed, problem in checks if not passed]


def patch_equivalence(root, head, base):
    """Compare patches only. This is a lead for inspection, never proof of delivery."""
    if git(root, 'rev-list', '--merges', '--max-count=1', f'{base}..{head}'):
        return 'undetermined'
    commits = git(root, 'cherry', base, head).splitlines()
    return 'equivalent' if commits and all(line.startswith('-') for line in commits) else 'different'


def release_locked(root: Path, target: Path, confirmation: str | None, merged_pr=None, base=None,
                   runtime_checkout=None, disposition_file=None) -> None:
    with manager_lock(root):
        slot = next((item for item in inspect_slots(root) if item.path == target), None)
        if slot and slot.kind == "broken":
            raise WorktreeManagerError(f"cannot release {target}: {slot.reason}")
        if slot is None or slot.worktree is None or slot.kind != "registered":
            raise WorktreeManagerError("release only accepts a registered numbered pool worktree")
        leases = load_leases(root)
        lease = leases.get(str(slot.number))
        finishing = bool(lease and lease.get('release_phase') in RECYCLE_PHASES)
        branch = lease['branch'] if finishing else slot.worktree.branch
        marker = recycle_marker(slot.number, lease) if finishing else pool_branch(slot.number)
        if branch is None or marker_slot(branch) is not None:
            raise WorktreeManagerError("worktree has no releasable task branch")
        if changes(target):
            raise WorktreeManagerError("release requires a clean worktree")
        branch_exists_now = subprocess.run(['git', 'show-ref', '--verify', '--quiet', 'refs/heads/' + branch],
                                           cwd=root, capture_output=True).returncode == 0
        task_head = git(root, 'rev-parse', branch) if branch_exists_now else (lease or {}).get('closeout_commit')
        if not branch_exists_now and not finishing:
            raise WorktreeManagerError('Task branch disappeared before release')
        if finishing:
            if (slot.worktree.branch not in (branch, marker) or
                    slot.worktree.branch == marker and slot.worktree.head != lease.get('recycle_base') or
                    slot.worktree.branch == branch and slot.worktree.head != lease.get('closeout_commit')):
                raise WorktreeManagerError('Recycled slot has changed; preserve it for inspection')
        if lease is not None and (lease.get('branch') != branch or lease.get("closeout_commit") != task_head):
            raise WorktreeManagerError("release requires manager closeout before an acquired lease can be recycled")
        print("Review Summary:")
        print(f"- worktree: {target}")
        print(f"- branch: {branch}")
        print(f"- pool marker: {marker}")
        if finishing:
            recycle_ref = lease.get('recycle_base_ref')
            recycle_head = lease.get('recycle_base')
            if not recycle_head or pool_base_sha(root, recycle_head) != recycle_head:
                raise WorktreeManagerError('Interrupted release needs its exact recorded recycle base')
        else:
            recycle_ref = pool_base(root)
            recycle_head = pool_base_sha(root, recycle_ref)
        print(f"- pool base: {recycle_ref or 'recorded commit'} @ {recycle_head}")
        if lease is None:
            print("- lifecycle: legacy-untracked")
        print("- commits:")
        print(git(target, "log", "--oneline", f"{recycle_head}..{task_head}") or "  - none")
        print("- diff_stat:")
        print(git(target, "diff", "--stat", f"{recycle_head}...{task_head}") or "  - none")
        if lease and (lease.get('hold') or set(lease.get('limits', [])) & {'read-only','implement-only','prepare-only','no-cleanup'}):
            raise WorktreeManagerError('Task hold or limits prohibit automatic resource release')
        if confirmation is None and merged_pr is None and not disposition_file:
            print("Awaiting developer integration confirmation; no worktree state changed.")
            return
        fetch(root)
        if not finishing:
            recycle_ref = pool_base(root)
            recycle_head = pool_base_sha(root, recycle_ref)
        check_marker_restore(root, slot, marker, recycle_head)
        if disposition_file:
            disposition = read_disposition(disposition_file)
            problems = disposition_problems(root, disposition, branch, task_head)
            if problems:
                raise WorktreeManagerError('Disposition needs exact source, target-contained replacement and explicit '
                                           'evidence: ' + '; '.join(problems))
            if not lease:
                raise WorktreeManagerError('Record a verified historical lease before disposition')
            lease['disposition'] = disposition
            git(root, 'update-ref', f"refs/task-archives/{marker_prefix()}/{lease['lease_id']}", task_head)
        elif merged_pr is not None:
            from merge_pr import merged_proof
            from hosting import for_repository, Blocked
            try:
                proof = merged_proof(target, for_repository(target), merged_pr, base, branch_override=branch, head_override=task_head)
            except (Blocked, OSError, ValueError, KeyError) as error:
                hint = ''
                if not finishing and task_head != (lease or {}).get('base') and is_ancestor(root, task_head, recycle_head):
                    # A merge queue may push its own base merge to the PR branch, so heads differ after delivery.
                    hint = (f'. The exact task commit is already contained in {recycle_ref}; release it with ancestry proof: '
                            + task_state.manager_command(root, 'release', '--worktree', target,
                                                         '--confirm-integrated', recycle_ref))
                raise WorktreeManagerError(f'Merged PR proof failed: {error}{hint}') from error
            if lease and proof['head'] != lease.get('closeout_commit'):
                raise WorktreeManagerError('Merged PR does not contain the closed-out task revision')
            if lease:
                lease['delivery_proof'] = proof
        else:
            git(root, "rev-parse", "--verify", confirmation)
            if not is_ancestor(root, task_head, confirmation):
                raise WorktreeManagerError(f"confirmation ref does not contain task branch: {branch} -> {confirmation}. "
                                           "If it landed under other commit ids, preview the evidence with: "
                                           + task_state.manager_command(root, 'recover', slot.number))
            if lease:
                lease['delivery_proof'] = {'status':'integrated', 'head':task_head, 'target':git(root,'rev-parse',confirmation)}
        if not finishing:
            if lease:
                lease['release_phase'] = 'resources-cleaning'
                save_leases(root, leases)
            runtime_cleanup(target, lease, runtime_checkout) if runtime_checkout else runtime_cleanup(target, lease)
            if lease:
                lease['release_phase'] = 'resources-destroyed'
                lease['recycle_base'] = recycle_head
                lease['recycle_base_ref'] = recycle_ref
                lease['recycle_marker'] = marker
                save_leases(root, leases)
        restore_marker(root, slot, marker, recycle_head)
        apply_links(root, target)
        if lease:
            lease['release_phase'] = 'marker-restored'
            save_leases(root, leases)
        if branch_exists_now:
            git(root, "branch", "-D", branch)
        if lease:
            task_state.receipt(root, lease, lease.get('disposition', {}).get('outcome', 'delivered'))
        leases.pop(str(slot.number), None)
        save_leases(root, leases)
        print(f"Released Worktree: {target}")
        print(f"Restored pool branch: {marker} | {recycle_ref or 'recorded commit'} @ {recycle_head}")
        print(f"Deleted local branch: {branch}")
        if lease and lease.get('lease_id'):
            release_local_space(lease['lease_id'])


def release_local_space(lease_id: str) -> None:
    """Tier-1 cleanup of the task's `.local` space. It never blocks slot recycling."""
    try:
        result = local_space.clean(lease_id, execute=True, sizes=False)
    except (OSError, ValueError) as error:
        result = {'status': 'incomplete', 'failed': [{'path': lease_id, 'error': str(error)}], 'removed': []}
    if result['status'] == 'incomplete':
        print("Task local space: cleanup incomplete; evidence kept. Retry with "
              "`harness.py local clean --released --apply`: "
              + "; ".join(f"{f['path']}: {f['error']}" for f in result['failed']))
    elif result['removed']:
        print(f"Task local space: removed {len(result['removed'])} non-evidence entries; evidence kept")


def repair(root: Path, number: int, confirmed: bool) -> None:
    validate_pool_slot(number)
    if not confirmed:
        raise WorktreeManagerError("repair requires --confirm")
    with manager_lock(root):
        fetch(root)
        base = pool_base(root)
        head = pool_base_sha(root, base)
        slot = next((item for item in inspect_slots(root, current=head) if item.number == number), None)
        if slot is None:
            raise WorktreeManagerError(f"slot does not exist: {number:02d}")
        if slot.kind != "recoverable":
            reason = slot.reason or "slot is registered or already free"
            raise WorktreeManagerError(f"slot is not safely repairable: {slot.path}: {reason}")
        target = recover_slot(root, slot, head)
        print(f"Repaired Worktree: {target} -> {pool_branch(number)} | {base} @ {head}")


def reconcile(root: Path, numbers: list[str], confirmed: bool) -> None:
    if not confirmed:
        raise WorktreeManagerError("reconcile requires --confirm")
    with manager_lock(root):
        fetch(root)
        base = pool_base(root)
        head = pool_base_sha(root, base)
        try:
            requested = [int(number) for number in numbers] if numbers else None
        except ValueError as exc:
            raise WorktreeManagerError("reconcile slots must be numeric") from exc
        if requested is not None and (len(set(requested)) != len(requested)):
            raise WorktreeManagerError("reconcile slots must be unique positive numbers")
        if requested is not None:
            for number in requested:
                validate_pool_slot(number)
        slots = inspect_slots(root, current=head)
        for slot in slots:
            if slot.kind == "broken" and (requested is None or slot.number in requested):
                raise WorktreeManagerError(f"cannot reconcile {slot.path}: {slot.reason}")
        candidates = [slot for slot in slots if slot.kind == "registered" and (requested is None or slot.number in requested)]
        if requested is not None and {slot.number for slot in candidates} != set(requested):
            raise WorktreeManagerError("reconcile requested an unregistered pool slot")
        for slot in candidates:
            if not is_reusable_slot(slot, root, head):
                raise WorktreeManagerError(f"pool slot is dirty or occupied: {slot.path}")
            check_marker_restore(root, slot, pool_branch(slot.number), head)
            validate_link_rebuild(root, slot.path)
        for slot in candidates:
            sync_pool_slot(root, slot.path, head=head, refresh_links=True)
            print(f"Reconciled Worktree: {slot.path} -> {pool_branch(slot.number)} | {base} @ {head}")


def at_pool_baseline(worktree: Worktree, root: Path) -> bool:
    return worktree.branch is None and worktree.head == pool_base_sha(root)


def relocate(root: Path, confirmed: bool) -> None:
    if not confirmed:
        raise WorktreeManagerError("relocate requires --confirm")
    with manager_lock(root):
        fetch(root)
        legacy = [item for item in parse_worktrees(root) if legacy_pool_slot(root, item.path) is not None]
        if not legacy:
            raise WorktreeManagerError("no legacy sibling pool worktrees found")
        destinations: list[tuple[Worktree, Path]] = []
        for item in legacy:
            if changes(item.path):
                raise WorktreeManagerError(f"legacy pool worktree must be clean: {item.path}")
            if not at_pool_baseline(item, root):
                raise WorktreeManagerError(f"legacy pool worktree must be detached at the configured pool base: {item.path}")
            target = pool_path(root, legacy_pool_slot(root, item.path) or 0)
            if target.exists() or target.is_symlink():
                raise WorktreeManagerError(f"relocation destination already exists: {target}")
            check_marker_name(root, pool_branch(legacy_pool_slot(root, item.path) or 0))
            validate_link_rebuild(root, item.path)
            destinations.append((item, target))
        pool_root(root).mkdir(parents=True, exist_ok=True)
        moved: list[tuple[Path, Path]] = []
        try:
            for item, target in destinations:
                git(root, "worktree", "move", str(item.path), str(target))
                moved.append((item.path, target))
                rebuild_links(root, target)
                sync_pool_slot(root, target)
        except WorktreeManagerError as exc:
            rollback_errors: list[str] = []
            for source, target in reversed(moved):
                try:
                    git(root, "worktree", "move", str(target), str(source))
                    rebuild_links(root, source)
                except WorktreeManagerError as rollback_exc:
                    rollback_errors.append(f"{source}: {rollback_exc}")
            if rollback_errors:
                raise WorktreeManagerError(f"relocation failed: {exc}; rollback failed: {'; '.join(rollback_errors)}") from exc
            raise WorktreeManagerError(f"relocation failed and was rolled back: {exc}") from exc
        print(f"Relocated {len(moved)} worktree(s) into {pool_root(root)}")


def audit(root, remote=False, runtime_checkout=None):
    base = pool_base(root)
    head = pool_base_sha(root, base)
    rows = status_rows(root, head)
    pulls = []
    if remote:
        from hosting import for_repository
        api = for_repository(root)
        branches = {(row.get('lease') or {}).get('branch') or row['branch'] for row in rows
                    if row['slot_state'] == 'registered' and row['state'] != 'available'
                    and ((row.get('lease') or {}).get('branch') or marker_slot(row['branch']) is None)}
        pulls = api.list_pulls(branches)
    for row in rows:
        if row['slot'] is None or row['slot_state'] != 'registered':
            continue
        target = Path(row['path'])
        lease = row.get('lease') or {}
        branch = lease.get('branch') or row['branch']
        row['outcome'] = 'idle' if row['state'] == 'available' else 'uncommitted' if row['changes'] else 'unpublished'
        if lease.get('pr') and not remote and not row['changes']:
            row['outcome']='pr-linked-not-probed'
        row['next_action'] = lease.get('next_action') or 'inspect the actual task scope'
        if runtime_checkout and (row['changes'] or not lease.get('lease_id')):
            try:
                row['product'] = recovery_report(root, target, runtime_checkout)
                if row['changes'] and not row['product'].get('source_changes'):
                    row['outcome'] = 'reproducible-artifacts'
            except WorktreeManagerError as error:
                row['runtime_blocker'] = str(error)
        if lease.get('hold'):
            row['outcome'] = 'human-hold'
            row['next_action'] = lease['hold']
            continue
        if row['changes']:
            continue
        matches = [p for p in pulls if (p.get('head', {}).get('ref') == branch
                   or p.get('head', {}).get('label') == branch)
                   and (p.get('head', {}).get('repo') or {}).get('full_name','').casefold() == api.repository.casefold()] if remote else []
        task_head=lease.get('closeout_commit',row['head']) if lease.get('release_phase') else row['head']
        exact = [p for p in matches if p['head']['sha'] == task_head]
        opened = [p for p in matches if p.get('state') == 'open']
        candidates = opened or exact
        if len(candidates) > 1:
            row.update(outcome='ambiguous-pr', next_action='resolve multiple matching PRs')
        elif candidates:
            p = candidates[0]
            row['pr'] = {'number': p['number'], 'merged': p.get('merged'), 'head': p['head']['sha'],
                         'base':p['base']['ref'], 'url':p['html_url']}
            row['outcome'] = ('merged-needs-release' if p.get('merged') else 'pr-open') if p['head']['sha']==task_head else 'source-diverged'
            row['next_action'] = 'verify delivery and recover task' if p.get('merged') else 'continue CI, review and delivery'
        elif row['state'] != 'available' and row['baseline'] == 'stale' and (lease.get('base')!=task_head or lease.get('closeout_commit')==task_head):
            row.update(outcome='integrated-needs-release', next_action='verify target history and recover task')
        elif lease.get('base')==task_head and not lease.get('closeout_commit') and not lease.get('pr'):
            row.update(outcome='acquired-not-delivered',next_action=lease.get('next_action','continue the acquired task'))
        elif lease.get('release_phase'):
            row.update(outcome='cleanup-incomplete', next_action='resume recorded release phase')
        if lease and not lease.get('lease_id'):
            row['legacy_lease'] = True
        if lease.get('last_error') and lease.get('release_phase'):
            row.update(outcome='cleanup-incomplete',next_action=lease['next_action'],last_error=lease['last_error'])
        elif 'no-merge' in lease.get('limits',[]) and not row['changes']:
            row.update(outcome='merge-deferred',next_action=lease.get('next_action','await explicit resumption of merge'))
    known={Path(row['path']) for row in rows}
    external=[]
    for item in parse_worktrees(root):
        if item.path in known:
            continue
        entry = {'path': str(item.path), 'head': item.head, 'branch': item.branch,
                 'next_action': 'prove source disposition and product resource ownership before retirement'}
        try:
            count = changes(item.path)
            entry.update(changes=count, outcome='external-uncommitted' if count else 'external-needs-outcome-proof')
        except (OSError, WorktreeManagerError, subprocess.SubprocessError) as error:
            entry.update(changes=None, outcome='external-unavailable', error=str(error),
                         next_action='inspect this external checkout in its owning environment and preserve its registration')
        external.append(entry)
    return {'schema':1, 'repo':str(root), 'pool_base_ref':base, 'pool_base_sha':head,
            'max_slots':int(os.environ.get('GEWUYOU_MAX_WORKTREE_SLOTS','8')),
            'slots':rows, 'external_worktrees':external,'remote_queried':remote}


def record_task(root, target, goal=None, limits=None, next_action=None, hold=None, clear_hold=False, evidence=None, clear_limits=None, hold_scope=None, hold_reference=None):
    if target not in {item.path for item in parse_worktrees(root)}:
        raise WorktreeManagerError('Record target must be a registered worktree of the selected repository')
    with manager_lock(root):
        leases = load_leases(root)
        slot, lease = task_state.current(target, leases)
        if not lease or lease['branch'] != git(target,'branch','--show-current'):
            raise WorktreeManagerError('Record requires the current acquired task')
        if clear_hold and (hold is not None or hold_scope is not None or hold_reference is not None):
            raise WorktreeManagerError('Clear hold separately from setting its reason or scope')
        if hold_scope is not None or hold_reference is not None:
            if hold_scope not in {'all', 'merge'} or not isinstance(hold_reference, str) or not hold_reference.strip():
                raise WorktreeManagerError('Hold scope requires all/merge and a direct authorization reference')
            if not isinstance(hold if hold is not None else lease.get('hold'), str) or not (hold if hold is not None else lease.get('hold')).strip():
                raise WorktreeManagerError('Hold scope requires a retained hold reason')
        if limits is not None or clear_limits:
            lease['limits']=sorted((set(lease.get('limits',[]))|set(limits or []))-set(clear_limits or []))
        if clear_limits and next_action is None:
            lease['next_action']='reconcile the actual diff, PR and CI before resuming the authorized delivery'
        for key, value in [('goal',goal),('next_action',next_action),('hold',hold),('evidence',evidence)]:
            if value is not None:
                lease[key] = value
        if hold is not None:
            # A replacement reason must not inherit a narrower previous scope.
            lease.pop('hold_scope', None)
            lease.pop('hold_reference', None)
        if hold_scope is not None:
            lease['hold_scope'] = hold_scope
            lease['hold_reference'] = hold_reference.strip()
        if clear_hold:
            for key in ('hold', 'hold_scope', 'hold_reference'):
                lease.pop(key, None)
        save_leases(root,leases)
        print(json.dumps({'status':'recorded','slot':slot,'task':lease},ensure_ascii=False))


def recover_tasks(root, numbers, execute, runtime_checkout=None, disposition_file=None, automatic=False):
    report = audit(root, remote=True, runtime_checkout=runtime_checkout)
    selected = {int(n) for n in numbers} if numbers else {r['slot'] for r in report['slots'] if r['slot']}
    if selected - {r['slot'] for r in report['slots']}:
        raise WorktreeManagerError('Recovery requested an unknown pool slot')
    results = []
    for row in report['slots']:
        if row['slot'] not in selected:
            continue
        target = Path(row['path'])
        lease = row.get('lease') or {}
        eligible = row.get('outcome') in ('merged-needs-release','integrated-needs-release','cleanup-incomplete')
        branch = lease.get('branch') or row['branch']
        if (disposition_file and len(selected) == 1 and row['slot_state'] == 'registered'
                and not row['changes'] and branch and marker_slot(branch) is None):
            eligible = True
            task_head = lease.get('closeout_commit') if lease.get('release_phase') else row['head']
            problems = disposition_problems(root, read_disposition(disposition_file), branch, task_head)
            if problems:
                if execute:
                    raise WorktreeManagerError('Disposition rejected: ' + '; '.join(problems))
                results.append({'slot':row['slot'],'before':row.get('outcome'),'action':'preserve',
                                'next_action':'correct the disposition file','disposition_problems':problems})
                continue
        idle_artifacts = (row.get('outcome') == 'reproducible-artifacts'
                          and marker_slot(row['branch']) == row['slot'] and not lease)
        result = {'slot':row['slot'],'before':row.get('outcome'),'action':'recover' if eligible or idle_artifacts else 'preserve',
                  'next_action':row.get('next_action')}
        if lease.get('last_error'):
            result['last_error'] = lease['last_error']
        if not execute and row.get('outcome') == 'unpublished' and result['action'] == 'preserve' and lease:
            base = pool_base(root)
            result['patches'] = patch_equivalence(root, row['head'], base)
            if result['patches'] == 'equivalent':
                result.update(
                    next_action=f'every patch of this branch is also in {base} under other commit ids. Equal patches do '
                                'not prove complete delivery: verify the replacement and scope, fill the empty fields, '
                                'then preview and execute with the disposition file',
                    disposition_template={'outcome':'superseded','branch':branch,'head':row['head'],
                                          'replacement':'','reason':'','evidence':''},
                    command=task_state.manager_command(root,'recover',row['slot'],'--disposition-file','<file.json>'))
            elif result['patches'] == 'undetermined':
                result['next_action'] = f'branch contains merge commits, so patches cannot be compared; inspect {base}..{branch}'
        if not execute or result['action'] == 'preserve':
            results.append(result)
            continue
        if lease.get('hold') or set(lease.get('limits',[])) & {'read-only','implement-only','prepare-only','no-cleanup'}:
            result.update(action='preserve', next_action='resolve the recorded task limit or hold')
            results.append(result)
            continue
        # Recheck before any mutation; an active task is never inferred from its age.
        with manager_lock(root):
            fresh = load_leases(root)
            if fresh.get(str(row['slot']), {}) != lease or git(target,'rev-parse','HEAD') != row['head']:
                raise WorktreeManagerError('Task changed during recovery; repeat audit')
            if not idle_artifacts and changes(target):
                raise WorktreeManagerError('Task has new uncommitted changes; preserve it')
            if not lease.get('lease_id') and not idle_artifacts:
                if not runtime_checkout:
                    raise WorktreeManagerError('Legacy task requires product-owned recovery before migration')
                legacy = dict(lease)
                lease.update(lease_id=uuid.uuid4().hex, checkout=str(target), legacy_origin=legacy,
                             branch=row['branch'], goal=lease.get('goal',row['branch']),
                             next_action='recover verified historical task')
                fresh[str(row['slot'])]=lease
                save_leases(root,fresh)
        if idle_artifacts:
            with task_state.command_guard(target,exclusive=True), manager_lock(root):
                if (str(row['slot']) in load_leases(root) or git(target,'rev-parse','HEAD')!=row['head']
                        or git(target,'branch','--show-current')!=row['branch']):
                    raise WorktreeManagerError('Idle artifact slot was acquired by another task; preserve it')
                current = pool_base_sha(root)
                slot = next((item for item in inspect_slots(root, current=current) if item.path == target), None)
                if slot is None:
                    raise WorktreeManagerError('Idle artifact slot is no longer registered')
                check_marker_restore(root, slot, pool_branch(slot.number), current)
                recovery_report(root,target,runtime_checkout,True)
                if changes(target):
                    raise WorktreeManagerError('Unknown files remain after artifact recovery')
                sync_pool_slot(root,target,head=current,refresh_links=True)
        else:
            if not lease.get('release_phase'):
                closeout(root,target)
            p=row.get('pr')
            proof = lease.get('delivery_proof', {})
            confirmation = proof.get('target') if lease.get('release_phase') in RECYCLE_PHASES else None
            release(root,target, None if p or disposition_file else confirmation or pool_base(root),
                    p['number'] if p else None,p['base'] if p else None,
                    runtime_checkout,disposition_file)
        result['action']='recovered'
        results.append(result)
    if not automatic:
        print(json.dumps({'schema':1,'executed':execute,'results':results},ensure_ascii=False,indent=2))
    return results


def end_check(root,target,remote=False):
    report=audit(root,remote)
    row=next((r for r in report['slots'] if r['path']==str(target)),None)
    receipts=git_common_dir(root)/(marker_prefix()+'-task-receipts')
    completed=[json.loads(p.read_text()) for p in receipts.glob('*.json') if p.is_file()]
    matching=[r for r in completed if r.get('checkout')==str(target)]
    done=bool(row and row['state']=='available' and not row.get('lease')
              and any(r.get('recycle_base')==row['head'] for r in matching))
    return {'schema':1,'complete':done,'state':'completed' if done else (row or {}).get('outcome','unmanaged'),
            'next_action':None if done else (row or {}).get('next_action','inspect task registration'),
            'receipt':sorted(matching,key=lambda r:r['completed_at'])[-1] if matching else None}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    from hosting import add_arguments
    add_arguments(parser)
    parser.add_argument('--harness', action='store_true', help='Explicit harness self-maintenance pool')
    parser.add_argument("--repo-dir", type=Path, help="Canonical repository root override")
    subparsers = parser.add_subparsers(dest="command", required=True)
    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("--json", action="store_true")
    doctor_parser = subparsers.add_parser("doctor")
    doctor_parser.add_argument("--json", action="store_true")
    acquire_parser = subparsers.add_parser("acquire")
    acquire_parser.add_argument("branch")
    acquire_parser.add_argument("--owner")
    acquire_parser.add_argument('--goal')
    acquire_parser.add_argument('--limit', action='append', choices=['read-only','implement-only','prepare-only','no-commit','no-push','no-pr','no-merge','no-cleanup'])
    closeout_parser = subparsers.add_parser("closeout")
    closeout_parser.add_argument("--worktree", type=Path, default=Path.cwd())
    release_parser = subparsers.add_parser("release")
    release_parser.add_argument("--worktree", type=Path, default=Path.cwd())
    release_parser.add_argument("--confirm-integrated")
    release_parser.add_argument("--merged-pr", type=int)
    release_parser.add_argument("--base")
    release_parser.add_argument('--runtime-checkout', type=Path)
    release_parser.add_argument('--disposition-file', type=Path, help=f'JSON object with {DISPOSITION_FIELDS}')
    audit_parser=subparsers.add_parser('audit')
    audit_parser.add_argument('--remote',action='store_true')
    audit_parser.add_argument('--json',action='store_true')
    audit_parser.add_argument('--runtime-checkout',type=Path)
    recover_parser=subparsers.add_parser('recover')
    recover_parser.add_argument('slots',nargs='*',type=int)
    execution=recover_parser.add_mutually_exclusive_group()
    execution.add_argument('--execute',action='store_true')
    execution.add_argument('--dry-run',action='store_true')
    recover_parser.add_argument('--runtime-checkout',type=Path)
    recover_parser.add_argument('--disposition-file',type=Path,help=f'one slot only; JSON object with {DISPOSITION_FIELDS}')
    record_parser=subparsers.add_parser('record')
    record_parser.add_argument('--worktree',type=Path,default=Path.cwd())
    record_parser.add_argument('--goal')
    record_parser.add_argument('--limit',dest='limits',action='append',choices=['read-only','implement-only','prepare-only','no-commit','no-push','no-pr','no-merge','no-cleanup'])
    record_parser.add_argument('--clear-limit',action='append',choices=['read-only','implement-only','prepare-only','no-commit','no-push','no-pr','no-merge','no-cleanup'])
    record_parser.add_argument('--next-action')
    record_parser.add_argument('--hold')
    record_parser.add_argument('--hold-scope',choices=['all','merge'])
    record_parser.add_argument('--hold-reference')
    record_parser.add_argument('--clear-hold',action='store_true')
    record_parser.add_argument('--evidence')
    end_parser=subparsers.add_parser('end-check')
    end_parser.add_argument('--worktree',type=Path,default=Path.cwd())
    end_parser.add_argument('--remote',action='store_true')
    repair_parser = subparsers.add_parser("repair")
    repair_parser.add_argument("--confirm", action="store_true")
    repair_parser.add_argument("slot")
    reconcile_parser = subparsers.add_parser("reconcile")
    reconcile_parser.add_argument("--confirm", action="store_true")
    reconcile_parser.add_argument("slots", nargs="*")
    relocate_parser = subparsers.add_parser("relocate")
    relocate_parser.add_argument("--confirm", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        from hosting import configure_arguments
        target = args.repo_dir or os.environ.get("GEWUYOU_PROJECT_ROOT")
        if not target:
            raise WorktreeManagerError("--repo-dir or GEWUYOU_PROJECT_ROOT is required")
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
        from workspace import resolve_project, configure_harness_environment
        try:
            selected = configure_harness_environment(target) if args.harness else resolve_project(target)
        except (OSError, ValueError) as error:
            raise WorktreeManagerError(str(error)) from error
        configure_arguments(args)
        if not os.environ.get("GEWUYOU_MARKER_PREFIX"):
            raise WorktreeManagerError("Select an adapter marker namespace before managing an existing pool")
        if hasattr(args, 'base') and args.base is None:
            args.base = os.environ.get('GEWUYOU_DEFAULT_BASE_BRANCH')
        if hasattr(args, 'runtime_checkout') and args.runtime_checkout is None:
            args.runtime_checkout = os.environ.get('GEWUYOU_RUNTIME_CHECKOUT')
        root = repo_root(selected)
        if args.command == "status":
            print_status(root, args.json)
        elif args.command == "doctor":
            print_status(root, args.json, doctor=True)
        elif args.command == "acquire":
            acquire(root, args.branch, args.owner,args.goal,args.limit)
        elif args.command == 'audit':
            print(json.dumps(audit(root,args.remote,args.runtime_checkout),ensure_ascii=False,indent=2))
        elif args.command == 'recover':
            recover_tasks(root,args.slots,args.execute,args.runtime_checkout,args.disposition_file)
        elif args.command == 'record':
            record_task(root,args.worktree.resolve(),args.goal,args.limits,args.next_action,args.hold,args.clear_hold,args.evidence,args.clear_limit,args.hold_scope,args.hold_reference)
        elif args.command == 'end-check':
            report=end_check(root,args.worktree.resolve(),args.remote)
            print(json.dumps(report,ensure_ascii=False,indent=2))
            return 0 if report['complete'] else 1
        elif args.command == "closeout":
            closeout(root, args.worktree.resolve())
        elif args.command == "release":
            if args.merged_pr is not None and (not args.base or args.merged_pr <= 0 or args.confirm_integrated):
                raise WorktreeManagerError('Provide a positive --merged-pr and --base, without --confirm-integrated')
            release(root, args.worktree.resolve(), args.confirm_integrated, args.merged_pr, args.base,args.runtime_checkout,args.disposition_file)
        elif args.command == "repair":
            try:
                number = int(args.slot)
            except ValueError as exc:
                raise WorktreeManagerError("repair slot must be numeric") from exc
            repair(root, number, args.confirm)
        elif args.command == "reconcile":
            reconcile(root, args.slots, args.confirm)
        else:
            relocate(root, args.confirm)
    except (WorktreeManagerError, Blocked, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    utf8_entry()
    raise SystemExit(main())
