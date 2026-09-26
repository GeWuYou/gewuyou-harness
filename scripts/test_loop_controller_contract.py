#!/usr/bin/env python3
"""Regression checks for contract discovery and controller/worker boundaries."""

from __future__ import annotations

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

import validate_loop_controller_contract as contract


class ContractRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skills = self.root / "skills"
        for name in ("batch", "loop", "task"):
            package = f"gewuyou-multi-agent-{name}"
            shutil.copytree(contract.SKILL_ROOT / package, self.skills / package)
        guidance = self.root / "docs/development/agent-validation.md"
        guidance.parent.mkdir(parents=True)
        guidance.write_text("Repository validation guidance\n", encoding="utf-8")

    def test_current_routes_are_complete(self) -> None:
        self.assertEqual([], contract.validate_skill_contracts(self.skills))

    def test_prose_can_move_behind_an_explicit_reference(self) -> None:
        entry = self.skills / "gewuyou-multi-agent-loop/SKILL.md"
        # Preserve existing relative links in a sibling document, while making the
        # entrypoint a router with independently chosen labels and prose.
        relocated = entry.with_name("controller-guide.md")
        relocated.write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
        entry.write_text("Follow [the operation guide](controller-guide.md).\n", encoding="utf-8")
        self.assertEqual([], contract.validate_skill_contracts(self.skills))

    def test_missing_authority_is_detected(self) -> None:
        (self.skills / "gewuyou-multi-agent-batch/references/worker-contract.md").unlink()
        self.assertTrue(contract.validate_skill_contracts(self.skills))

    def test_existing_but_unreachable_authority_is_detected(self) -> None:
        entry = self.skills / "gewuyou-multi-agent-task/SKILL.md"
        entry.write_text("An entrypoint without a worker contract route.\n", encoding="utf-8")
        self.assertTrue(contract.validate_skill_contracts(self.skills))

    def test_broken_nested_link_is_detected(self) -> None:
        reference = self.skills / "gewuyou-multi-agent-batch/references/worker-contract.md"
        with reference.open("a", encoding="utf-8") as handle:
            handle.write("\nRead [recovery](missing-recovery.md).\n")
        self.assertTrue(contract.validate_skill_contracts(self.skills))

    def test_empty_authority_is_detected(self) -> None:
        reference = self.skills / "gewuyou-multi-agent-batch/references/worker-contract.md"
        reference.write_text("", encoding="utf-8")
        self.assertTrue(contract.validate_skill_contracts(self.skills))


class WorkerEvidenceTests(unittest.TestCase):
    def test_valid_closeout_and_advisory(self) -> None:
        evidence = contract.valid_worker_evidence() | {"suggested_follow_up": {"candidate": "slice-b"}}
        self.assertEqual([], contract.validate_worker_handoff(evidence, "valid"))

    def test_structured_evidence_arrays_remain_compatible(self) -> None:
        evidence = contract.valid_worker_evidence() | {
            "risks": [{"severity": "low", "detail": "Follow up locally"}],
            "blockers": [{"reason": "External authority required"}],
            "validation_evidence": {"status": "passed", "commands": [{"command": "validate", "exit_code": 0}]},
        }
        self.assertEqual([], contract.validate_worker_handoff(evidence, "structured-evidence"))

    def test_every_required_field_is_required(self) -> None:
        for field in contract.WORKER_REQUIRED_FIELDS:
            with self.subTest(field=field):
                evidence = contract.valid_worker_evidence()
                evidence.pop(field)
                self.assertTrue(contract.validate_worker_handoff(evidence, "missing"))

    def test_controller_fields_cannot_hide_in_otherwise_valid_evidence(self) -> None:
        for field in contract.WORKER_CONTROLLER_FIELDS:
            with self.subTest(field=field):
                evidence = contract.valid_worker_evidence() | {field: None}
                self.assertTrue(contract.validate_worker_handoff(evidence, "controller-field"))

    def test_retry_exhaustion_preserves_evidence_without_terminal_authority(self) -> None:
        evidence = contract.valid_worker_evidence() | {"round_status": "retry_exhausted"}
        self.assertTrue(contract.validate_worker_handoff(evidence, "lost-context"))
        evidence["required_context"] = {"failed_round": {"round_status": "retry_needed"}, "evidence": {}}
        self.assertEqual([], contract.validate_worker_handoff(evidence, "exhausted-evidence"))
        closeout = contract.valid_closeout(recovery_required=True)
        closeout["closeout_status"] = "retry_exhausted"
        self.assertTrue(contract.validate_outer_closeout(closeout, "not-terminal"))

    def test_malformed_worker_shapes_are_rejected(self) -> None:
        for field, value in (
            ("round_status", "COMPLETE"),
            ("round_status", []),
            ("implementation_result", None),
            ("changed_scope", "a/file.py"),
            ("commit", {"created": "false"}),
            ("commit", {"created": True, "sha": None, "title": None}),
            ("validation_evidence", {"status": "unknown", "commands": []}),
            ("validation_evidence", {"status": {}, "commands": []}),
            ("validation_evidence", {"status": "passed", "commands": "validate"}),
            ("required_context", []),
            ("suggested_follow_up", "complete the topic"),
        ):
            with self.subTest(field=field, value=value):
                self.assertTrue(contract.validate_worker_handoff(contract.valid_worker_evidence() | {field: value}, "malformed"))

    def test_commit_requires_both_authorization_and_isolation(self) -> None:
        self.assertEqual([], contract.validate_worker_dispatch({}, "default-no-commit"))
        for authorized in (False, True):
            for isolated in (False, True):
                with self.subTest(authorized=authorized, isolated=isolated):
                    findings = contract.validate_worker_dispatch(
                        {"commit_authority": True, "explicit_commit_authorization": authorized,
                         "independent_task_worktree": isolated}, "commit-authority"
                    )
                    self.assertEqual(not (authorized and isolated), bool(findings))
        self.assertTrue(contract.validate_worker_dispatch({"commit_authority": "true"}, "malformed-authority"))


class ControllerBehaviorTests(unittest.TestCase):
    def graph(self) -> dict:
        return contract.topology_graph([
            contract.topology_node("base", owned_scope=("backend/api",), status="dispatched"),
            contract.topology_node("dependent", depends_on=("base",), owned_scope=("frontend/src",)),
            contract.topology_node("independent", owned_scope=("scripts",), status="accepted"),
        ])

    def test_only_accepted_dependencies_unlock_a_node(self) -> None:
        for status in ("pending", "ready", "dispatched", "blocked", "accepted"):
            with self.subTest(status=status):
                graph = self.graph()
                graph["nodes"][0]["status"] = status
                ready = contract.topology_ready_nodes(graph)
                self.assertEqual(status == "accepted", "dependent" in ready)

    def test_stale_and_missing_dispatch_revisions_are_rejected(self) -> None:
        graph = self.graph()
        graph["nodes"][0]["status"] = "accepted"
        for revision in (None, 0, 2):
            with self.subTest(revision=revision):
                self.assertTrue(contract.validate_topology_dispatch(
                    graph, [{"node_id": "dependent", "topology_revision": revision}], "stale"
                ))
        self.assertEqual([], contract.validate_topology_dispatch(
            graph, [{"node_id": "dependent", "topology_revision": 1}], "current"
        ))

    def test_recovery_preserves_whole_graph_until_retry_or_settle(self) -> None:
        before = self.graph()
        self.assertEqual([], contract.validate_topology_recovery(before, copy.deepcopy(before), "base", "preserved"))
        mutations = (
            lambda graph: graph.update(topology_revision=2),
            lambda graph: graph["nodes"].pop(),
            lambda graph: graph["nodes"][0].update(owned_scope=["different"]),
            lambda graph: graph["nodes"][1].update(status="ready"),
        )
        for mutate in mutations:
            after = copy.deepcopy(before)
            mutate(after)
            self.assertTrue(contract.validate_topology_recovery(before, after, "base", "lost-state"))

    def test_recovery_must_resume_current_batch_before_dispatch(self) -> None:
        self.assertEqual([], contract.validate_controller_path(
            ("RECOVERY_COMPLETE", "RESUME_CURRENT_BATCH", "DISPATCH"), "resume"
        ))
        for target in ("WAIT", "COMPLETE", "DISPATCH_NEXT"):
            self.assertTrue(contract.validate_controller_transition(
                {"source_state": "RECOVERY_COMPLETE", "target_state": target}, "skip-resume"
            ))

    def test_pending_batches_or_failed_acceptance_prevent_completion(self) -> None:
        for pending, accepted in ((["slice-b"], True), ([], False)):
            self.assertTrue(contract.validate_controller_transition(
                {"source_state": "ACCEPTANCE_CHECK", "target_state": "COMPLETE",
                 "pending_batches": pending, "acceptance_passed": accepted}, "premature-complete"
            ))

    def test_existing_scenarios_still_pass(self) -> None:
        findings, _ = contract.run_validation()
        self.assertEqual([], findings)


if __name__ == "__main__":
    unittest.main()
