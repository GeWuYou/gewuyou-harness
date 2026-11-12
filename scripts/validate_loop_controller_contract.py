#!/usr/bin/env python3
"""Validate generic multi-agent controller and worker contract invariants."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = REPO_ROOT / ".agents/skills"
OUTER_REQUIRED_FIELDS = frozenset(
    {
        "closeout_status",
        "continue",
        "loop_mode",
        "controller_state",
        "current_batch",
        "completed_batches",
        "pending_batches",
        "next_batch",
        "next_batch_prompt",
        "resume_prompt",
        "stop_reason",
        "acceptance",
        "consumed_budget",
        "remaining_budget",
        "scope_expanded",
        "risk_level",
        "recovery",
        "commit",
        "topology",
    }
)
TOPOLOGY_CONTROLLER_FIELDS = frozenset(
    {
        "topology_mode",
        "topology_revision",
        "dispatch_metadata",
        "node_id",
        "ready_nodes",
        "graph_blocked",
        "nodes",
        "current_node",
        "node_status",
        "status",
    }
)
WORKER_CONTROLLER_FIELDS = (OUTER_REQUIRED_FIELDS - {"commit"}) | TOPOLOGY_CONTROLLER_FIELDS | frozenset(
    {"complete", "stop_loop", "suspend_topic", "wait_for_user"}
)
WORKER_REQUIRED_FIELDS = frozenset(
    {"round_status", "implementation_result", "changed_scope", "commit", "validation_evidence", "risks", "blockers"}
)
RECOVERY_NONTERMINAL_STATES = frozenset(
    {"RECOVERY_REQUIRED", "RECOVERY_CONTEXT_RESTORED", "RECOVERY_COMPLETE", "RESUME_CURRENT_BATCH"}
)
RECOVERY_REQUIRED_FIELDS = frozenset(
    {
        "status",
        "resume_target",
        "current_batch_preserved",
        "pending_batches_preserved",
        "failed_batch_settled",
        "retry_exhausted",
        "repair_authority",
        "repair_eligible",
        "required_context",
    }
)
TOPOLOGY_NODE_FIELDS = frozenset(
    {"id", "objective", "depends_on", "owned_scope", "forbidden_scope", "validation", "status"}
)
TOPOLOGY_STATUSES = frozenset({"pending", "ready", "dispatched", "accepted", "blocked"})


@dataclass(frozen=True)
class Finding:
    scenario: str
    message: str

    def format(self) -> str:
        return f"{self.scenario}: {self.message}"


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def validate_worker_dispatch(dispatch: Mapping[str, Any], scenario: str) -> list[Finding]:
    findings: list[Finding] = []
    if not isinstance(dispatch.get("commit_authority", False), bool):
        findings.append(Finding(scenario, "worker commit_authority must be a boolean"))
    if dispatch.get("commit_authority") is True:
        if dispatch.get("explicit_commit_authorization") is not True:
            findings.append(Finding(scenario, "worker commit requires explicit dispatch authorization"))
        if dispatch.get("independent_task_worktree") is not True:
            findings.append(Finding(scenario, "worker commit requires an independent task worktree"))
    return findings


def _string_sequence(value: Any) -> bool:
    """Return whether value is a sequence of non-empty strings (but not a string)."""
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes)) and all(
        isinstance(item, str) and bool(item.strip()) for item in value
    )


def _scopes_overlap(left: str, right: str) -> bool:
    left_normalized = left.strip().rstrip("/\\")
    right_normalized = right.strip().rstrip("/\\")
    return left_normalized == right_normalized or left_normalized.startswith(
        right_normalized + "/"
    ) or right_normalized.startswith(left_normalized + "/")


def _topology_nodes(graph: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    nodes = graph.get("nodes", [])
    if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
        return []
    return [node for node in nodes if isinstance(node, Mapping)]


def topology_ready_nodes(graph: Mapping[str, Any]) -> tuple[str, ...]:
    """Return ready node ids whose hard dependencies have been accepted."""
    nodes = _topology_nodes(graph)
    by_id = {node.get("id"): node for node in nodes if isinstance(node.get("id"), str)}
    ready: list[str] = []
    for node in nodes:
        node_id = node.get("id")
        deps = node.get("depends_on", [])
        if node.get("status") in {"pending", "ready"} and _string_sequence(deps) and all(
            by_id.get(dep, {}).get("status") == "accepted" for dep in deps
        ):
            ready.append(node_id)
    return tuple(ready)


def _topology_dependents(graph: Mapping[str, Any], ancestor: str) -> set[str]:
    nodes = _topology_nodes(graph)
    dependents: set[str] = set()
    changed = True
    while changed:
        changed = False
        for node in nodes:
            node_id = node.get("id")
            deps = node.get("depends_on", [])
            if node_id == ancestor or not _string_sequence(deps):
                continue
            if ancestor in deps or dependents.intersection(deps):
                if isinstance(node_id, str) and node_id not in dependents:
                    dependents.add(node_id)
                    changed = True
    return dependents


def validate_topology_graph(graph: Mapping[str, Any], scenario: str) -> list[Finding]:
    """Validate the controller-owned hybrid-DAG shape and dependency graph."""
    findings: list[Finding] = []
    if graph.get("topology_mode") != "hybrid-dag":
        findings.append(Finding(scenario, "topology_mode must be hybrid-dag"))
    revision = graph.get("topology_revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        findings.append(Finding(scenario, "topology_revision must be a positive integer starting at 1"))
    raw_nodes = graph.get("nodes")
    if not isinstance(raw_nodes, Sequence) or isinstance(raw_nodes, (str, bytes)):
        return findings + [Finding(scenario, "topology nodes must be a sequence")]

    by_id: dict[str, Mapping[str, Any]] = {}
    for index, node in enumerate(raw_nodes):
        if not isinstance(node, Mapping):
            findings.append(Finding(scenario, f"topology node {index} must be an object"))
            continue
        missing = sorted(TOPOLOGY_NODE_FIELDS.difference(node))
        if missing:
            findings.append(Finding(scenario, f"topology node {index} is missing fields: {', '.join(missing)}"))
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            findings.append(Finding(scenario, f"topology node {index} requires a non-empty id"))
            continue
        if node_id in by_id:
            findings.append(Finding(scenario, f"topology node id is not unique: {node_id}"))
        by_id[node_id] = node
        deps = node.get("depends_on")
        if not _string_sequence(deps):
            findings.append(Finding(scenario, f"topology node {node_id} depends_on must be a string sequence"))
        else:
            if node_id in deps:
                findings.append(Finding(scenario, f"topology node {node_id} cannot depend on itself"))
            for dep in deps:
                if dep not in by_id and not any(
                    isinstance(candidate, Mapping) and candidate.get("id") == dep for candidate in raw_nodes
                ):
                    findings.append(Finding(scenario, f"topology node {node_id} has missing dependency {dep}"))
        for field in ("owned_scope", "forbidden_scope"):
            if not _string_sequence(node.get(field)):
                findings.append(Finding(scenario, f"topology node {node_id} {field} must be a string sequence"))
        if _string_sequence(node.get("owned_scope")) and _string_sequence(node.get("forbidden_scope")):
            if any(
                _scopes_overlap(owned, forbidden)
                for owned in node["owned_scope"]
                for forbidden in node["forbidden_scope"]
            ):
                findings.append(Finding(scenario, f"topology node {node_id} owned and forbidden scopes overlap"))
        if not isinstance(node.get("validation"), (str, Mapping, Sequence)) or isinstance(
            node.get("validation"), (bytes,)
        ):
            findings.append(Finding(scenario, f"topology node {node_id} validation must be declarative evidence"))
        if node.get("status") not in TOPOLOGY_STATUSES:
            findings.append(Finding(scenario, f"topology node {node_id} has an unknown status"))

    for node_id, node in by_id.items():
        deps = node.get("depends_on", ())
        if node.get("status") == "ready" and _string_sequence(deps) and any(
            by_id.get(dep, {}).get("status") != "accepted" for dep in deps
        ):
            findings.append(Finding(scenario, f"ready node {node_id} has unmet dependencies"))

    # DFS catches cycles even when a dependency appears later in the node list.
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            findings.append(Finding(scenario, f"topology dependency cycle includes {node_id}"))
            return
        if node_id in visited or node_id not in by_id:
            return
        visiting.add(node_id)
        deps = by_id[node_id].get("depends_on", [])
        if _string_sequence(deps):
            for dep in deps:
                visit(dep)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in by_id:
        visit(node_id)
    return findings


def validate_topology_dispatch(
    graph: Mapping[str, Any], dispatch: Mapping[str, Any] | Sequence[Mapping[str, Any]], scenario: str
) -> list[Finding]:
    """Validate ready-set dispatch, exclusive scopes, graph blocking, and revisions."""
    findings = validate_topology_graph(graph, scenario)
    if isinstance(dispatch, Mapping):
        revision = dispatch.get("topology_revision")
        dispatch_nodes = dispatch.get("nodes", [])
        graph_blocked = dispatch.get("graph_blocked") is True
    else:
        revision = None
        dispatch_nodes = dispatch
        graph_blocked = False
    expected_revision = graph.get("topology_revision")
    if revision is not None and revision != expected_revision:
        findings.append(Finding(scenario, "dispatch topology_revision does not match the controller graph"))
    if not isinstance(dispatch_nodes, Sequence) or isinstance(dispatch_nodes, (str, bytes)):
        return findings + [Finding(scenario, "dispatch nodes must be a sequence")]

    ready = set(topology_ready_nodes(graph))
    by_id = {node.get("id"): node for node in _topology_nodes(graph)}
    selected: list[Mapping[str, Any]] = []
    selected_ids: set[str] = set()
    for item in dispatch_nodes:
        if not isinstance(item, Mapping):
            findings.append(Finding(scenario, "dispatch node must be an object"))
            continue
        node_id = item.get("node_id", item.get("id"))
        if not isinstance(node_id, str) or node_id in selected_ids:
            findings.append(Finding(scenario, f"dispatch node id is missing or duplicated: {node_id}"))
            continue
        item_revision = item.get("topology_revision", revision)
        if item_revision != expected_revision:
            findings.append(Finding(scenario, f"dispatch node {node_id} has stale or missing topology_revision"))
        selected_ids.add(node_id)
        node = by_id.get(node_id)
        if node is None:
            findings.append(Finding(scenario, f"dispatch references unknown node {node_id}"))
            continue
        if node_id not in ready:
            findings.append(Finding(scenario, f"dispatch node {node_id} has unmet dependencies or is not pending"))
        selected.append(node)
    for index, left in enumerate(selected):
        left_scope = set(left.get("owned_scope", ()))
        for right in selected[index + 1 :]:
            overlap = {
                (left_path, right_path)
                for left_path in left_scope
                for right_path in right.get("owned_scope", ())
                if _scopes_overlap(left_path, right_path)
            }
            if overlap:
                findings.append(Finding(scenario, "ready dispatch write scopes overlap"))
        if left.get("depends_on", ()) and set(left["depends_on"]).intersection(selected_ids):
            findings.append(Finding(scenario, "same-wave dispatch contains dependent nodes"))
    unresolved = [node for node in _topology_nodes(graph) if node.get("status") in {"pending", "blocked"}]
    active_dispatch = any(node.get("status") == "dispatched" for node in _topology_nodes(graph))
    if unresolved and not ready and not active_dispatch:
        if selected or not graph_blocked:
            findings.append(Finding(scenario, "graph_blocked must be recorded when pending nodes have no ready nodes"))
    elif graph_blocked:
        findings.append(Finding(scenario, "graph_blocked is only valid when pending nodes have no ready nodes"))
    return findings


def validate_topology_recovery(
    before: Mapping[str, Any], after: Mapping[str, Any], current_node: str, scenario: str
) -> list[Finding]:
    """Ensure failed-node recovery preserves the node, graph revision, and pending dependents."""
    findings = validate_topology_graph(before, scenario) + validate_topology_graph(after, scenario)
    if before.get("topology_revision") != after.get("topology_revision"):
        findings.append(Finding(scenario, "recovery must preserve topology_revision"))
    before_nodes = {node.get("id"): node for node in _topology_nodes(before)}
    after_nodes = {node.get("id"): node for node in _topology_nodes(after)}
    if current_node not in before_nodes or current_node not in after_nodes:
        return findings + [Finding(scenario, "recovery must preserve the current node")]
    if before_nodes != after_nodes:
        findings.append(Finding(scenario, "recovery must preserve all node identities, definitions, and statuses until retry/settle"))
    if after_nodes[current_node].get("status") != before_nodes[current_node].get("status"):
        findings.append(Finding(scenario, "recovery must preserve current node status until retry/settle"))
    for dependent in _topology_dependents(before, current_node):
        if after_nodes.get(dependent, {}).get("status") != "pending":
            findings.append(Finding(scenario, f"dependent node {dependent} must remain pending during recovery"))
    return findings


def validate_worker_handoff(worker: Mapping[str, Any], scenario: str) -> list[Finding]:
    findings = [
        Finding(scenario, f"worker cannot emit controller-owned field {field!r}")
        for field in sorted(WORKER_CONTROLLER_FIELDS.intersection(worker))
    ]
    missing = sorted(WORKER_REQUIRED_FIELDS.difference(worker))
    if missing:
        findings.append(Finding(scenario, f"worker evidence is missing fields: {', '.join(missing)}"))
    if not isinstance(worker.get("round_status"), str) or worker["round_status"] not in {
        "completed", "blocked", "retry_needed", "retry_exhausted"
    }:
        findings.append(Finding(scenario, "worker round_status is invalid"))
    if not isinstance(worker.get("implementation_result"), str):
        findings.append(Finding(scenario, "worker implementation_result must be a summary string"))
    if not _string_sequence(worker.get("changed_scope")):
        findings.append(Finding(scenario, "worker changed_scope must be a sequence of paths"))
    for field in ("risks", "blockers"):
        if not isinstance(worker.get(field), Sequence) or isinstance(worker[field], (str, bytes)):
            findings.append(Finding(scenario, f"worker {field} must be a sequence"))
    commit = worker.get("commit")
    if not isinstance(commit, Mapping) or not isinstance(commit.get("created"), bool):
        findings.append(Finding(scenario, "worker commit must record a boolean created flag"))
    elif commit["created"] and (not commit.get("sha") or not commit.get("title")):
        findings.append(Finding(scenario, "created worker commit requires SHA and title evidence"))
    evidence = worker.get("validation_evidence")
    if (
        not isinstance(evidence, Mapping)
        or not isinstance(evidence.get("status"), str)
        or evidence["status"] not in {"passed", "failed", "not_run"}
    ):
        findings.append(Finding(scenario, "worker validation_evidence requires a valid status"))
    elif not isinstance(evidence.get("commands"), Sequence) or isinstance(evidence["commands"], (str, bytes)):
        findings.append(Finding(scenario, "worker validation commands must be a sequence"))
    context = worker.get("required_context")
    if context is not None and not isinstance(context, Mapping):
        findings.append(Finding(scenario, "worker required_context must be an object"))
    if worker.get("round_status") == "retry_exhausted" and (
        not isinstance(context, Mapping) or not {"failed_round", "evidence"}.issubset(context)
    ):
        findings.append(Finding(scenario, "retry exhaustion requires the failed round and evidence"))
    suggested = worker.get("suggested_follow_up")
    if suggested is not None and not isinstance(suggested, Mapping):
        findings.append(Finding(scenario, "suggested_follow_up must be an advisory object"))
    return findings


def valid_worker_evidence() -> dict[str, Any]:
    """Representative worker evidence with no controller authority."""
    return {
        "round_status": "completed",
        "implementation_result": "Completed the owned slice",
        "changed_scope": ["scripts/validate_loop_controller_contract.py"],
        "commit": {"created": False, "sha": None, "title": None},
        "validation_evidence": {"status": "passed", "commands": ["validate"]},
        "risks": [],
        "blockers": [],
    }


def validate_checkpoint(checkpoint: Mapping[str, Any], scenario: str) -> list[Finding]:
    required = {
        "current_phase",
        "changed_files",
        "last_validation",
        "next_action",
        "can_continue",
        "estimated_remaining_minutes",
        "eta_confidence",
        "risks_or_blockers",
    }
    missing = sorted(required.difference(checkpoint))
    return [Finding(scenario, f"checkpoint is missing fields: {', '.join(missing)}")] if missing else []


def validate_controller_transition(controller: Mapping[str, Any], scenario: str) -> list[Finding]:
    findings: list[Finding] = []
    source = controller.get("source_state")
    target = controller.get("target_state")
    pending = controller.get("pending_batches", [])
    acceptance_passed = controller.get("acceptance_passed", False)

    if source == "SETTLE":
        expected = "ADVANCE" if pending else "ACCEPTANCE_CHECK"
        if target != expected:
            findings.append(Finding(scenario, f"SETTLE must transition to {expected} for the current pending set"))
    if target == "COMPLETE":
        if pending:
            findings.append(Finding(scenario, "controller cannot complete while pending batches remain"))
        if source != "ACCEPTANCE_CHECK" or acceptance_passed is not True:
            findings.append(Finding(scenario, "COMPLETE requires a passed ACCEPTANCE_CHECK"))
    if target == "BLOCKED" and not controller.get("stop_reason"):
        findings.append(Finding(scenario, "BLOCKED requires an explicit stop_reason"))
    if target == "END":
        findings.append(Finding(scenario, "END is not a controller state"))
    if source == "RECOVERY_COMPLETE" and target != "RESUME_CURRENT_BATCH":
        findings.append(Finding(scenario, "RECOVERY_COMPLETE must transition to RESUME_CURRENT_BATCH"))
    if source == "RESUME_CURRENT_BATCH" and target != "DISPATCH":
        findings.append(Finding(scenario, "RESUME_CURRENT_BATCH must transition to DISPATCH"))
    if source in RECOVERY_NONTERMINAL_STATES and target in {"COMPLETE", "END"}:
        findings.append(Finding(scenario, f"{source} is non-terminal"))
    return findings


def validate_controller_path(states: Sequence[str], scenario: str) -> list[Finding]:
    required = ("RECOVERY_COMPLETE", "RESUME_CURRENT_BATCH", "DISPATCH")
    findings: list[Finding] = []
    for index, state in enumerate(states):
        if state == "RECOVERY_COMPLETE" and tuple(states[index : index + len(required)]) != required:
            findings.append(Finding(scenario, "recovery completion must resume and dispatch the current batch"))
    return findings


def validate_outer_closeout(closeout: Mapping[str, Any], scenario: str) -> list[Finding]:
    findings: list[Finding] = []
    missing = sorted(OUTER_REQUIRED_FIELDS.difference(closeout))
    if missing:
        findings.append(Finding(scenario, f"controller closeout is missing fields: {', '.join(missing)}"))

    if closeout.get("closeout_status") == "retry_exhausted":
        findings.append(Finding(scenario, "retry_exhausted is recovery evidence, not a closeout status"))
    if closeout.get("controller_state") == "COMPLETE":
        acceptance = closeout.get("acceptance")
        if closeout.get("pending_batches"):
            findings.append(Finding(scenario, "COMPLETE closeout requires no pending batches"))
        if not isinstance(acceptance, Mapping) or acceptance.get("status") != "passed":
            findings.append(Finding(scenario, "COMPLETE closeout requires passed acceptance"))

    topology = closeout.get("topology")
    if not isinstance(topology, Mapping):
        findings.append(Finding(scenario, "controller closeout topology must be an object"))
    else:
        missing_topology = sorted(
            {"topology_mode", "topology_revision", "nodes", "ready_nodes", "graph_blocked"}.difference(topology)
        )
        if missing_topology:
            findings.append(
                Finding(scenario, f"topology is missing fields: {', '.join(missing_topology)}")
            )
        findings.extend(validate_topology_graph(topology, scenario))

        ready_nodes = topology.get("ready_nodes")
        if not _string_sequence(ready_nodes):
            findings.append(Finding(scenario, "topology ready_nodes must be a sequence of non-empty strings"))
        else:
            node_ids = {node.get("id") for node in _topology_nodes(topology)}
            unknown_ready = sorted(set(ready_nodes).difference(node_ids))
            if unknown_ready:
                findings.append(
                    Finding(scenario, f"topology ready_nodes references unknown nodes: {', '.join(unknown_ready)}")
                )
            if len(set(ready_nodes)) != len(ready_nodes):
                findings.append(Finding(scenario, "topology ready_nodes must not contain duplicates"))
            expected_ready = set(topology_ready_nodes(topology))
            if set(ready_nodes) != expected_ready:
                findings.append(
                    Finding(
                        scenario,
                        "topology ready_nodes must match pending/ready nodes whose dependencies are accepted",
                    )
                )

        graph_blocked = topology.get("graph_blocked")
        if not isinstance(graph_blocked, bool):
            findings.append(Finding(scenario, "topology graph_blocked must be a boolean"))
        else:
            unresolved = [
                node for node in _topology_nodes(topology) if node.get("status") in {"pending", "blocked"}
            ]
            active_dispatch = any(node.get("status") == "dispatched" for node in _topology_nodes(topology))
            expected_blocked = bool(unresolved and not topology_ready_nodes(topology) and not active_dispatch)
            if graph_blocked != expected_blocked:
                findings.append(
                    Finding(
                        scenario,
                        "topology graph_blocked must reflect unresolved nodes with no ready or dispatched node",
                    )
                )

    recovery = closeout.get("recovery")
    if not isinstance(recovery, Mapping):
        findings.append(Finding(scenario, "controller closeout recovery must be an object"))
        return findings
    missing_recovery = sorted(RECOVERY_REQUIRED_FIELDS.difference(recovery))
    if missing_recovery:
        findings.append(Finding(scenario, f"recovery is missing fields: {', '.join(missing_recovery)}"))
    if recovery.get("status") == "required":
        context = recovery.get("required_context")
        if not isinstance(context, Mapping) or not {"failed_round", "evidence"}.issubset(context):
            findings.append(Finding(scenario, "required recovery must preserve failed_round and evidence"))
        if recovery.get("resume_target") != "RESUME_CURRENT_BATCH":
            findings.append(Finding(scenario, "required recovery must target RESUME_CURRENT_BATCH"))
        if recovery.get("current_batch_preserved") is not True or recovery.get("pending_batches_preserved") is not True:
            findings.append(Finding(scenario, "required recovery must preserve current and pending batches"))
        if recovery.get("failed_batch_settled") is not False:
            findings.append(Finding(scenario, "required recovery must keep the failed batch unsettled"))
    return findings


def validate_skill_contracts(skill_root: Path = SKILL_ROOT) -> list[Finding]:
    """Check discoverable local contract routes, independently of prose placement.

    Required authorities must be reachable from each entrypoint through explicit
    Markdown links. Validate link targets while traversing these skill packages;
    do not load arbitrary repository documents or require headings/wording.
    Behavioral invariants are exercised by run_validation and its regression tests.
    """
    batch = skill_root / "gewuyou-multi-agent-batch"
    loop = skill_root / "gewuyou-multi-agent-loop"
    task = skill_root / "gewuyou-multi-agent-task"
    worker = batch / "references/worker-contract.md"
    topology = batch / "references/topology-contract.md"
    routes = {
        batch / "SKILL.md": {worker, topology},
        loop / "SKILL.md": {
            worker, topology,
            loop / "references/orchestration-details.md",
            loop / "references/output-contract.md",
            loop / "references/topic-completion-loop.md",
            loop / "references/checkpoint-loop.md",
        },
        task / "SKILL.md": {worker},
    }
    packages = tuple(path.resolve() for path in (batch, loop, task))
    findings: list[Finding] = []
    forbidden_fragments = ("graft" + "-boot", "graft" + "-task-closeout", "graft" + "-lessons", "ai" + "-plan")
    for entry, required in routes.items():
        scenario = entry.parent.name
        seen: set[Path] = set()
        pending = [entry.resolve()]
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            if not path.is_file():
                findings.append(Finding(scenario, f"missing skill contract: {path}"))
                continue
            content = read_text(path)
            if not content.strip():
                findings.append(Finding(scenario, f"empty skill contract: {path}"))
            for fragment in forbidden_fragments:
                if fragment in content.lower():
                    findings.append(Finding(scenario, f"{path.name} retains forbidden dependency {fragment}"))
            # These maintained references use ordinary inline Markdown links.
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", content):
                target = target.strip().strip("<>").split("#", 1)[0]
                if not target or re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                    continue
                linked = (path.parent / target).resolve()
                if not linked.is_file():
                    findings.append(Finding(scenario, f"broken contract link from {path.name}: {target}"))
                elif linked.suffix == ".md" and any(linked.is_relative_to(package) for package in packages):
                    pending.append(linked)
        for authority in sorted(required):
            if authority.resolve() not in seen:
                findings.append(Finding(scenario, f"required contract is not reachable: {authority}"))
    return findings


def valid_closeout(*, recovery_required: bool = False) -> dict[str, Any]:
    return {
        "closeout_status": "recovery_handoff" if recovery_required else "completed",
        "continue": False,
        "loop_mode": "topic-completion-loop",
        "controller_state": "RECOVERY_REQUIRED" if recovery_required else "COMPLETE",
        "current_batch": "slice-a",
        "completed_batches": [] if recovery_required else ["slice-a"],
        "pending_batches": ["slice-a"] if recovery_required else [],
        "next_batch": None,
        "next_batch_prompt": None,
        "resume_prompt": "resume slice-a" if recovery_required else None,
        "stop_reason": None,
        "acceptance": {"status": "failed" if recovery_required else "passed", "commands": ["validate"], "note": None},
        "commit": {"created": False, "sha": None, "title": None},
        "consumed_budget": {"rounds": 1, "files_changed": 1, "commits": 0, "runtime_minutes": 1},
        "remaining_budget": {"rounds": 1, "files_changed": 3, "commits": 0, "runtime_minutes": 10},
        "scope_expanded": False,
        "risk_level": "low",
        "recovery": {
            "status": "required" if recovery_required else "none",
            "resume_target": "RESUME_CURRENT_BATCH" if recovery_required else None,
            "current_batch_preserved": True,
            "pending_batches_preserved": True,
            "failed_batch_settled": not recovery_required,
            "retry_exhausted": recovery_required,
            "repair_authority": "outer-controller" if recovery_required else None,
            "repair_eligible": False,
            "required_context": {"failed_round": {}, "evidence": {}},
        },
        "topology": topology_graph(
            [
                topology_node(
                    "slice-a",
                    owned_scope=("scripts/validate_loop_controller_contract.py",),
                    status="dispatched" if recovery_required else "accepted",
                )
            ]
        )
        | {"ready_nodes": [], "graph_blocked": False},
    }


def topology_node(
    node_id: str,
    *,
    depends_on: Sequence[str] = (),
    owned_scope: Sequence[str] = (),
    status: str = "pending",
) -> dict[str, Any]:
    """Build a compact fixture in the controller-owned topology schema."""
    return {
        "id": node_id,
        "objective": f"objective for {node_id}",
        "depends_on": list(depends_on),
        "owned_scope": list(owned_scope),
        "forbidden_scope": [],
        "validation": ["python3 scripts/validate_loop_controller_contract.py"],
        "status": status,
    }


def topology_graph(nodes: Sequence[Mapping[str, Any]], revision: int = 1) -> dict[str, Any]:
    return {"topology_mode": "hybrid-dag", "topology_revision": revision, "nodes": list(nodes)}


def run_validation() -> tuple[list[Finding], set[str]]:
    findings = validate_skill_contracts()
    expected_invalid: set[str] = set()

    def reject(scenario: str, result: list[Finding]) -> None:
        expected_invalid.add(scenario)
        if not result:
            findings.append(Finding("regression", f"invalid scenario was accepted: {scenario}"))

    reject("worker-controller-field", validate_worker_handoff(valid_worker_evidence() | {"next_batch": "slice-b"}, "worker-controller-field"))
    reject(
        "worker-controller-state",
        validate_worker_handoff(valid_worker_evidence() | {"controller_state": "COMPLETE"}, "worker-controller-state"),
    )
    reject(
        "worker-completed-batches",
        validate_worker_handoff(valid_worker_evidence() | {"completed_batches": ["slice-a"]}, "worker-completed-batches"),
    )
    for topology_field, value in (
        ("topology", {}),
        ("topology_mode", "hybrid-dag"),
        ("topology_revision", 1),
        ("dispatch_metadata", {"node_id": "slice-a", "topology_revision": 1}),
        ("node_id", "slice-a"),
        ("ready_nodes", ["slice-a"]),
        ("graph_blocked", False),
        ("nodes", []),
        ("current_node", "slice-a"),
        ("node_status", "ready"),
        ("status", "accepted"),
    ):
        reject(
            f"worker-topology-{topology_field}",
            validate_worker_handoff(valid_worker_evidence() | {topology_field: value}, f"worker-topology-{topology_field}"),
        )
    reject(
        "worker-commit-without-worktree",
        validate_worker_dispatch(
            {"commit_authority": True, "explicit_commit_authorization": True, "independent_task_worktree": False},
            "worker-commit-without-worktree",
        ),
    )
    reject(
        "settle-skips-advance",
        validate_controller_transition(
            {"source_state": "SETTLE", "target_state": "ACCEPTANCE_CHECK", "pending_batches": ["slice-b"]},
            "settle-skips-advance",
        ),
    )
    reject(
        "complete-before-acceptance",
        validate_controller_transition(
            {"source_state": "SETTLE", "target_state": "COMPLETE", "pending_batches": [], "acceptance_passed": False},
            "complete-before-acceptance",
        ),
    )
    reject(
        "recovery-skips-resume",
        validate_controller_path(("RECOVERY_COMPLETE", "WAIT"), "recovery-skips-resume"),
    )
    incomplete_checkpoint = {"current_phase": "working", "can_continue": True}
    reject("checkpoint-missing-fields", validate_checkpoint(incomplete_checkpoint, "checkpoint-missing-fields"))
    missing_topology = valid_closeout()
    missing_topology.pop("topology")
    reject("closeout-missing-topology", validate_outer_closeout(missing_topology, "closeout-missing-topology"))
    malformed_topology = valid_closeout()
    malformed_topology["topology"] = {
        "topology_mode": "legacy",
        "topology_revision": 0,
        "nodes": [],
        "ready_nodes": ["missing"],
        "graph_blocked": "yes",
    }
    reject(
        "closeout-invalid-topology",
        validate_outer_closeout(malformed_topology, "closeout-invalid-topology"),
    )
    exhausted = valid_closeout(recovery_required=True)
    exhausted["closeout_status"] = "retry_exhausted"
    reject("retry-exhausted-terminal", validate_outer_closeout(exhausted, "retry-exhausted-terminal"))

    # Hybrid-DAG topology regression fixtures.
    flat_graph = topology_graph(
        [
            topology_node("root-a", owned_scope=("backend/api/openapi.yaml",), status="ready"),
            topology_node("root-b", owned_scope=("scripts/validate_loop_controller_contract.py",), status="ready"),
        ]
    )
    missing_dependency = topology_graph(
        [topology_node("dependent", depends_on=("missing",), status="pending")]
    )
    reject("topology-missing-dependency", validate_topology_graph(missing_dependency, "topology-missing-dependency"))
    reject(
        "topology-self-edge",
        validate_topology_graph(
            topology_graph([topology_node("self", depends_on=("self",), status="pending")]), "topology-self-edge"
        ),
    )
    reject(
        "topology-cycle",
        validate_topology_graph(
            topology_graph(
                [
                    topology_node("cycle-a", depends_on=("cycle-b",), status="pending"),
                    topology_node("cycle-b", depends_on=("cycle-a",), status="pending"),
                ]
            ),
            "topology-cycle",
        ),
    )
    unmet_dependency = topology_graph(
        [
            topology_node("prerequisite", owned_scope=("docs/README.md",), status="pending"),
            topology_node("premature", depends_on=("prerequisite",), owned_scope=("README.md",), status="ready"),
        ]
    )
    reject(
        "topology-unmet-dependency",
        validate_topology_dispatch(
            unmet_dependency,
            {"topology_revision": 1, "nodes": [{"node_id": "premature"}]},
            "topology-unmet-dependency",
        ),
    )
    overlapping_roots = topology_graph(
        [
            topology_node("overlap-a", owned_scope=("shared/file.py",), status="ready"),
            topology_node("overlap-b", owned_scope=("shared/file.py",), status="ready"),
        ]
    )
    reject(
        "topology-overlapping-ready-scopes",
        validate_topology_dispatch(
            overlapping_roots,
            {
                "topology_revision": 1,
                "nodes": [{"node_id": "overlap-a"}, {"node_id": "overlap-b"}],
            },
            "topology-overlapping-ready-scopes",
        ),
    )
    blocked_graph = topology_graph(
        [
            topology_node("blocked", status="blocked"),
            topology_node("waiter", depends_on=("blocked",), status="pending"),
        ]
    )
    active_wait_graph = topology_graph(
        [
            topology_node("active", status="dispatched"),
            topology_node("active-dependent", depends_on=("active",), status="pending"),
        ]
    )
    reject(
        "topology-graph-blocked-without-marker",
        validate_topology_dispatch(
            blocked_graph,
            {"topology_revision": 1, "nodes": []},
            "topology-graph-blocked-without-marker",
        ),
    )
    reject(
        "topology-stale-dispatch",
        validate_topology_dispatch(
            flat_graph,
            {"topology_revision": 2, "nodes": [{"node_id": "root-a"}]},
            "topology-stale-dispatch",
        ),
    )
    recovery_before = topology_graph(
        [
            topology_node("failed-current", owned_scope=("backend/internal",), status="dispatched"),
            topology_node("dependent", depends_on=("failed-current",), owned_scope=("backend/api",), status="pending"),
            topology_node("transitive", depends_on=("dependent",), owned_scope=("frontend/src",), status="pending"),
        ]
    )
    recovery_after = topology_graph(
        [
            topology_node("failed-current", owned_scope=("backend/internal",), status="dispatched"),
            topology_node("dependent", depends_on=("failed-current",), owned_scope=("backend/api",), status="pending"),
            topology_node("transitive", depends_on=("dependent",), owned_scope=("frontend/src",), status="pending"),
        ]
    )
    reject(
        "topology-recovery-unlocks-dependent",
        validate_topology_recovery(
            recovery_before,
            {
                **recovery_after,
                "nodes": [
                    recovery_after["nodes"][0],
                    {**recovery_after["nodes"][1], "status": "ready"},
                    recovery_after["nodes"][2],
                ],
            },
            "failed-current",
            "topology-recovery-unlocks-dependent",
        ),
    )

    valid_results = (
        validate_worker_dispatch({"commit_authority": False}, "valid-default-no-commit"),
        validate_worker_dispatch(
            {"commit_authority": True, "explicit_commit_authorization": True, "independent_task_worktree": True},
            "valid-authorized-commit",
        ),
        validate_worker_handoff(valid_worker_evidence() | {"suggested_follow_up": {"candidate": "slice-b"}}, "valid-advisory"),
        validate_controller_transition(
            {"source_state": "SETTLE", "target_state": "ADVANCE", "pending_batches": ["slice-b"]},
            "valid-advance",
        ),
        validate_controller_transition(
            {"source_state": "SETTLE", "target_state": "ACCEPTANCE_CHECK", "pending_batches": []},
            "valid-acceptance-entry",
        ),
        validate_controller_transition(
            {
                "source_state": "ACCEPTANCE_CHECK",
                "target_state": "COMPLETE",
                "pending_batches": [],
                "acceptance_passed": True,
            },
            "valid-complete",
        ),
        validate_controller_path(
            ("RECOVERY_COMPLETE", "RESUME_CURRENT_BATCH", "DISPATCH", "WAIT"), "valid-recovery"
        ),
        validate_outer_closeout(valid_closeout(), "valid-closeout"),
        validate_outer_closeout(valid_closeout(recovery_required=True), "valid-recovery-closeout"),
        validate_topology_graph(flat_graph, "valid-flat-dag"),
        validate_topology_dispatch(
            flat_graph,
            {
                "topology_revision": 1,
                "nodes": [{"node_id": "root-a"}, {"node_id": "root-b"}],
            },
            "valid-independent-roots-co-dispatch",
        ),
        validate_topology_dispatch(
            blocked_graph,
            {"topology_revision": 1, "nodes": [], "graph_blocked": True},
            "valid-graph-blocked",
        ),
        validate_topology_dispatch(
            active_wait_graph,
            {"topology_revision": 1, "nodes": []},
            "valid-active-dispatch-wait",
        ),
        validate_topology_recovery(recovery_before, recovery_after, "failed-current", "valid-recovery-topology"),
    )
    for result in valid_results:
        findings.extend(result)
    return findings, expected_invalid


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate multi-agent loop controller contracts.")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()

    findings, _expected_invalid = run_validation()
    if args.format == "json":
        print(json.dumps({"ok": not findings, "findings": [item.format() for item in findings]}, indent=2))
    elif findings:
        print("Loop controller contract validation failed:", file=sys.stderr)
        for finding in findings:
            print(f"- {finding.format()}", file=sys.stderr)
    else:
        print("Loop controller contract validation passed")
    return 1 if findings else 0


if __name__ == "__main__":
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
