"""Deterministic recovery tests; no real remote or automation writes."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Barrier, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import delivery_queue as q
from publication import Blocked
from hosting import Gitea


class Remote(Gitea):
    config = dict(provider="gitea", host="git.example", repository="team/project", api_url="https://git.example/api/v1", origin="https://git.example/team/project.git")
    prefix = "/repos/team/project"
    repository = "team/project"

    def __init__(self):
        self.pr = {"number": 7, "state": "open", "merged": False, "head": {
            "sha": "head", "ref": "feature/task", "repo": {"full_name": self.repository}},
            "base": {"ref": "test", "sha": "base", "repo": {"full_name": self.repository}}}
        self.base = "base"
        self.status_items = [{"id": 1, "context": "required", "status": "success", "target_url": "/actions/runs/9/jobs/1"}]
        self.run_items = []
        self.writes = []

    def request(self, path, method="GET", payload=None):
        if method != "GET":
            self.writes.append((path, method, payload))
            raise AssertionError("queue must not perform remote writes")
        if "/pulls/" in path:
            return deepcopy(self.pr)
        if "/branches/" in path:
            return {"commit": {"id": self.base}}
        if "/actions/runs?" in path:
            return {"workflow_runs": deepcopy(self.run_items)}
        if "/actions/runs/" in path:
            return deepcopy(next(r for r in self.run_items if str(r["id"]) == path.rsplit("/", 1)[-1]))
        raise AssertionError(path)

    def pages(self, path, key=None):
        return deepcopy(self.run_items if key else self.status_items)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = q.Store(Path(self.temp.name), "deliver")
        self.store.init({"coordinator_thread_id": "coordinator", "alias": "A"})
        self.api = Remote()
        self.target = {"kind": "harness", "checkout": self.temp.name, "repository": "team/project",
                       "origin": "https://git.example/team/project.git", "branch": "feature/task", "base": "test", "runtime": "none",
                       "required_contexts": ["required"]}
        self.auth = {"source_thread_id": "owner", "reference": "direct human request", "allowed_actions": sorted(q.ACTIONS)}
        self.info = {"root": Path(self.temp.name), "api": self.api, "namespace": None, "limits": [], "hold": None,
                     "head": "head", "branch": "feature/task", "dirty": False}
        self.addCleanup(patch.stopall)
        self.target_patch = patch.object(q, "target_info", side_effect=lambda *a, **kw: deepcopy(self.info) | {"api": self.api})
        self.target_patch.start()
        patch.object(q, "git", return_value="base").start()
        self.guard = patch.object(q.merge_pr, "readiness", return_value={"status": "ready", "head": "head", "base_sha": "base"}).start()
        self.proof = {"status": "merged", "head": "head", "branch": "feature/task", "base": "test", "merge_commit": "merge", "target": "merge"}
        patch.object(q.merge_pr, "merged_proof", return_value=self.proof).start()

    def update(self, fn, spec):
        return self.store.update(self.store.get()["revision"], lambda d: fn(d, spec))

    def enroll(self, task="one", **kwargs):
        return self.update(q.enroll, {"id": task, "title": task, "owner_thread_id": "owner", "actor": "owner",
                                     "authorization": deepcopy(self.auth), "target": deepcopy(self.target), **kwargs})

    def ready(self, task="one"):
        return self.update(q.prepare, {"task": task, "actor": "owner"})

    def activate(self):
        return self.update(q.activate, {"actor": "coordinator", "automation": {"id": "timer", "kind": "heartbeat", "status": "ACTIVE",
                           "interval_minutes": 60, "target_thread_id": "coordinator"}})

    def admit(self):
        self.enroll(pr=7)
        self.ready()
        self.activate()
        result = self.update(q.claim, {"actor": "coordinator"})
        return {"task": "one", "actor": "owner", "claim": result["claim"]}

    def recovery_spec(self):
        return {"actor": "coordinator", "task": "one", "target": deepcopy(self.target),
                "pr": 7, "head": "head", "human_reference": "human confirms prior merge; resume original-owner cleanup"}

    def external_merge(self):
        self.enroll(target=None)
        self.activate()
        self.api.pr.update(merged=True, state="closed", merge_commit_sha="merge")
        return self.recovery_spec()

    def test_external_merge_adoption_preserves_original_owner_and_requires_resource_proof(self):
        spec = self.external_merge()
        result = self.update(q.adopt_merged, spec)
        e = self.store.get()["entries"][0]
        self.assertEqual((e["owner_thread_id"], e["status"], e["pr"], e["delivery_head"]),
                         ("owner", "cleanup_pending", 7, "head"))
        self.assertEqual(e["claim"], result["claim"])
        self.assertEqual(e["recovery"]["human_reference"], spec["human_reference"])
        self.guard.assert_not_called()
        self.assertEqual(self.api.writes, [])
        finish = {"actor": "owner", "task": "one", "claim": result["claim"]}
        with patch.object(q, "resource_proof", side_effect=Blocked("runtime remains")):
            with self.assertRaisesRegex(Blocked, "runtime remains"):
                self.update(q.completion, finish)
        self.assertEqual(self.store.get()["entries"][0]["status"], "cleanup_pending")
        self.update(q.completion, finish)
        self.assertEqual(self.store.get()["entries"][0]["status"], "done")

    def test_recovery_claim_cannot_publish_or_merge_and_dependency_waits_for_cleanup(self):
        result = self.update(q.adopt_merged, self.external_merge())
        spec = {"actor": "owner", "task": "one", "claim": result["claim"]}
        for kind in ("publish", "merge"):
            with self.assertRaisesRegex(Blocked, "active delivery phase"):
                self.update(q.operation, {**spec, "kind": kind, "key": kind, "payload": {}})
        self.enroll("two", depends_on=["one"])
        self.ready("two")
        with self.assertRaisesRegex(Blocked, "slot"):
            self.update(q.claim, {"actor": "coordinator"})
        self.update(q.completion, spec)
        self.assertEqual(self.update(q.claim, {"actor": "coordinator"})["task"], "two")
        self.assertEqual(self.api.writes, [])

    def test_adoption_does_not_clear_holds_limits_or_rewrite_failed_state(self):
        spec = self.external_merge()
        before = self.store.get()
        for limits, hold in (([], "owner decision needed"), (["no-cleanup"], None), (["read-only"], None)):
            self.info.update(limits=limits, hold=hold)
            with self.assertRaises(Blocked): self.update(q.adopt_merged, spec)
            self.assertEqual(self.store.get(), before)
        self.assertEqual(self.info["limits"], ["read-only"])

    def test_adoption_rejects_open_unmerged_and_changed_source_base(self):
        spec = self.external_merge()
        original = deepcopy(self.api.pr)
        for changes in ({"state": "open"}, {"merged": False},
                        {"head": original["head"] | {"sha": "old"}},
                        {"base": original["base"] | {"ref": "other"}}):
            self.api.pr = original | changes
            with self.assertRaises(Blocked): self.update(q.adopt_merged, spec)
        self.api.pr = original
        for change in ({"head": "old"}, {"dirty": True}):
            with patch.object(q, "target_info", return_value=self.info | change):
                with self.assertRaises(Blocked): self.update(q.adopt_merged, spec)
        with patch.object(q.merge_pr, "merged_proof", side_effect=Blocked("merge not contained in target")):
            with self.assertRaisesRegex(Blocked, "not contained"):
                self.update(q.adopt_merged, spec)
        with patch.object(q, "target_info", side_effect=Blocked("lease reused")):
            with self.assertRaisesRegex(Blocked, "lease reused"):
                self.update(q.adopt_merged, spec)
        self.assertEqual(self.store.get()["entries"][0]["status"], "unready")

    def test_adoption_requires_human_reference_coordinator_and_active_queue(self):
        spec = self.external_merge()
        for changes in ({"human_reference": ""}, {"actor": "owner"}, {"actor": "stranger"}):
            with self.assertRaises(Blocked): self.update(q.adopt_merged, spec | changes)
        self.update(q.control, {"actor": "coordinator", "human_reference": "pause", "action": "pause-queue"})
        with self.assertRaisesRegex(Blocked, "paused"): self.update(q.adopt_merged, spec)

    def test_adoption_preserves_dependencies_and_reconciles_uncertain_actions(self):
        spec = self.external_merge()
        self.enroll("two", depends_on=["one"])
        with self.assertRaisesRegex(Blocked, "dependencies"):
            self.update(q.adopt_merged, spec | {"task": "two"})
        self.update(q.operation, {"task": "one", "actor": "owner", "kind": "notify", "key": "pending",
                                 "payload": {"target_thread_id": "coordinator"}})
        with self.assertRaisesRegex(Blocked, "in-flight"): self.update(q.adopt_merged, spec)
        self.update(q.receipt, {"actor": "owner", "key": "pending", "outcome": "confirmed", "evidence": "native receipt"})
        self.update(q.adopt_merged, spec)
        with self.assertRaisesRegex(Blocked, "slot"): self.update(q.adopt_merged, spec | {"task": "two"})

    def test_enroll_both_entrypoints_and_repeated_pr_deduplicate(self):
        self.enroll(pr=7)
        result = self.enroll("different-id", pr=7, actor="coordinator")
        self.assertEqual(result["task"], "one")
        self.assertEqual(len(self.store.get()["entries"]), 1)
        with self.assertRaisesRegex(Blocked, "owner conflict"):
            self.enroll("different", pr=7, owner_thread_id="other", actor="coordinator")
        self.assertEqual(len(self.store.get()["entries"]), 1)

    def test_changed_duplicate_intent_is_not_silently_ignored(self):
        self.enroll(pr=7)
        with self.assertRaises(Blocked):
            self.enroll(pr=7, independent=True)

    def test_unready_plan_does_not_block_ready_following_task(self):
        self.enroll("plan", target=None)
        self.enroll("ready", pr=7)
        self.ready("ready")
        self.activate()
        result = self.update(q.claim, {"actor": "coordinator"})
        self.assertEqual(result["task"], "ready")

    def test_new_task_can_be_admitted_before_first_push_then_bind_pr(self):
        self.enroll()
        self.ready()
        self.activate()
        token = self.update(q.claim, {"actor": "coordinator"})["claim"]
        self.update(q.bind_pr, {"actor": "owner", "task": "one", "pr": 7})
        self.assertEqual(self.store.get()["entries"][0]["claim"], token)

    def test_only_one_admission_even_for_duplicate_ticks(self):
        spec = self.admit()
        self.enroll("two")
        self.ready("two")
        with self.assertRaisesRegex(Blocked, "slot"):
            self.update(q.claim, {"actor": "coordinator"})
        for _ in range(2):
            self.update(q.tick, {"actor": "coordinator"})
        self.assertEqual(q.active(self.store.get())[0]["id"], spec["task"])
        self.assertEqual(self.api.writes, [])

    def test_revision_cas_and_concurrent_enrollment(self):
        rev = self.store.get()["revision"]
        barrier, outcomes = Barrier(2), []
        def worker(task):
            try:
                def mutate(d):
                    barrier.wait(timeout=5)
                    return q.enroll(d, {"id": task, "title": task, "owner_thread_id": "owner", "actor": "owner", "authorization": self.auth})
                self.store.update(rev, mutate)
                outcomes.append("ok")
            except Blocked:
                outcomes.append("stale")
        threads = [Thread(target=worker, args=(x,)) for x in ("a", "b")]
        for t in threads: t.start()
        for t in threads: t.join(timeout=10)
        self.assertCountEqual(outcomes, ["ok", "stale"])
        self.assertEqual(len(self.store.get()["entries"]), 1)
        with self.assertRaisesRegex(Blocked, "Stale"):
            self.store.update(rev, lambda d: {})

    def test_notification_unknown_never_repeats_and_different_payload_fails(self):
        self.enroll()
        op = {"task": "one", "actor": "owner", "kind": "notify", "key": "wake-1", "payload": {"target_thread_id": "coordinator", "phase": "enrolled"}}
        self.assertTrue(self.update(q.operation, op)["execute"])
        self.update(q.receipt, {"actor": "owner", "key": "wake-1", "outcome": "unknown", "evidence": "transport timed out"})
        self.assertFalse(self.update(q.operation, op)["execute"])
        with self.assertRaises(Blocked):
            self.update(q.operation, {**op, "payload": {"target_thread_id": "coordinator", "phase": "changed"}})
        self.assertEqual(self.api.writes, [])

    def test_uncertain_action_blocks_new_admission_after_restart(self):
        self.enroll()
        self.ready()
        self.activate()
        self.update(q.operation, {"task": "one", "actor": "owner", "kind": "notify", "key": "wake", "payload": {"target_thread_id": "coordinator"}})
        self.store = q.Store(self.temp.name, "deliver")
        with self.assertRaisesRegex(Blocked, "in-flight"):
            self.update(q.claim, {"actor": "coordinator"})
        self.update(q.receipt, {"actor": "owner", "key": "wake", "outcome": "confirmed", "evidence": "native tool returned target message"})
        self.update(q.claim, {"actor": "coordinator"})

    def test_only_control_messages_between_owner_and_coordinator(self):
        self.enroll()
        with self.assertRaises(Blocked):
            self.update(q.operation, {"task": "one", "actor": "owner", "kind": "notify", "key": "bad", "payload": {"target_thread_id": "stranger"}})

    def test_blocked_independent_task_continues_but_dependency_waits(self):
        self.enroll()
        self.ready()
        self.update(q.control, {"actor": "coordinator", "action": "block", "task": "one", "reason": "human judgment", "human_reference": "enrollment blocked-skip policy"})
        self.enroll("dependent", depends_on=["one"], independent=True)
        self.ready("dependent")
        self.enroll("unknown")
        self.ready("unknown")
        self.enroll("independent", independent=True)
        self.ready("independent")
        self.activate()
        self.assertEqual(self.update(q.claim, {"actor": "coordinator"})["task"], "independent")

    def test_dependency_cycles_and_missing_ids_are_rejected_atomically(self):
        self.enroll()
        rev = self.store.get()["revision"]
        with self.assertRaises(Blocked):
            self.enroll("bad", depends_on=["absent"])
        self.assertEqual(self.store.get()["revision"], rev)
        def cycle(d):
            d["entries"][0]["depends_on"] = ["one"]
            return {"action": "bad"}
        with self.assertRaises(Blocked): self.store.update(rev, cycle)

    def test_missing_and_non_success_ci_never_merge(self):
        self.admit()
        for state in ("pending", "failure", "skipped", "error"):
            self.api.status_items[0]["status"] = state
            r = self.update(q.tick, {"actor": "coordinator"})
            self.assertNotEqual(r["next"], "guarded-merge")
        self.api.status_items = []
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "diagnose")
        self.guard.assert_not_called()

    def test_failure_is_diagnosed_even_when_other_jobs_are_running(self):
        self.admit()
        self.api.status_items = [{"id": 1, "context": "one", "status": "failure"}, {"id": 2, "context": "two", "status": "pending"}]
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "diagnose")
        self.api.status_items[1]["status"] = "success"
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")

    def test_old_head_or_new_base_invalidates_evidence(self):
        self.admit()
        self.api.pr["head"]["sha"] = "old-head"
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")
        self.api.pr["head"]["sha"] = "head"
        self.api.base = "new-base"
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "integrate-base")
        self.guard.assert_not_called()

    def test_closed_without_merge_and_lost_owner_not_success(self):
        self.admit()
        self.api.pr["state"] = "closed"
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")
        self.assertNotEqual(self.store.get()["entries"][0]["status"], "done")

    def test_required_guard_and_no_merge_limit_are_reused(self):
        self.admit()
        self.guard.side_effect = Blocked("required review missing")
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")
        self.guard.side_effect = None
        self.info["limits"] = ["no-merge"]
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")

    def test_uncertain_merge_replay_reconciles_even_after_remote_state_changes(self):
        spec = self.admit()
        op = {**spec, "key": "merge", "kind": "merge", "payload": {"head": "head", "base_sha": "base"}}
        self.update(q.operation, op)
        self.api.pr.update(merged=True, state="closed", merge_commit_sha="merge")
        self.assertFalse(self.update(q.operation, op)["execute"])
        self.update(q.receipt, {"actor": "owner", "key": "merge", "outcome": "confirmed", "evidence": "verified exact merged source"})

    def test_merge_scoped_review_hold_allows_publication_but_not_merge_or_cleanup(self):
        self.info.update(hold="owner review before merge", hold_scope="merge", hold_reference="direct human scope instruction")
        spec = self.admit()
        operation = {**spec, "key": "push-held", "kind": "publish",
                     "payload": {"head": "head", "branch": "feature/task"}}
        self.assertTrue(self.update(q.operation, operation)["execute"])
        self.update(q.receipt, {"actor": "owner", "key": "push-held", "outcome": "confirmed", "evidence": "exact push proof"})
        self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")
        for action in ("merge", "cleanup", "cancel-merge-ci"):
            with self.subTest(action=action), self.assertRaises(Blocked):
                q.task_permissions(self.store.get()["entries"][0], action, self.info)
        self.guard.assert_not_called()
        self.assertEqual(self.info["hold"], "owner review before merge")
        self.assertEqual(self.api.writes, [])

    def test_unscoped_unknown_or_unreferenced_hold_and_publication_limits_still_block(self):
        self.enroll()
        for scope, reference in ((None, "human"), ("all", "human"), ("unknown", "human"), ("merge", None), ("merge", " ")):
            self.info.update(hold="review", hold_scope=scope, hold_reference=reference)
            with self.subTest(scope=scope, reference=reference), self.assertRaises(Blocked):
                self.ready()
        self.info.update(hold="review", hold_scope="merge", hold_reference="human")
        for limit in ("read-only", "prepare-only", "no-push", "no-pr", "no-publication"):
            self.info["limits"] = [limit]
            with self.subTest(limit=limit), self.assertRaises(Blocked): self.ready()
        self.info["limits"] = []
        e = self.store.get()["entries"][0]
        e["authorization"]["allowed_actions"].remove("publish")
        with self.assertRaises(Blocked): q.task_permissions(e, "publish", self.info)

    def test_publish_requires_claim_authority_and_exact_head(self):
        spec = self.admit()
        op = {**spec, "key": "push", "kind": "publish", "payload": {"head": "head", "branch": "feature/task"}}
        with self.assertRaises(Blocked): self.update(q.operation, {**op, "claim": "stale"})
        with self.assertRaises(Blocked): self.update(q.operation, {**op, "payload": {"head": "old", "branch": "feature/task"}})
        self.assertTrue(self.update(q.operation, op)["execute"])

    def test_merge_preparation_is_bound_to_fresh_guard_snapshot(self):
        spec = self.admit()
        op = {**spec, "key": "merge", "kind": "merge", "payload": {"head": "old", "base_sha": "base"}}
        with self.assertRaises(Blocked): self.update(q.operation, op)
        self.assertTrue(self.update(q.operation, {**op, "payload": {"head": "head", "base_sha": "base"}})["execute"])
        self.assertEqual(self.api.writes, [])

    def test_lease_reuse_stops_tick_and_preserves_entry(self):
        self.admit()
        with patch.object(q, "target_info", side_effect=Blocked("lease reused")):
            self.assertEqual(self.update(q.tick, {"actor": "coordinator"})["next"], "attention")
        self.assertEqual(self.store.get()["entries"][0]["status"], "active")

    def test_closeout_failure_cannot_mark_merged_task_done(self):
        spec = self.admit()
        self.api.pr.update(merged=True, state="closed", merge_commit_sha="merge")
        self.update(q.tick, {"actor": "coordinator"})
        with patch.object(q, "resource_proof", side_effect=Blocked("runtime remains")):
            with self.assertRaises(Blocked): self.update(q.completion, spec)
        self.assertEqual(self.store.get()["entries"][0]["status"], "cleanup_pending")

    def test_completion_requires_real_proof_not_supplied_boolean(self):
        spec = self.admit()
        with patch.object(q.merge_pr, "merged_proof", side_effect=Blocked("not merged")):
            with self.assertRaises(Blocked): self.update(q.completion, {**spec, "complete": True})
        result = self.update(q.completion, spec)
        self.assertEqual(result["action"], "completed")
        self.assertEqual(self.store.get()["entries"][0]["metrics"]["resource_residue"], 0)

    def set_cancel_policy(self):
        self.update(q.control, {"actor": "coordinator", "action": "cancel-policy", "task": "one", "human_reference": "direct request",
                     "policy": {"branch": "test", "workflow": "ci.yaml", "human_reference": "cancel exact own merged CI"}})

    def test_exact_merge_cancellation_only_after_verified_resources(self):
        spec = self.admit()
        self.set_cancel_policy()
        self.api.run_items = [{"id": 10, "head_sha": "merge", "head_branch": "test", "event": "push", "path": "ci.yaml@refs/heads/test", "status": "queued"}]
        op = {**spec, "kind": "cancel-merge-ci", "key": "cancel", "payload": {"run_id": 10}}
        with patch.object(q, "resource_proof", side_effect=Blocked("cleanup pending")):
            with self.assertRaises(Blocked): self.update(q.operation, op)
        for key, bad in (("head_sha", "other"), ("head_branch", "feature/task"), ("event", "workflow_dispatch"), ("path", "deploy.yaml@refs/heads/test")):
            old = self.api.run_items[0][key]; self.api.run_items[0][key] = bad
            with self.assertRaises(Blocked): self.update(q.operation, op)
            self.api.run_items[0][key] = old
        self.assertTrue(self.update(q.operation, op)["execute"])
        self.assertEqual(self.api.writes, [])

    def test_no_run_yet_and_active_run_keep_postmerge_phase_pending(self):
        spec = self.admit()
        self.set_cancel_policy()
        self.assertEqual(self.update(q.completion, spec)["action"], "post-merge-ci-pending")
        self.api.run_items = [{"id": 10, "head_sha": "merge", "head_branch": "test", "event": "push", "path": "ci.yaml@refs/heads/test", "status": "completed", "conclusion": "cancelled"}]
        result = self.update(q.completion, spec)
        self.assertEqual(result["action"], "completed")
        self.assertEqual(result["cancellation"]["runs"][0]["conclusion"], "cancelled")

    def test_existing_terminal_merge_ci_records_its_actual_result(self):
        spec = self.admit(); self.set_cancel_policy()
        self.api.run_items = [{"id": 10, "head_sha": "merge", "head_branch": "test", "event": "push", "path": "ci.yaml", "status": "completed", "conclusion": "failure"}]
        result = self.update(q.completion, spec)
        self.assertEqual(result["cancellation"]["runs"][0]["conclusion"], "failure")

    def test_second_queue_cannot_govern_same_pr(self):
        self.enroll(pr=7)
        second = q.Store(self.temp.name, "other")
        second.init({"coordinator_thread_id": "another"})
        with self.assertRaisesRegex(Blocked, "another queue"):
            second.update(0, lambda d: q.enroll(d, {"id": "two", "title": "two", "actor": "owner", "owner_thread_id": "owner", "authorization": self.auth, "target": self.target, "pr": 7}))

    def test_reorder_preserves_entries_and_pause_blocks_admission(self):
        self.enroll(); self.ready(); self.activate()
        with self.assertRaises(Blocked): self.update(q.control, {"actor": "coordinator", "human_reference": "reorder", "action": "reorder", "order": []})
        self.update(q.control, {"actor": "coordinator", "human_reference": "pause", "action": "pause-queue"})
        with self.assertRaises(Blocked): self.update(q.claim, {"actor": "coordinator"})

    def test_migration_preview_never_mutates_and_activation_requires_safe_cutover(self):
        source = {"schema": 1, "relay_id": "old", "active_thread_id": "owner", "entries": [
            {"order": 0, "thread_id": "owner", "status": "waiting_ci", "expected_prs": [{"number": 7}], "automation_id": "old-timer", "automation_status": "ACTIVE"}]}
        path = Path(self.temp.name) / "legacy.source"
        path.write_text(json.dumps(source)); original = path.read_bytes()
        preview = q.migration_preview(source)
        self.assertEqual(path.read_bytes(), original)
        self.update(q.import_relay, {"source_path": str(path), "source_digest": preview["source_digest"], "bindings": [
            {"id": "one", "title": "one", "owner_thread_id": "owner", "authorization": self.auth, "target": self.target, "pr": 7}]})
        with self.assertRaises(Blocked): self.activate()
        self.update(q.activate, {"actor": "coordinator", "automation": {"id": "new", "kind": "heartbeat", "status": "ACTIVE", "interval_minutes": 60, "target_thread_id": "coordinator"},
                    "owner_checkpoint_ack": "owner", "stopped_automation_ids": ["old-timer"], "source_digest": preview["source_digest"]})
        self.assertEqual(self.store.get()["mode"], "active")
        self.assertEqual(path.read_bytes(), original)

    def test_no_authorization_and_plan_limits_cannot_publish(self):
        with self.assertRaises(Blocked): self.enroll(authorization={})
        auth = deepcopy(self.auth); auth["limits"] = ["plan-only"]
        self.enroll(authorization=auth)
        with self.assertRaises(Blocked): self.ready()
        self.assertEqual(self.store.get()["entries"][0]["status"], "unready")
        # Planning may notify the designated coordinator without granting publication.
        self.assertTrue(self.update(q.operation, {"task": "one", "actor": "owner", "key": "intake", "kind": "notify", "payload": {"target_thread_id": "coordinator"}})["execute"])

    def test_existing_pr_readies_automatically_without_second_join(self):
        self.enroll(pr=7)
        self.assertEqual(self.store.get()["entries"][0]["status"], "ready")

    def test_same_diagnostic_cannot_reset_failure_escalation(self):
        spec = self.admit(); self.api.status_items[0]["status"] = "failure"
        self.update(q.tick, {"actor": "coordinator"})
        self.update(q.progress, {**spec, "phase": "diagnosed", "evidence": "new scoped trace"})
        with self.assertRaises(Blocked): self.update(q.progress, {**spec, "phase": "diagnosed", "evidence": "new scoped trace"})

    def test_after_release_recorded_source_and_exact_lease_receipt_are_used(self):
        self.admit()
        e = self.store.get()["entries"][0]
        e["target"].update(kind="member", lease_id="original-lease", workspace="fixture", member="app")
        released = deepcopy(self.info) | {"api": self.api, "namespace": "fixture", "head": "pool-marker", "branch": "main-01"}
        receipt = {"complete": True, "receipt": {"lease_id": "original-lease", "delivery_proof": {"head": "head"}}}
        with patch.object(q, "target_info", return_value=released), patch.object(q.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(receipt))):
            self.assertEqual(q.resource_proof(e)[0]["head"], "head")
            self.assertIn("--workspace", q.subprocess.run.call_args.args[0])
            self.assertIn(str(q.ROOT / "scripts/harness.py"), q.subprocess.run.call_args.args[0])
            q.merge_pr.merged_proof.assert_called_with(released["root"], self.api, 7, "test", "feature/task", "head", namespace='fixture')
            receipt["receipt"]["lease_id"] = "other-lease"
        with patch.object(q, "target_info", return_value=released), patch.object(q.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(receipt))):
            with self.assertRaises(Blocked): q.resource_proof(e)

    def test_live_target_adapter_and_lease_identity_are_checked(self):
        self.target_patch.stop()
        target = deepcopy(self.target) | {"kind": "member", "workspace": "fixture", "member": "app", "lease_id": "lease"}
        member = SimpleNamespace(name="app", path=Path(self.temp.name))
        ws = SimpleNamespace(marker_prefix="fixture", data={"members":{"app":{}}})
        def git(root, *args):
            if args[:2] == ("rev-parse", "--show-toplevel"): return self.temp.name
            if args[:3] == ("remote", "get-url", "origin"): return target["origin"]
            if args[:2] == ("branch", "--show-current"): return target["branch"]
            if args[:2] == ("rev-parse", "HEAD"): return "head"
            return ""
        with patch.object(q, "load_workspace", return_value=ws), patch.object(q, "member_for", return_value=member), patch.object(q, "select_checkout", return_value=ws), patch.object(q, "read", return_value={}), patch.object(q, "current", return_value=("1", {"lease_id": "lease", "checkout": self.temp.name, "hold": "review", "hold_scope": "merge", "hold_reference": "human scope"})), patch.object(q, "git", side_effect=git), patch.object(q, "for_repository", return_value=self.api):
            info = q.target_info(target)
            self.assertEqual(info["namespace"], "fixture")
            self.assertEqual((info["hold"], info["hold_scope"], info["hold_reference"]), ("review", "merge", "human scope"))
            target["lease_id"] = "stale"
            with self.assertRaises(Blocked): q.target_info(target)

    def test_origin_identity_preserves_port_and_rejects_credentials(self):
        self.assertNotEqual(q.origin_key("https://git.example:443/team/project.git"), q.origin_key("https://git.example:8443/team/project.git"))
        with self.assertRaises(Blocked): q.origin_key("https://token:secret@git.example/team/project.git")

    def test_live_target_origin_host_mismatch_is_rejected(self):
        self.target_patch.stop()
        def git(root, *args):
            if args[:2] == ("rev-parse", "--show-toplevel"): return self.temp.name
            if args[:3] == ("remote", "get-url", "origin"): return "https://other.example/team/project.git"
            return ""
        with patch.object(q, "git", side_effect=git), patch.object(q, 'read', return_value={}), patch.object(q, 'current', return_value=(None, None)), patch.object(q, "resolve_harness_checkout", return_value=Path(self.temp.name)), patch.object(q, "for_repository", return_value=self.api):
            with self.assertRaisesRegex(Blocked, "Origin host"): q.target_info(self.target)

    def test_harness_queue_checks_its_own_lease_and_preserves_legacy_unpooled_targets(self):
        self.target_patch.stop()
        def git(root, *args):
            if args[:2] == ('rev-parse', '--show-toplevel'): return self.temp.name
            if args[:3] == ('remote', 'get-url', 'origin'): return self.target['origin']
            if args[:2] == ('branch', '--show-current'): return self.target['branch']
            if args[:2] == ('rev-parse', 'HEAD'): return 'head'
            return ''
        lease = {'lease_id': 'harness-lease', 'checkout': self.temp.name, 'limits': ['no-merge'], 'hold': 'review'}
        with patch.object(q, 'git', side_effect=git), patch.object(q, 'resolve_harness_checkout', return_value=Path(self.temp.name)), patch.object(q, 'for_repository', return_value=self.api), patch.object(q, 'read', return_value={}) as read, patch.object(q, 'current', return_value=('1', lease)) as current:
            with self.assertRaisesRegex(Blocked, 'lease missing'):
                q.target_info(self.target)
            target = self.target | {'lease_id': 'harness-lease'}
            info = q.target_info(target)
            self.assertEqual(info['namespace'], 'harness')
            self.assertEqual(info['limits'], ['no-merge'])
            self.assertEqual(info['hold'], 'review')
            read.assert_called_with(Path(self.temp.name), 'harness')
            current.return_value = (None, None)
            self.assertIsNone(q.target_info(self.target)['namespace'])
            self.assertEqual(q.target_info(target, check_task=False, allow_released=True)['namespace'], 'harness')

    def test_pooled_harness_completion_uses_harness_end_check_and_exact_receipt(self):
        self.admit()
        e = self.store.get()['entries'][0]
        e['target']['lease_id'] = 'harness-lease'
        receipt = {'complete': True, 'receipt': {'lease_id': 'harness-lease', 'delivery_proof': {'head': 'head'}}}
        with patch.object(q, 'target_info', return_value=self.info | {'namespace': 'harness'}), patch.object(q.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(receipt))) as run:
            q.resource_proof(e)
            command = run.call_args.args[0]
            self.assertIn('--harness', command)
            self.assertNotIn('--workspace', command)
            receipt['receipt']['lease_id'] = 'reused-slot'
            run.return_value.stdout = json.dumps(receipt)
            with self.assertRaisesRegex(Blocked, 'another task'):
                q.resource_proof(e)

    def test_coordinator_rebind_requires_safe_checkpoint_and_new_activation(self):
        self.enroll()
        with self.assertRaises(Blocked): self.update(q.control, {"actor": "new", "action": "rebind-coordinator", "new_thread_id": "new", "human_reference": "direct rebind"})
        self.update(q.control, {"actor": "new", "action": "rebind-coordinator", "new_thread_id": "new", "human_reference": "direct rebind", "old_timer_stopped": True})
        self.assertEqual(self.store.get()["coordinator"]["thread_id"], "new")
        self.assertEqual(self.store.get()["mode"], "draft")

    def test_migration_snapshot_advancement_blocks_activation(self):
        source = {"schema": 1, "relay_id": "old", "active_thread_id": "owner", "entries": [
            {"order": 0, "thread_id": "owner", "status": "queued", "expected_prs": [{"number": 7}], "automation_id": "old", "automation_status": "ACTIVE"}]}
        path = Path(self.temp.name) / "legacy.source"; path.write_text(json.dumps(source)); preview = q.migration_preview(source)
        self.update(q.import_relay, {"source_path": str(path), "source_digest": preview["source_digest"], "bindings": [
            {"id": "one", "title": "one", "owner_thread_id": "owner", "authorization": self.auth, "target": self.target, "pr": 7}]})
        source["entries"][0]["status"] = "done"; path.write_text(json.dumps(source))
        with self.assertRaises(Blocked): self.update(q.activate, {"actor": "coordinator", "automation": {"id": "new", "kind": "heartbeat", "status": "ACTIVE", "interval_minutes": 60, "target_thread_id": "coordinator"}, "owner_checkpoint_ack": "owner", "stopped_automation_ids": ["old"], "source_digest": preview["source_digest"]})



if __name__ == "__main__":
    unittest.main()
