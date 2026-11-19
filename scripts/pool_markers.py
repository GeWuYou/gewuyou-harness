"""Local branch names and release recovery identities for numbered worktrees."""

import re


MIN_POOL_SLOT = 1
MAX_POOL_SLOT = 99
MARKER = re.compile(r"(?:pool/|main-)([0-9]{2})")
RECYCLE_PHASES = ("resources-destroyed", "resources-cleared", "marker-restored")


def pool_branch(number):
    return f"pool/{number:02d}"


def legacy_branch(number):
    return f"main-{number:02d}"


def marker_slot(branch):
    match = MARKER.fullmatch(branch or "")
    if match and MIN_POOL_SLOT <= int(match[1]) <= MAX_POOL_SLOT:
        return int(match[1])
    return None


def reserved_task_branch(branch):
    name = branch.casefold()
    if name == "pool" or marker_slot(name) is not None:
        return True
    return name.startswith("pool/") and marker_slot("/".join(name.split("/")[:2])) is not None


def recycle_marker(number, lease):
    marker = lease.get("recycle_marker", legacy_branch(number))
    if marker not in (pool_branch(number), legacy_branch(number)):
        raise ValueError(f"Invalid recycle marker for slot {number:02d}")
    return marker
