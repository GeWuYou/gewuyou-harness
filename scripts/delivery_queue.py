#!/usr/bin/env python3
"""Local single-admission delivery queue. Remote writes stay in owning tools."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, UTC
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from urllib.parse import urlsplit

from hosting import Blocked, for_repository, add_arguments, configure_arguments
from task_state import atomic_json, common, current, read
from workspace import load_workspace, member_for, select_checkout, resolve_harness_checkout
import merge_pr
from platform_support import file_lock, utf8_entry

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 2
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")
TERMINAL = {"done", "removed"}
ACTIONS = {"notify", "implement", "publish", "merge", "cleanup", "cancel-merge-ci"}
RESTRICTED = {"read-only", "plan-only", "prepare-only", "implement-only", "no-commit", "no-push", "no-pr", "no-publication"}


def now():
    return datetime.now(UTC).isoformat()


def require(condition, message):
    if not condition:
        raise Blocked(message)


def identity(value):
    require(isinstance(value, str) and ID.fullmatch(value), "Invalid queue/task identifier")
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    require(result.returncode == 0, "Git identity/history unavailable; preserve task and inspect checkout")
    return result.stdout.strip()


def origin_key(value):
    """Pin the configured remote including host/port; don't infer equivalent servers."""
    require(isinstance(value, str) and value, "Explicit origin identity required")
    if "://" in value:
        parsed = urlsplit(value)
        require(parsed.hostname and not parsed.password and not parsed.query and not parsed.fragment and
                (parsed.scheme == "ssh" or not parsed.username), "Store credential-free origin identity only")
    return value.rstrip("/").removesuffix(".git").casefold()


def target_info(target, check_task=True, allow_released=False):
    """Resolve a member through its adapter, or explicitly this harness itself."""
    require(isinstance(target, dict), "An explicit target is required")
    require(Path(target["checkout"]).is_absolute(), "Use an explicit absolute checkout")
    root = Path(target["checkout"]).resolve(strict=True)
    require(Path(git(root, "rev-parse", "--show-toplevel")).resolve() == root, "Select the Git root")
    kind = target.get("kind")
    if kind == "member":
        require(target.get("workspace") and target.get("member"), "Member target requires explicit workspace/member identity")
        ws = load_workspace(target["workspace"])
        selected = select_checkout(ws, member_for(ws, target.get("member")).name, str(root))
        member = member_for(selected, target.get("member"))
        namespace = selected.marker_prefix
        require(member.path == root, "Adapter checkout mismatch")
        _, lease = current(root, read(root, namespace))
        require((lease and lease.get("lease_id") == target.get("lease_id")) or (lease is None and allow_released), "Task lease missing or reused")
        require(not lease or lease.get("checkout") == str(root), "Task checkout mismatch")
        limits = list((lease or {}).get("limits", []))
        hold = (lease or {}).get("hold")
        hold_scope = (lease or {}).get("hold_scope", "all")
        hold_reference = (lease or {}).get("hold_reference")
    elif kind == "harness":
        require(resolve_harness_checkout(root) == root, "Harness target must belong to this harness Git repository")
        _, lease = current(root, read(root, 'harness'))
        namespace = 'harness' if lease or target.get('lease_id') else None
        if namespace:
            require((lease and lease.get('lease_id') == target.get('lease_id')) or
                    (lease is None and allow_released), 'Task lease missing or reused')
            require(not lease or lease.get('checkout') == str(root), 'Task checkout mismatch')
        limits = list((lease or {}).get('limits', []))
        hold = (lease or {}).get('hold')
        hold_scope = (lease or {}).get('hold_scope', 'all')
        hold_reference = (lease or {}).get('hold_reference')
    else:
        raise Blocked("Target kind must be member or harness; no inferred sibling repository")
    require(origin_key(git(root, "remote", "get-url", "origin")) == origin_key(target["origin"]), "Origin host/repository changed")
    settings = selected.data['members'][member.name].get('hosting', {}) if kind == 'member' else target.get('hosting')
    api = for_repository(root, **({'settings': settings} if settings is not None else {}))
    if target.get('hosting') and any(api.identity().get(k) != v for k,v in target['hosting'].items()):
        raise Blocked('Queue hosting identity changed')
    require(api.repository.casefold() == target["repository"].casefold(), "Origin repository changed")
    branch = git(root, "branch", "--show-current")
    if check_task:
        require(branch == target["branch"] and branch != target["base"], "Task branch changed or is target branch")
    return {"root": root, "api": api, "namespace": namespace, "limits": limits, "hold": hold, "hold_scope": hold_scope, "hold_reference": hold_reference,
            "head": git(root, "rev-parse", "HEAD"), "branch": branch,
            "dirty": bool(git(root, "status", "--porcelain"))}


def queue_target(e, **kwargs):
    info = target_info(e['target'], **kwargs)
    if e.get('hosting') not in (None, info['api'].identity()):
        raise Blocked('Queue hosting identity changed; reconcile before continuing')
    return info


def authorization(value):
    require(isinstance(value, dict) and value.get("source_thread_id") and value.get("reference"),
            "Record a direct human authorization reference, not an inferred queue permission")
    require(isinstance(value.get("allowed_actions"), list) and set(value["allowed_actions"]) <= ACTIONS,
            "Invalid allowed actions")
    require(isinstance(value.get("limits", []), list), "Limits must be a list")
    return deepcopy(value)


def entry(data, task):
    matches = [e for e in data["entries"] if e["id"] == task]
    require(len(matches) == 1, "Unknown task")
    return matches[0]


def active(data):
    return [e for e in data["entries"] if e["status"] in {"active", "cleanup_pending"}]


def validate(data):
    require(data.get("schema") == SCHEMA, "Unsupported queue schema; use explicit migration")
    identity(data["id"])
    ids = [identity(e["id"]) for e in data["entries"]]
    require(len(ids) == len(set(ids)), "Duplicate task identities")
    require(len(active(data)) <= 1, "More than one task admitted")
    require(data.get("coordinator", {}).get("thread_id"), "Coordinator thread is required")
    seen = set()
    for e in data["entries"]:
        require(e["status"] in {"unready", "ready", "active", "blocked", "cleanup_pending", "done", "removed"}, "Invalid task state")
        require(e.get("owner_thread_id"), "Task owner is required")
        authorization(e["authorization"])
        for dep in e["depends_on"]:
            require(dep in ids and dep != e["id"], "Unknown/self dependency")
        if e.get("pr"):
            key = (origin_key(e["target"]["origin"]), e["target"]["base"], e["pr"])
            require(key not in seen, "PR already enrolled")
            seen.add(key)
    def visit(task, stack):
        require(task not in stack, "Dependency cycle")
        for dep in entry(data, task)["depends_on"]:
            visit(dep, stack | {task})
    for task in ids:
        visit(task, set())


class Store:
    def __init__(self, directory, queue):
        self.directory = Path(directory)
        self.queue = identity(queue)
        self.path = self.directory / (self.queue + ".json")

    @contextmanager
    def lock(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with file_lock(self.directory / "queues.lock"):
            yield

    def get(self):
        require(self.path.exists(), "Queue not found")
        data = json.loads(self.path.read_text())
        validate(data)
        return data

    def update(self, revision, operation):
        with self.lock():
            data = self.get()
            require(revision == data["revision"], "Stale queue revision; reread and reconcile")
        result = operation(data)
        validate(data)
        with self.lock():
            require(self.get()["revision"] == revision, "Stale queue revision; reread and reconcile")
            own = {(origin_key(e["target"]["origin"]), e["pr"]) for e in data["entries"] if e.get("pr") and e["status"] not in TERMINAL}
            for path in self.directory.glob("*.json"):
                if path == self.path:
                    continue
                other = json.loads(path.read_text())
                theirs = {(origin_key(e["target"]["origin"]), e["pr"]) for e in other["entries"] if e.get("pr") and e["status"] not in TERMINAL}
                require(not own & theirs, "PR is already governed by another queue")
            data["revision"] += 1
            data["updated_at"] = now()
            data["events"].append({"revision": data["revision"], "at": data["updated_at"], "action": result.get("action")})
            atomic_json(self.path, data)
            return {"revision": data["revision"], **result}

    def init(self, spec):
        with self.lock():
            require(not self.path.exists(), "Queue already exists; use status")
            alias = spec.get("alias", self.queue)
            for p in self.directory.glob("*.json"):
                require(json.loads(p.read_text()).get("alias") != alias, "Queue alias already used")
            data = {"schema": SCHEMA, "id": self.queue, "alias": alias, "revision": 0,
                    "coordinator": {"thread_id": spec["coordinator_thread_id"], "automation": None},
                    "mode": "draft", "paused": False, "created_at": now(), "updated_at": now(),
                    "entries": [], "operations": {}, "events": [], "migration": None}
            validate(data)
            atomic_json(self.path, data)
            return data


def enroll(data, spec):
    task = identity(spec["id"])
    auth = authorization(spec["authorization"])
    owner = spec["owner_thread_id"]
    require(spec.get("actor") in {owner, data["coordinator"]["thread_id"]}, "Enroll from original task or coordinator")
    target = spec.get("target")
    pr = spec.get("pr")
    if pr is not None:
        require(isinstance(pr, int) and pr > 0 and target, "PR requires an explicit target")
    duplicates = [e for e in data["entries"] if e["id"] == task or
                  (pr and e.get("pr") == pr and e.get("target") and origin_key(e["target"]["origin"]) == origin_key(target["origin"])
                   and e["target"]["base"] == target["base"])]
    if duplicates:
        e = duplicates[0]
        require(e["owner_thread_id"] == owner and e.get("target") == target and e.get("pr") == pr,
                "Enrollment identity/owner conflict; explicitly rebind after review")
        require(e["authorization"] == auth and e["depends_on"] == spec.get("depends_on", [])
                and e["independent"] == spec.get("independent", False), "Duplicate enrollment changed intent")
        return {"action": "already-enrolled", "task": e["id"]}
    info = target_info(target) if target else None
    e = {"id": task, "title": spec["title"], "owner_thread_id": owner, "target": deepcopy(target),
         "hosting": info["api"].identity() if info else None, "pr": pr, "status": "unready", "phase": "prepare", "claim": None,
         "authorization": auth, "depends_on": spec.get("depends_on", []),
         "independent": spec.get("independent", False), "cancel_policy": None,
         "created_at": now(), "ready_at": None, "completed_at": None, "snapshot": None,
         "failure": None, "blocked_reason": None, "completion": None,
         "metrics": {"base_updates": 0, "ci_runs": [], "human_interventions": 0, "resource_residue": None}}
    if pr:
        verify_pr(e, info['api'].get_pull(pr), info)
        e["delivery_head"] = info["head"]
    data["entries"].append(e)
    if pr:
        try:
            prepare(data, {"task": task, "actor": spec["actor"]})
        except Blocked as error:
            e["blocked_reason"] = str(error)
    return {"action": "enrolled", "task": task}


def task_permissions(e, action, info=None):
    require(action in e["authorization"]["allowed_actions"], f"Task lacks {action} authority")
    limits = set(e["authorization"].get("limits", [])) | set((info or {}).get("limits", []))
    info = info or {}
    # A review hold permits publication only when its phase was explicitly recorded.
    # Legacy and unknown scopes fail closed; all holds still prevent merge/release.
    publication_hold = (action == "publish" and info.get("hold_scope") == "merge"
                        and isinstance(info.get("hold_reference"), str) and bool(info["hold_reference"].strip()))
    require(not limits & RESTRICTED and (not info.get("hold") or publication_hold),
            "Task limits/hold prohibit delivery")
    if action == "merge":
        require("no-merge" not in limits, "Task retains no-merge limit")
    if action == "cleanup":
        require("no-cleanup" not in limits, "Task retains no-cleanup limit")


def prepare(data, spec):
    e = entry(data, spec["task"])
    require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Unknown ready actor")
    require(e["status"] in {"unready", "ready", "active"}, "Task is already terminal or blocked")
    if spec.get("target"):
        require(e["target"] in (None, spec["target"]), "Use explicit rebind to change target")
        e["target"] = deepcopy(spec["target"])
    info = queue_target(e)
    task_permissions(e, "publish", info)
    require(not info["dirty"], "Commit and validate task-owned changes before ready")
    e.update(status="active" if e["claim"] else "ready", ready_at=e["ready_at"] or now())
    return {"action": "ready", "task": e["id"]}


def bind_pr(data, spec):
    e = entry(data, spec["task"])
    require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Unknown binding actor")
    require(e["status"] not in TERMINAL, "Task is terminal")
    info = queue_target(e)
    number = spec["pr"]
    require(isinstance(number, int) and number > 0, "Invalid PR")
    require(e["pr"] in (None, number), "Task already bound to another PR")
    p = info['api'].get_pull(number)
    verify_pr(e, p, info, number)
    require(p["state"] == "open" and not p.get("merged"), "Only open PRs can bind")
    e["pr"] = number
    e["delivery_head"] = info["head"]
    if e["status"] == "unready":
        prepare(data, {"task": e["id"], "actor": spec.get("actor")})
    return {"action": "bound-pr", "task": e["id"], "pr": number}


def verify_pr(e, p, info, number=None):
    t = e["target"]
    require(p["number"] == (number or e["pr"]) and p["base"]["ref"] == t["base"] and
            p["base"]["repo"]["full_name"].casefold() == t["repository"].casefold() and
            p["head"]["repo"]["full_name"].casefold() == t["repository"].casefold(), "PR repository/base changed")
    retained = p.get("merged") and p["head"]["ref"] == f'refs/pull/{p["number"]}/head' and p["head"].get("label") == t["branch"]
    require(p["head"]["ref"] == t["branch"] or retained, "PR source branch changed")
    require(p["head"]["sha"] == info["head"] and not info["dirty"], "PR source differs from clean task checkout")


def activate(data, spec):
    require(spec.get("actor") == data["coordinator"]["thread_id"], "Activate from the designated coordinator")
    automation = spec["automation"]
    require(automation.get("status") == "ACTIVE" and automation.get("kind") == "heartbeat" and
            automation.get("interval_minutes") == 60 and automation.get("target_thread_id") == data["coordinator"]["thread_id"]
            and automation.get("id"), "Verify the one hourly coordinator heartbeat through its native view")
    if data.get("migration"):
        m = data["migration"]
        require(spec.get("owner_checkpoint_ack") == m["active_thread_id"], "Current relay owner must acknowledge safe checkpoint")
        require(set(spec.get("stopped_automation_ids", [])) >= set(m["old_automation_ids"]), "Old relay timers still require verified stop")
        require(spec.get("source_digest") == m["source_digest"], "Relay snapshot changed; re-import and reconcile")
        require(relay_position(json.loads(Path(m["source_path"]).read_text())) == m["position_digest"], "Live relay advanced after preview")
    data["coordinator"]["automation"] = deepcopy(automation)
    data["mode"] = "active"
    return {"action": "activated"}


def claim(data, spec):
    require(data["mode"] == "active" and not data["paused"], "Queue is draft or paused")
    require(spec["actor"] == data["coordinator"]["thread_id"], "Only designated coordinator can admit work")
    require(not active(data), "An admitted task still owns the delivery slot")
    require(not any(o["state"] in {"prepared", "unknown"} for o in data["operations"].values()), "Reconcile in-flight operations before admission")
    chosen = None
    blocked_before = False
    for e in data["entries"]:
        if e["status"] == "blocked":
            blocked_before = True
        if e["status"] != "ready" or not all(entry(data, d)["status"] == "done" for d in e["depends_on"]):
            continue
        if blocked_before and not e["independent"]:
            continue
        chosen = e
        break
    require(chosen is not None, "No eligible ready task")
    info = queue_target(chosen)
    task_permissions(chosen, "publish", info)
    token = uuid.uuid4().hex
    chosen.update(status="active", phase="prepare", claim=token, admitted_at=now())
    return {"action": "claimed", "task": chosen["id"], "claim": token,
            "owner_thread_id": chosen["owner_thread_id"], "next": "owner-integrate-base-and-publish"}


def adopt_merged(data, spec):
    """Recover an unbound external merge into cleanup, never publication or success."""
    require(spec.get("actor") == data["coordinator"]["thread_id"], "Only designated coordinator can adopt a merge")
    require(spec.get("human_reference"), "Record the direct human recovery instruction")
    require(data["mode"] == "active" and not data["paused"], "Queue is draft or paused")
    require(not active(data), "An admitted task still owns the delivery slot")
    require(not any(o["state"] in {"prepared", "unknown"} for o in data["operations"].values()),
            "Reconcile in-flight operations before admission")
    e = entry(data, spec["task"])
    require(e["status"] in {"unready", "ready", "blocked"}, "Task is already admitted or terminal")
    require(all(entry(data, dep)["status"] == "done" for dep in e["depends_on"]), "Task dependencies remain incomplete")
    before = data["entries"][:data["entries"].index(e)]
    require(e["independent"] or not any(p["status"] == "blocked" for p in before), "Blocked predecessor requires independence")
    target, number = spec["target"], spec["pr"]
    require(e["target"] in (None, target), "Use explicit rebind to change target")
    require(isinstance(number, int) and not isinstance(number, bool) and number > 0, "Invalid PR")
    require(e["pr"] in (None, number), "Task already bound to another PR")
    info = target_info(target)
    require(e.get('hosting') in (None, info['api'].identity()), 'Queue hosting identity changed')
    task_permissions(e, "cleanup", info)
    require(spec.get("head") == info["head"] and not info["dirty"], "Recovery source differs from clean original task")
    candidate = deepcopy(e) | {"target": deepcopy(target), "pr": number}
    pr = info['api'].get_pull(number)
    require(pr.get("merged") is True and pr.get("state") == "closed", "PR is not confirmed merged")
    verify_pr(candidate, pr, info)
    proof = merge_pr.merged_proof(info["root"], info["api"], number, target["base"], target["branch"], info["head"],
                                  namespace=info['namespace'])
    token = uuid.uuid4().hex
    e.update(hosting=info["api"].identity(), target=deepcopy(target), pr=number, delivery_head=info["head"], status="cleanup_pending",
             phase="cleanup", claim=token, admitted_at=now(), blocked_reason=None,
             snapshot={"at": now(), **proof, "next": "cleanup"},
             recovery={"human_reference": spec["human_reference"], "at": now(), "kind": "external-merge"})
    e["metrics"]["human_interventions"] += 1
    return {"action": "adopted-merged", "task": e["id"], "claim": token,
            "owner_thread_id": e["owner_thread_id"], "next": "cleanup", "proof": proof}


def claimed(data, spec):
    e = entry(data, spec["task"])
    require(e["status"] in {"active", "cleanup_pending"} and e["claim"] == spec.get("claim"), "Claim is absent, stale or revoked")
    require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Caller is not task owner/coordinator")
    return e


def observe(e):
    try:
        info = queue_target(e)
    except Blocked:
        proof, _ = resource_proof(e)
        return {"at": now(), "head": proof["head"], "base": proof["target"], "merged": True, "next": "cleanup", "merge_commit": proof["merge_commit"]}
    task_permissions(e, "publish", info)
    if not e["pr"]:
        return {"next": "publish-and-bind-pr", "head": info["head"]}
    api = info["api"]
    p = api.get_pull(e["pr"])
    verify_pr(e, p, info)
    base = api.branch_head(e["target"]["base"])
    snapshot = {"at": now(), "head": p["head"]["sha"], "base": base, "merged": p.get("merged", False)}
    if p.get("merged"):
        snapshot.update(next="cleanup", merge_commit=p["merge_commit_sha"])
        return snapshot
    if p["state"] != "open":
        return {**snapshot, "next": "attention", "reason": "PR closed without merge"}
    try:
        integrated = git(info["root"], "merge-base", "HEAD", base) == base
    except Blocked:
        integrated = False  # A freshly advanced base may not be fetched locally yet.
    if p["base"]["sha"] != base or not integrated:
        return {**snapshot, "next": "integrate-base"}
    statuses = api.checks(snapshot['head'])
    latest = {(s['context'], s.get('kind'), s.get('app_id')): s for s in statuses}
    snapshot['checks'] = [{k: s.get(k) for k in ('context','status','target_url','kind','app_id')} for s in latest.values()]
    # Pending work stays quiet. All actual merge rules remain owned by merge_pr.
    bad = [s for s in latest.values() if s["status"] not in {"success", "pending"}]
    if bad or not latest:
        return {**snapshot, "next": "diagnose", "failure_key": digest({"head": snapshot["head"], "failures": sorted((s["context"], s["status"]) for s in bad)}), "reason": "Current-head checks fail, cancel or are missing"}
    if any(s["status"] == "pending" for s in latest.values()):
        return {**snapshot, "next": "wait-ci"}
    try:
        task_permissions(e, "merge", info)
        report = merge_pr.readiness(info["root"], api, e["pr"], e["target"]["base"], e["target"].get("required_contexts", []),
                                    namespace=info['namespace'])
        require(report["status"] == "ready", "Merge readiness changed")
        return {**snapshot, "next": "guarded-merge", "readiness": report}
    except Blocked as error:
        return {**snapshot, "next": "attention", "reason": str(error)}


def tick(data, spec):
    require(data["mode"] == "active", "Draft queue has no scheduler")
    require(spec["actor"] == data["coordinator"]["thread_id"], "Only coordinator may tick")
    if data["paused"]:
        return {"action": "paused", "next": "wait-human"}
    candidates = active(data)
    if not candidates:
        return {"action": "idle", "next": "claim" if any(e["status"] == "ready" for e in data["entries"]) else "wait-intake"}
    e = candidates[0]
    try:
        snapshot = observe(e)
    except (Blocked, OSError, KeyError, ValueError) as error:
        snapshot = {"at": now(), "next": "attention", "reason": str(error)}
    e["snapshot"] = snapshot
    for check in snapshot.get("checks", []):
        match = re.search(r"/actions/runs/(\d+)", check.get("target_url") or "")
        if match and int(match[1]) not in e["metrics"]["ci_runs"]:
            e["metrics"]["ci_runs"].append(int(match[1]))
    if snapshot.get("head"):
        e["delivery_head"] = snapshot["head"]
    if snapshot["next"] == "cleanup":
        e.update(status="cleanup_pending", phase="cleanup")
    elif snapshot["next"] == "diagnose":
        key = snapshot["failure_key"]
        old = e.get("failure") or {}
        unchanged = old.get("key") == key
        evidence = spec.get("diagnostic_evidence", old.get("evidence"))
        if old.get("evidence") != evidence:
            unchanged = False
        count = old.get("unchanged_rounds", 0) + 1 if unchanged else 1
        e["failure"] = {"key": key, "unchanged_rounds": count, "evidence": evidence}
        if count >= 2:
            snapshot.update(next="attention", reason="Same failure for two rounds without new repair/diagnostic evidence")
    return {"action": "observed", "task": e["id"], **snapshot}


def progress(data, spec):
    e = claimed(data, spec)
    info = queue_target(e)
    task_permissions(e, "publish", info)
    require(spec.get("evidence"), "Progress needs actual scoped verification evidence")
    if spec["phase"] == "base-integrated":
        base = info["api"].branch_head(e["target"]["base"])
        require(git(info["root"], "merge-base", "HEAD", base) == base, "Actual remote base is not integrated")
        if e.get("integrated_base") != base:
            e["metrics"]["base_updates"] += 1
        e["integrated_base"] = base
    elif spec["phase"] == "diagnosed":
        require(e.get("failure"), "No observed failure to diagnose")
        require(e["failure"].get("evidence") != spec["evidence"], "Diagnostic evidence is unchanged")
        e["failure"]["evidence"] = spec["evidence"]
        e["failure"]["unchanged_rounds"] = 0
    else:
        raise Blocked("Unknown progress phase")
    e["last_evidence"] = spec["evidence"]
    return {"action": "progress-recorded", "task": e["id"]}


def operation(data, spec):
    e = entry(data, spec["task"])
    kind = spec["kind"]
    require(kind in {"notify", "publish", "merge", "cancel-merge-ci"}, "Unsupported external action")
    require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Unknown action actor")
    key = identity(spec["key"])
    intent = {"task": e["id"], "kind": kind, "payload": spec["payload"]}
    existing = data["operations"].get(key)
    if existing:
        require(existing["digest"] == digest(intent), "Operation key reused with different intent")
        return {"action": "reconcile-operation", "operation": deepcopy(existing), "execute": False}
    if kind == "notify":
        require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Unknown notifying actor")
        require("notify" in e["authorization"]["allowed_actions"], "Task lacks notify authority")
        allowed_target = data["coordinator"]["thread_id"] if spec["actor"] == e["owner_thread_id"] else e["owner_thread_id"]
        require(spec["payload"].get("target_thread_id") == allowed_target, "Control messages stay between task and coordinator")
    else:
        claimed(data, spec)
        if kind in {"publish", "merge"}:
            require(e["status"] == "active", "Publishing/merging requires an active delivery phase")
        task_permissions(e, kind, queue_target(e, check_task=kind != "cancel-merge-ci", allow_released=kind == "cancel-merge-ci"))
        require(not data["paused"], "Queue paused")
        if kind == "merge":
            snapshot = observe(e)
            require(snapshot["next"] == "guarded-merge", "Fresh merge guard is not ready")
            require(spec["payload"].get("head") == snapshot["head"] and spec["payload"].get("base_sha") == snapshot["base"], "Merge operation is stale")
            e["delivery_head"] = snapshot["head"]
        elif kind == "publish":
            info = queue_target(e)
            require(not info["dirty"] and spec["payload"].get("head") == info["head"] and spec["payload"].get("branch") == e["target"]["branch"], "Publish intent must match committed task head/branch")
        else:
            proof, info = resource_proof(e)
            require(e["cancel_policy"], "Cancellation policy is disabled")
            run = info['api'].get_run(int(spec['payload']['run_id']))
            require(matches_run(e, proof, run) and run.get("status") in {"queued", "waiting", "in_progress", "pending", "requested"}, "Run is not an active exact-merge CI candidate")
    require(not any(o["task"] == e["id"] and o["state"] in {"prepared", "unknown"} for o in data["operations"].values()), "Reconcile previous uncertain task action")
    op = {"id": key, **intent, "digest": digest(intent), "state": "prepared", "created_at": now(), "result": None}
    data["operations"][key] = op
    return {"action": "operation-prepared", "operation": deepcopy(op), "execute": True}


def receipt(data, spec):
    op = data["operations"][spec["key"]]
    e = entry(data, op["task"])
    require(spec.get("actor") in {e["owner_thread_id"], data["coordinator"]["thread_id"]}, "Unknown receipt actor")
    require(spec["outcome"] in {"confirmed", "unknown", "not-executed"}, "Invalid action outcome")
    require(spec.get("evidence"), "Receipt requires native-tool or remote readback evidence")
    if op["state"] == "confirmed":
        require(spec["outcome"] == "confirmed" and op["result"] == spec["evidence"], "Confirmed operation cannot be rewritten")
    op.update(state=spec["outcome"], result=spec["evidence"], observed_at=now())
    return {"action": "operation-receipt", "operation": deepcopy(op)}


def control(data, spec):
    action = spec["action"]
    require(spec.get("actor") == data["coordinator"]["thread_id"] or
            (action == "rebind-coordinator" and spec.get("actor") == spec.get("new_thread_id")), "Control must run in designated coordinator")
    require(spec.get("human_reference"), "Record the user request for control/rebinding")
    if action == "rebind-coordinator":
        require(spec.get("new_thread_id") and spec.get("old_timer_stopped"), "Verify old coordinator timer stopped before rebinding")
        require(not active(data) and not any(o["state"] in {"prepared", "unknown"} for o in data["operations"].values()), "Reach a safe checkpoint before coordinator rebinding")
        data["coordinator"] = {"thread_id": spec["new_thread_id"], "automation": None}
        data["mode"] = "draft"
    elif action in {"pause-queue", "resume-queue"}:
        data["paused"] = action == "pause-queue"
    elif action == "reorder":
        ids = spec["order"]
        require(len(ids) == len(set(ids)) and set(ids) == {e["id"] for e in data["entries"]}, "Reorder must preserve all tasks")
        data["entries"] = [entry(data, task) for task in ids]
    else:
        e = entry(data, spec["task"])
        if action in {"block", "pause-task", "remove"}:
            require(spec.get("reason"), "A retained reason is required")
            require(not any(o["task"] == e["id"] and o["state"] in {"prepared", "unknown"} for o in data["operations"].values()), "Reconcile uncertain external writes before releasing admission")
            require(e["status"] not in TERMINAL, "Task is terminal")
            require(action != "remove" or not (e.get("snapshot") or {}).get("merged"), "Merged task needs closeout; cannot remove it as unmerged")
            e.update(status="removed" if action == "remove" else "blocked", blocked_reason=spec["reason"], claim=None)
            e["metrics"]["human_interventions"] += 1
        elif action == "resume-task":
            require(e["status"] == "blocked", "Task is not blocked")
            e.update(status="unready", blocked_reason=None)
            prepare(data, {"task": e["id"], "actor": spec.get("actor")})
        elif action == "rebind":
            require(e["status"] in {"blocked", "unready"}, "Block/reconcile task before rebinding")
            info = target_info(spec["target"])
            e.update(hosting=info['api'].identity(), owner_thread_id=spec["owner_thread_id"], target=deepcopy(spec["target"]), claim=None,
                     authorization=authorization(spec["authorization"]), status="unready", snapshot=None)
        elif action == "cancel-policy":
            task_permissions(e, "cancel-merge-ci")
            policy = spec["policy"]
            require(policy.get("branch") == e["target"]["base"] and policy.get("workflow") and policy.get("human_reference"), "Explicit branch/workflow cancellation policy is required")
            e["cancel_policy"] = deepcopy(policy)
        else:
            raise Blocked("Unknown control action")
    return {"action": action}


def resource_proof(e):
    info = queue_target(e, check_task=False, allow_released=True)
    require(e.get("delivery_head"), "Missing recorded delivered source")
    proof = merge_pr.merged_proof(info["root"], info["api"], e["pr"], e["target"]["base"],
                                  e["target"]["branch"], e["delivery_head"], namespace=info['namespace'])
    if info["namespace"]:
        manager = str(ROOT / '.agents/skills/gewuyou-worktree-manager/scripts/worktree_manager.py')
        if e['target']['kind'] == 'harness':
            hosting = info['api'].identity()
            command = [sys.executable, manager, '--harness', '--repo-dir', str(info['root']),
                       '--provider', hosting['provider'], '--api-url', hosting['api_url']]
        else:
            command = [sys.executable, str(ROOT / 'scripts/harness.py'), 'run', '--workspace', e['target']['workspace'],
                       '--member', e['target']['member'], '--checkout', str(info['root']), '--', sys.executable,
                       manager, '--repo-dir', str(info['root'])]
        command += ['end-check', '--worktree', str(info['root']), '--remote']
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
        require(result.returncode == 0, "Task resource closeout remains incomplete")
        receipt = json.loads(result.stdout)
        require(receipt.get("complete") is True and receipt.get("receipt", {}).get("lease_id") == e["target"]["lease_id"]
                and receipt["receipt"].get("delivery_proof", {}).get("head") == proof["head"], "End-check receipt belongs to another task")
    else:
        require(e["target"].get("runtime") == "none" and not info["dirty"], "Harness task must declare no runtime; other resources require owning lifecycle support")
    return proof, info


def matches_run(e, proof, run):
    policy = e.get("cancel_policy")
    return bool(policy and run.get("head_sha") == proof["merge_commit"] and run.get("head_branch") == policy["branch"]
                and run.get("event") == "push" and run.get("path", "").split("@")[0] == policy["workflow"])


def cancel_inventory(e, proof, api):
    found = [r for r in api.runs() if matches_run(e, proof, r)]
    # Read exact runs; this reconciliation never cancels or deletes a run.
    result = [api.get_run(r['id']) for r in found]
    require(all(matches_run(e, proof, r) for r in result), "Actions identity changed during cancellation reconciliation")
    terminal = {"success", "failure", "cancelled", "skipped", "neutral", "timed_out", "action_required"}
    settled = bool(result) and all(r.get("status") in terminal or
                                  (r.get("status") == "completed" and r.get("conclusion") in terminal) for r in result)
    return {"settled": settled, "merge_commit": proof["merge_commit"],
            "runs": [{k: r.get(k) for k in ("id", "head_sha", "head_branch", "event", "path", "status", "conclusion")} for r in result]}


def completion(data, spec):
    e = claimed(data, spec)
    task_permissions(e, "cleanup")
    proof, info = resource_proof(e)
    cancellation = cancel_inventory(e, proof, info["api"]) if e["cancel_policy"] else None
    e.update(status="cleanup_pending", phase="cancel-ci", completion=proof)
    if cancellation and not cancellation["settled"]:
        e["cancellation"] = cancellation
        return {"action": "post-merge-ci-pending", "task": e["id"], **cancellation}
    require(not any(o["task"] == e["id"] and o["state"] in {"prepared", "unknown"} for o in data["operations"].values()), "Reconcile task operation receipts before completion")
    e.update(status="done", phase="complete", claim=None, completed_at=now(), cancellation=cancellation)
    e["metrics"]["resource_residue"] = 0
    return {"action": "completed", "task": e["id"], "proof": proof, "cancellation": cancellation}


def relay_position(source):
    return digest({"active_thread_id": source.get("active_thread_id"), "entries": [
        {k: e.get(k) for k in ("thread_id", "expected_prs", "status")} for e in source["entries"]]})


def migration_preview(source):
    require(source.get("schema") == 1 and source.get("relay_id") and isinstance(source.get("entries"), list), "Unsupported legacy relay")
    return {"source_digest": digest(source), "position_digest": relay_position(source), "active_thread_id": source.get("active_thread_id"),
            "old_automation_ids": [e["automation_id"] for e in source["entries"] if e.get("automation_status") == "ACTIVE"],
            "entries": [{"legacy_order": e["order"], "owner_thread_id": e["thread_id"], "expected_prs": e.get("expected_prs", []),
                         "status": e["status"], "completion_evidence": e.get("completion_evidence"),
                         "requires_target_binding": e["status"] != "done"} for e in source["entries"]],
            "note": "Preview only: source JSON is evidence, not new authority. Bind targets and verify completion before activation."}


def import_relay(data, spec):
    require(data["mode"] == "draft" and not data["entries"], "Import into an empty draft queue only")
    path = Path(spec["source_path"]).resolve(strict=True)
    source = json.loads(path.read_text())
    preview = migration_preview(source)
    require(spec["source_digest"] == preview["source_digest"], "Relay changed after preview")
    data["migration"] = {**preview, "source_path": str(path), "legacy_snapshot": source}
    # Completed entries stay in the preserved snapshot, never become unverified dependency successes.
    for item in spec["bindings"]:
        enroll(data, {**item, "actor": data["coordinator"]["thread_id"]})
    expected = {e["thread_id"] for e in source["entries"] if e["status"] != "done"}
    require({e["owner_thread_id"] for e in data["entries"]} == expected, "Bind every remaining original task, no inferred/new owners")
    return {"action": "imported-draft", "migration": preview}


def doctor(data):
    findings = []
    for e in data["entries"]:
        if e["status"] in TERMINAL or not e["target"]:
            continue
        try:
            queue_target(e)
        except (Blocked, OSError, KeyError, ValueError) as error:
            findings.append({"task": e["id"], "reason": str(error)})
    return {"schema": SCHEMA, "id": data["id"], "revision": data["revision"], "findings": findings,
            "uncertain_operations": [o["id"] for o in data["operations"].values() if o["state"] in {"prepared", "unknown"}]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument("--state-dir", type=Path, default=common(ROOT).parent / ".local/delivery-queues")
    parser.add_argument("--queue", required=True)
    parser.add_argument("--revision", type=int)
    parser.add_argument("--input", type=Path)
    parser.add_argument("command", choices=["init", "status", "doctor", "enroll", "ready", "bind-pr", "activate", "claim", "adopt-merged", "tick", "progress", "prepare-action", "receipt", "control", "complete", "import-preview", "import-relay"])
    args = parser.parse_args(argv)
    try:
        configure_arguments(args)
        spec = json.loads(args.input.read_text()) if args.input else {}
        local_root = (common(ROOT).parent / ".local").resolve()
        require(args.state_dir.resolve().is_relative_to(local_root), "Queue state must stay under this harness ignored .local directory")
        store = Store(args.state_dir, args.queue)
        if args.command == "init":
            result = store.init(spec)
        elif args.command == "import-preview":
            result = migration_preview(json.loads(Path(spec["source_path"]).read_text()))
        elif args.command == "status":
            result = store.get()
        elif args.command == "doctor":
            result = doctor(store.get())
        else:
            require(args.revision is not None, "Mutations require --revision from the last status")
            fn = {"enroll": enroll, "ready": prepare, "bind-pr": bind_pr, "activate": activate,
                  "claim": claim, "adopt-merged": adopt_merged, "tick": tick, "progress": progress, "prepare-action": operation, "receipt": receipt,
                  "control": control, "complete": completion, "import-relay": import_relay}[args.command]
            result = store.update(args.revision, lambda d: fn(d, spec))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (Blocked, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "blocked", "error": str(error)}))
        return 1


if __name__ == "__main__":
    utf8_entry()
    raise SystemExit(main())
