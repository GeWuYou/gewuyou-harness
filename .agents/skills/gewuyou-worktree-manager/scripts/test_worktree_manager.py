#!/usr/bin/env python3
"""End-to-end tests for the reusable worktree manager."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).with_name("worktree_manager.py")
sys.path.insert(0, str(SCRIPT.parent))
import worktree_manager


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=True)


FIXTURE_ENV = {
    "GEWUYOU_MARKER_PREFIX": "workspace",
    "GEWUYOU_POOL_BASE_REF": "origin/main",
    "GEWUYOU_SHARED_LINKS": json.dumps([[".env", ".env"]]),
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.autocrlf",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.safecrlf",
    "GIT_CONFIG_VALUE_1": "false",
}


class WorktreeManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._template = tempfile.TemporaryDirectory()
        base = Path(cls._template.name)
        remote = base / "remote.git"
        seed = base / "seed"
        repo = base / "workspace"
        cls._template_remote = remote.as_posix()
        with mock.patch.dict(os.environ, FIXTURE_ENV):
            run("git", "init", "--bare", str(remote), cwd=base)
            run("git", "init", "-b", "main", str(seed), cwd=base)
            run("git", "config", "user.email", "test@example.com", cwd=seed)
            run("git", "config", "user.name", "Test User", cwd=seed)
            (seed / "README.md").write_text("seed\n", encoding="utf-8")
            (seed / "Justfile").write_text("help:\n    @echo fixture\n", encoding="utf-8")
            run("git", "add", "README.md", "Justfile", cwd=seed)
            run("git", "commit", "-m", "seed", cwd=seed)
            run("git", "remote", "add", "origin", cls._template_remote, cwd=seed)
            run("git", "push", "-u", "origin", "main", cwd=seed)
            run("git", "clone", "--branch", "main", cls._template_remote, str(repo), cwd=base)
            run("git", "config", "user.email", "test@example.com", cwd=repo)
            run("git", "config", "user.name", "Test User", cwd=repo)
            (repo / ".git" / "info" / "exclude").write_text(".env\n", encoding="utf-8")
            (repo / ".worktree-shared.json").write_text(json.dumps({"links": []}), encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._template.cleanup()

    def setUp(self) -> None:
        # Fixture commits must not depend on the developer's global line-ending policy.
        env = mock.patch.dict(os.environ, FIXTURE_ENV)
        env.start()
        self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        # Task spaces must never land in the developer's real harness `.local/`.
        self.local = self.base / ".local-space"
        local = mock.patch.dict(os.environ, {"GEWUYOU_LOCAL_DIR": str(self.local)})
        local.start()
        self.addCleanup(local.stop)
        template_base = Path(self._template.name)
        for name in ("remote.git", "seed", "workspace"):
            shutil.copytree(template_base / name, self.base / name, symlinks=True)
        self.remote = self.base / "remote.git"
        self.seed = self.base / "seed"
        self.repo = self.base / "workspace"
        remote_url = self.remote.as_posix()
        for clone in (self.seed, self.repo):
            config = clone / ".git" / "config"
            config.write_text(config.read_text(encoding="utf-8").replace(self._template_remote, remote_url), encoding="utf-8")

    def cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo-dir", str(self.repo), *args],
            cwd=self.repo,
            text=True,
            capture_output=True,
            check=check,
        )

    def manager(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = [str(SCRIPT), "--repo-dir", str(self.repo), *args]
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(sys, "path", list(sys.path)), \
                mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                code = worktree_manager.main()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        result = subprocess.CompletedProcess(argv, code, stdout.getvalue(), stderr.getvalue())
        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, argv, result.stdout, result.stderr)
        return result

    def closeout(self, worker: Path) -> subprocess.CompletedProcess[str]:
        return self.manager("closeout", "--worktree", str(worker))

    def closeout_if_possible(self, worker: Path) -> subprocess.CompletedProcess[str]:
        return self.manager("closeout", "--worktree", str(worker), check=False)

    @staticmethod
    def call_quiet(fn, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)

    def test_multiple_delivered_tasks_reuse_one_slot_and_preserve_receipts(self):
        fixture = self.base / "runtime_fixture.py"
        fixture.write_text('''import json,os,sys,shutil
from pathlib import Path
task=os.environ['PREVIEW_TASK_ID']
instance='fixture-'+task
data=Path('.local/runtime')/task
tombstone=data.with_suffix('.destroyed')
status='destroyed' if tombstone.exists() else 'stopped'
if sys.argv[1]=='destroy':
    if '--dry-run' in sys.argv:
        status='planned'
    else:
        assert sys.argv[-2:]==['--confirm-instance',instance]
        shutil.rmtree(data)
        tombstone.touch()
        status='destroyed'
print(json.dumps({'schema':1,'checkout':str(Path.cwd()),'task':task,'instance':instance,'status':status,'resources_created':data.exists()}))
''')
        with (self.repo / ".git/info/exclude").open("a") as stream:
            stream.write("\n.local/\n")
        capabilities = {name: [sys.executable, str(fixture), name] for name in ("status", "destroy")}
        with mock.patch.dict(os.environ, {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps(capabilities)}):
            for number in range(3):
                self.manager("acquire", f"feature/task-{number}", "--goal", f"bounded task {number}")
                worker = self.repo / ".worktrees/01"
                task = worktree_manager.load_leases(self.repo)["1"]["lease_id"]
                data = worker / ".local/runtime" / task
                self.assertFalse(data.exists())
                for service in ("database", "objects", "cache"):
                    (data / service).mkdir(parents=True)
                    (data / service / "payload").write_text(f"task {number}")
                (worker / "README.md").write_text(f"task {number}\n")
                run("git", "add", "README.md", cwd=worker)
                run("git", "commit", "-m", f"feat(test): task {number}", cwd=worker)
                run("git", "push", "origin", "HEAD:main", cwd=worker)
                self.closeout(worker)
                self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
                self.assertFalse(data.exists())
                self.assertEqual(worktree_manager.load_leases(self.repo), {})
                result = self.manager("end-check", "--worktree", str(worker))
                self.assertTrue(json.loads(result.stdout)["complete"])
        self.assertEqual(len(list((self.repo / ".worktrees").iterdir())), 1)
        self.assertEqual(len(list((self.repo / ".git/workspace-task-receipts").glob("*.json"))), 3)

    def test_capacity_blocks_growth_but_allows_existing_slot_reuse(self):
        with mock.patch.dict(os.environ, {"GEWUYOU_MAX_WORKTREE_SLOTS": "1"}):
            self.manager("acquire", "feature/first")
            attempt = self.manager("acquire", "feature/second", check=False)
            self.assertIn("capacity", attempt.stderr)
            self.assertIn("01 feature/first: acquired, no commits yet", attempt.stderr)
            self.assertIn("recover '<slot>' --execute", attempt.stderr)
            worker = self.repo / ".worktrees/01"
            self.closeout(worker)
            self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
            self.manager("acquire", "feature/second")
        self.assertFalse((self.repo / ".worktrees/02").exists())

    def cherry_picked_task(self) -> tuple[Path, str]:
        self.manager("acquire", "feature/picked")
        worker = self.repo / ".worktrees/01"
        (worker / "picked.txt").write_text("work\n", encoding="utf-8")
        run("git", "add", "picked.txt", cwd=worker)
        run("git", "commit", "-m", "picked work", cwd=worker)
        run("git", "push", "origin", "feature/picked", cwd=worker)
        (self.seed / "other.txt").write_text("other\n", encoding="utf-8")
        run("git", "add", "other.txt", cwd=self.seed)
        run("git", "commit", "-m", "other", cwd=self.seed)
        run("git", "fetch", "origin", "feature/picked", cwd=self.seed)
        run("git", "cherry-pick", "FETCH_HEAD", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)
        run("git", "fetch", "origin", cwd=self.repo)
        return worker, run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip()

    def recover(self, *args: str, check: bool = True):
        with mock.patch("hosting.for_repository") as api:
            api.return_value.list_pulls.return_value = []
            return self.manager("recover", *args, check=check)

    def test_cherry_picked_task_stays_preserved_until_a_verified_disposition(self):
        worker, head = self.cherry_picked_task()
        result = json.loads(self.recover("1").stdout)["results"][0]
        self.assertEqual((result["action"], result["patches"]), ("preserve", "equivalent"))
        template = result["disposition_template"]
        self.assertEqual((template["branch"], template["head"]), ("feature/picked", head))

        disposition = self.base / "disposition.json"
        disposition.write_text(json.dumps(template), encoding="utf-8")
        preview = json.loads(self.recover("1", "--disposition-file", str(disposition)).stdout)["results"][0]
        self.assertEqual(preview["action"], "preserve")
        self.assertEqual(len(preview["disposition_problems"]), 3)
        rejected = self.recover("1", "--execute", "--disposition-file", str(disposition), check=False)
        self.assertIn("evidence is empty", rejected.stderr)
        # Equal patches alone never release a slot.
        self.assertEqual(json.loads(self.recover("1", "--execute").stdout)["results"][0]["action"], "preserve")
        self.assertIn("1", worktree_manager.load_leases(self.repo))

        template.update(replacement=run("git", "rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
                        reason="landed through the integration PR", evidence="scope compared with the replacement")
        disposition.write_text(json.dumps(template), encoding="utf-8")
        released = self.recover("1", "--execute", "--disposition-file", str(disposition))
        self.assertIn('"action": "recovered"', released.stdout)
        self.assertEqual(worktree_manager.load_leases(self.repo), {})

    def test_branch_with_merge_commits_is_never_called_equivalent(self):
        worker, _ = self.cherry_picked_task()
        run("git", "merge", "--no-edit", "origin/main", cwd=worker)
        result = json.loads(self.recover("1").stdout)["results"][0]
        self.assertEqual((result["action"], result["patches"]), ("preserve", "undetermined"))
        self.assertNotIn("disposition_template", result)

    def test_different_patch_offers_no_disposition(self):
        self.manager("acquire", "feature/own")
        worker = self.repo / ".worktrees/01"
        (worker / "own.txt").write_text("own\n", encoding="utf-8")
        run("git", "add", "own.txt", cwd=worker)
        run("git", "commit", "-m", "own", cwd=worker)
        result = json.loads(self.recover("1").stdout)["results"][0]
        self.assertEqual((result["action"], result["patches"]), ("preserve", "different"))
        self.assertNotIn("disposition_template", result)

    def test_merged_pr_head_mismatch_names_ancestry_release(self):
        self.manager("acquire", "feature/queued")
        worker = self.repo / ".worktrees/01"
        (worker / "queued.txt").write_text("queued\n", encoding="utf-8")
        run("git", "add", "queued.txt", cwd=worker)
        run("git", "commit", "-m", "queued", cwd=worker)
        self.closeout(worker)
        release = ("release", "--worktree", str(worker), "--merged-pr", "7", "--base", "main")
        with mock.patch("hosting.for_repository"), \
                mock.patch("merge_pr.merged_proof", side_effect=worktree_manager.Blocked("identity mismatch")):
            unmerged = self.manager(*release, check=False)
            self.assertNotIn("--confirm-integrated", unmerged.stderr)
            run("git", "push", "origin", "HEAD:main", cwd=worker)
            delivered = self.manager(*release, check=False)
        self.assertNotEqual(delivered.returncode, 0)
        self.assertIn("--confirm-integrated origin/main", delivered.stderr)
        self.assertIn("1", worktree_manager.load_leases(self.repo))

    def test_runtime_failure_keeps_the_product_reason(self):
        script = "import sys; sys.exit('Runtime belongs to another task')"
        capabilities = {name: [sys.executable, "-c", script] for name in ("status", "destroy")}
        with mock.patch.dict(os.environ, {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps(capabilities)}):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "Runtime belongs to another task"):
                worktree_manager.runtime_cleanup(self.repo, {"lease_id": "task"})

    def test_acquire_prints_runtime_identity_for_runtime_members(self):
        with mock.patch.dict(os.environ, {"GEWUYOU_RUNTIME_CAPABILITIES": "{}", "GEWUYOU_WORKSPACE": "lab",
                                          "GEWUYOU_MEMBER": "app"}):
            output = self.manager("acquire", "feature/runtime").stdout
        lease = worktree_manager.load_leases(self.repo)["1"]["lease_id"]
        self.assertIn(f"PREVIEW_TASK_ID={lease}", output)
        self.assertIn("run --workspace lab --member app --checkout", output)

    def bind_capabilities(self):
        """Binding fails while the slot holds a `foreign` marker, like a leftover receipt of another task."""
        code = ("import json,os,sys;from pathlib import Path\n"
                "if Path('.local/foreign').exists(): sys.exit('owned by standalone')\n"
                "print(json.dumps({'schema':1,'checkout':str(Path.cwd()),'task':os.environ['PREVIEW_TASK_ID'],"
                "'instance':'i','status':'bound','resources_created':False}))")
        with (self.repo / ".git/info/exclude").open("a", encoding="utf-8") as stream:
            stream.write("\n.local/\n")
        return mock.patch.dict(os.environ, {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps(
            {name: [sys.executable, "-c", code] for name in ("status", "destroy", "bind")})})

    def idle_slots(self, count: int) -> None:
        for number in range(1, count + 1):
            self.manager("acquire", f"feature/idle-{number}")
        for number in range(1, count + 1):
            worker = self.repo / f".worktrees/{number:02d}"
            self.closeout(worker)
            self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")

    def block_slot(self, number: int) -> None:
        folder = self.repo / f".worktrees/{number:02d}/.local"
        folder.mkdir(exist_ok=True)
        (folder / "foreign").touch()

    def test_acquire_skips_an_idle_slot_that_cannot_be_bound(self):
        self.idle_slots(2)
        self.block_slot(1)
        with self.bind_capabilities():
            output = self.manager("acquire", "feature/next").stdout
        self.assertIn("Skipped idle slot 01", output)
        self.assertIn("owned by standalone", output)
        self.assertIn("--confirm-instance", output)
        self.assertEqual(list(worktree_manager.load_leases(self.repo)), ["2"])
        self.assertEqual(run("git", "branch", "--show-current", cwd=self.repo / ".worktrees/01").stdout.strip(), "pool/01")
        self.assertTrue((self.repo / ".worktrees/01/.local/foreign").exists())

    def test_acquire_reports_every_unbindable_slot_when_the_pool_is_full(self):
        self.idle_slots(2)
        self.block_slot(1)
        self.block_slot(2)
        with self.bind_capabilities(), mock.patch.dict(os.environ, {"GEWUYOU_MAX_WORKTREE_SLOTS": "2"}):
            failed = self.manager("acquire", "feature/next", check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("Skipped idle slot 01", failed.stderr)
        self.assertIn("Skipped idle slot 02", failed.stderr)
        self.assertEqual(worktree_manager.load_leases(self.repo), {})
        self.assertEqual(run("git", "branch", "--list", "feature/next", cwd=self.repo).stdout, "")
        self.assertFalse((self.repo / ".worktrees/03").exists())

    def test_interrupted_bind_keeps_a_recorded_task(self):
        with mock.patch.object(worktree_manager, "runtime_bind", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.manager("acquire", "feature/interrupted")
        self.assertEqual(worktree_manager.load_leases(self.repo)["1"]["branch"], "feature/interrupted")

    def test_failed_lease_write_returns_the_slot_to_the_pool(self):
        with mock.patch.object(worktree_manager, "save_leases", side_effect=OSError("disk full")), \
                mock.patch.object(worktree_manager, "runtime_bind") as bind:
            failed = self.manager("acquire", "feature/unsaved", check=False)
        self.assertIn("disk full", failed.stderr)
        bind.assert_not_called()
        self.manager("acquire", "feature/unsaved")
        self.assertEqual(list(worktree_manager.load_leases(self.repo)), ["1"])

    def test_hold_and_uncommitted_source_are_not_complete(self):
        self.manager("acquire", "feature/held", "--limit", "no-merge")
        worker = self.repo / ".worktrees/01"
        self.manager("record", "--worktree", str(worker), "--hold", "required human action")
        self.assertNotEqual(self.closeout_if_possible(worker).returncode, 0)
        result = self.manager("end-check", "--worktree", str(worker), check=False)
        self.assertFalse(json.loads(result.stdout)["complete"])
        self.assertEqual(json.loads(result.stdout)["state"], "human-hold")
        self.manager("record", "--worktree", str(worker), "--clear-hold")
        (worker / "README.md").write_text("pending change")
        result = self.manager("end-check", "--worktree", str(worker), check=False)
        self.assertEqual(json.loads(result.stdout)["state"], "uncommitted")

    def test_hold_scope_requires_reference_preserves_reason_and_never_releases(self):
        self.manager("acquire", "feature/review")
        worker = self.repo / ".worktrees/01"
        self.manager("record", "--worktree", str(worker), "--hold", "owner approval before merge")
        before = worktree_manager.load_leases(self.repo)
        for args in [("--hold-scope", "merge"), ("--hold-reference", "human"),
                     ("--hold-scope", "merge", "--hold-reference", " "),
                     ("--clear-hold", "--hold-scope", "merge", "--hold-reference", "human")]:
            result = self.manager("record", "--worktree", str(worker), *args, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(worktree_manager.load_leases(self.repo), before)
        self.manager("record", "--worktree", str(worker), "--hold-scope", "merge", "--hold-reference", "direct human instruction")
        lease = worktree_manager.load_leases(self.repo)["1"]
        self.assertEqual(lease["hold"], "owner approval before merge")
        self.assertEqual(lease["hold_scope"], "merge")
        self.assertEqual(lease["hold_reference"], "direct human instruction")
        self.assertNotEqual(self.closeout_if_possible(worker).returncode, 0)
        self.assertNotEqual(self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main", check=False).returncode, 0)
        self.manager("record", "--worktree", str(worker), "--hold", "new human decision")
        lease = worktree_manager.load_leases(self.repo)["1"]
        self.assertNotIn("hold_scope", lease)
        self.assertNotIn("hold_reference", lease)
        self.manager("record", "--worktree", str(worker), "--hold-scope", "merge", "--hold-reference", "another instruction")
        self.manager("record", "--worktree", str(worker), "--clear-hold")
        lease = worktree_manager.load_leases(self.repo)["1"]
        for key in ("hold", "hold_scope", "hold_reference"):
            self.assertNotIn(key, lease)
        result = self.manager("record", "--worktree", str(worker), "--hold-scope", "merge", "--hold-reference", "human", check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_release_refuses_active_checkout_command(self):
        self.manager("acquire", "feature/busy")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        with worktree_manager.task_state.command_guard(worker):
            with self.assertRaisesRegex(RuntimeError, "in use"):
                self.call_quiet(worktree_manager.release, self.repo, worker, "origin/main")
        self.assertIn("1", worktree_manager.load_leases(self.repo))

    def test_audit_lists_external_worktrees_without_counting_capacity(self):
        outside = self.base / "external"
        run("git", "worktree", "add", "--detach", str(outside), "origin/main", cwd=self.repo)
        (outside / "README.md").write_text("unfinished independent work")
        report = json.loads(self.manager("audit", "--json").stdout)
        self.assertEqual(report["external_worktrees"][0]["path"], str(outside))
        self.assertEqual(report["external_worktrees"][0]["outcome"], "external-uncommitted")
        self.assertFalse(any(row["slot"] for row in report["slots"]))

    def test_inaccessible_external_checkout_does_not_block_pool_completion(self):
        outside = self.base / "external"
        run("git", "worktree", "add", "--detach", str(outside), "origin/main", cwd=self.repo)
        (outside / "README.md").write_text("preserve independent work")
        (outside / ".git").unlink()
        self.manager("acquire", "feature/owned")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
        report = json.loads(self.manager("audit", "--json").stdout)
        external = report["external_worktrees"][0]
        self.assertEqual(external["outcome"], "external-unavailable")
        self.assertIsNone(external["changes"])
        self.assertTrue(external["error"])
        self.assertTrue(json.loads(self.manager("end-check", "--worktree", str(worker)).stdout)["complete"])
        self.assertEqual((outside / "README.md").read_text(), "preserve independent work")
        self.assertIn(outside.as_posix(), run("git", "worktree", "list", "--porcelain", cwd=self.repo).stdout)

    def test_offline_linked_pr_and_user_merge_deferral_are_distinct(self):
        self.manager("acquire", "feature/linked")
        leases = worktree_manager.load_leases(self.repo)
        leases["1"]["pr"] = {"number": 1, "head": "source"}
        worktree_manager.save_leases(self.repo, leases)
        row = next(r for r in json.loads(self.manager("audit").stdout)["slots"] if r["slot"] == 1)
        self.assertEqual(row["outcome"], "pr-linked-not-probed")
        self.manager("record", "--worktree", str(self.repo / ".worktrees/01"), "--limit", "no-merge")
        report = json.loads(self.manager("end-check", "--worktree", str(self.repo / ".worktrees/01"), check=False).stdout)
        self.assertEqual(report["state"], "merge-deferred")
        self.assertFalse(report["complete"])

    def test_record_adds_limits_and_resumes_only_the_explicitly_cleared_limit(self):
        self.manager("acquire", "feature/limits", "--limit", "no-merge")
        worker = self.repo / ".worktrees/01"
        self.manager("record", "--worktree", str(worker), "--limit", "no-commit")
        self.assertEqual(set(worktree_manager.load_leases(self.repo)["1"]["limits"]), {"no-commit", "no-merge"})
        self.manager("record", "--worktree", str(worker), "--clear-limit", "no-merge")
        self.assertEqual(worktree_manager.load_leases(self.repo)["1"]["limits"], ["no-commit"])

    def test_record_rejects_foreign_checkout_even_with_matching_legacy_branch(self):
        self.manager("acquire", "feature/same-name")
        leases = worktree_manager.load_leases(self.repo)
        leases["1"].pop("checkout")
        worktree_manager.save_leases(self.repo, leases)
        foreign = self.base / "foreign"
        run("git", "clone", str(self.remote), str(foreign), cwd=self.base)
        worker = foreign / ".worktrees/01"
        run("git", "worktree", "add", "-b", "feature/same-name", str(worker), "origin/main", cwd=foreign)
        result = self.manager("record", "--worktree", str(worker), "--limit", "no-merge", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(worktree_manager.load_leases(self.repo), leases)

    def test_empty_stale_task_is_not_mistaken_for_delivered_work(self):
        self.manager("acquire", "feature/not-started")
        (self.seed / "README.md").write_text("unrelated target update")
        run("git", "add", "README.md", cwd=self.seed)
        run("git", "commit", "-m", "unrelated", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)
        run("git", "fetch", "origin", cwd=self.repo)
        row = next(r for r in json.loads(self.manager("audit").stdout)["slots"] if r["slot"] == 1)
        self.assertEqual(row["outcome"], "acquired-not-delivered")

    def test_allocation_never_recovers_other_tasks_before_growing_pool(self):
        self.manager("acquire", "feature/unbound")
        worker = self.repo / ".worktrees/01"
        (worker / "README.md").write_text("committed task with pending PR association")
        run("git", "add", "README.md", cwd=worker)
        run("git", "commit", "-m", "feat(test): unbound task", cwd=worker)
        before = worktree_manager.load_leases(self.repo)["1"].copy()
        with mock.patch.object(worktree_manager, "recover_tasks", return_value=[]) as recover:
            self.call_quiet(worktree_manager.acquire, self.repo, "feature/other", None)
        recover.assert_not_called()
        self.assertEqual(worktree_manager.load_leases(self.repo)["2"]["branch"], "feature/other")
        self.assertIn("1", worktree_manager.load_leases(self.repo))
        self.assertEqual(worktree_manager.load_leases(self.repo)["1"], before)

    def test_acquire_assigns_unique_lease_and_cleanup_failure_preserves_it(self):
        self.manager("acquire", "feature/runtime")
        worker = self.repo / ".worktrees/01"
        leases = worktree_manager.load_leases(self.repo)
        self.assertEqual(leases["1"]["checkout"], str(worker))
        self.assertEqual(len(leases["1"]["lease_id"]), 32)
        self.closeout(worker)
        with mock.patch.object(worktree_manager, "runtime_cleanup", side_effect=worktree_manager.WorktreeManagerError("cleanup failed")):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "cleanup failed"):
                self.call_quiet(worktree_manager.release, self.repo, worker, "origin/main")
        self.assertIn("1", worktree_manager.load_leases(self.repo))
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/runtime")

    def test_release_recovers_after_branch_deletion_before_lease_save(self):
        self.manager("acquire", "feature/recycle")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        original = worktree_manager.save_leases
        def interrupted(root, leases):
            if not leases:
                raise OSError("interrupted before final lease save")
            return original(root, leases)
        with mock.patch.object(worktree_manager, "save_leases", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.call_quiet(worktree_manager.release, self.repo, worker, "origin/main")
        lease = worktree_manager.load_leases(self.repo)["1"]
        self.assertEqual(lease["release_phase"], "marker-restored")
        self.assertEqual(lease["recycle_marker"], "pool/01")
        self.call_quiet(worktree_manager.release, self.repo, worker, "origin/main")
        self.assertEqual(worktree_manager.load_leases(self.repo), {})
        self.assertTrue(worktree_manager.end_check(self.repo, worker)["complete"])

    def test_release_resumes_with_pinned_marker_and_base_after_configuration_changes(self):
        self.manager("acquire", "feature/interrupted")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        run("git", "commit", "--allow-empty", "-m", "dev base", cwd=self.seed)
        run("git", "push", "origin", "HEAD:dev", cwd=self.seed)
        with mock.patch.object(worktree_manager, "restore_marker", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.call_quiet(worktree_manager.release, self.repo, worker, "origin/main")

        lease = worktree_manager.load_leases(self.repo)["1"]
        self.assertEqual(lease["release_phase"], "resources-destroyed")
        self.assertEqual(lease["recycle_marker"], "pool/01")
        self.assertEqual(lease["recycle_base_ref"], "origin/main")
        with mock.patch.dict(os.environ, {"GEWUYOU_POOL_BASE_REF": "origin/dev"}):
            resumed = self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
        self.assertIn(f"pool/01 | origin/main @ {lease['recycle_base']}", resumed.stdout)
        self.assertEqual(run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip(), lease["recycle_base"])
        self.assertTrue(worktree_manager.end_check(self.repo, worker)["complete"])

    def test_legacy_interrupted_release_finishes_on_its_original_marker(self):
        worker = self.repo / ".worktrees/01"
        for phase in ("resources-cleared", "marker-restored"):
            with self.subTest(phase=phase):
                self.manager("acquire", "feature/old-release")
                self.closeout(worker)
                run("git", "branch", "-m", "pool/01", "main-01", cwd=self.repo)
                leases = worktree_manager.load_leases(self.repo)
                base = run("git", "rev-parse", "origin/main", cwd=self.repo).stdout.strip()
                leases["1"].update(release_phase=phase, recycle_base=base)
                if phase == "marker-restored":
                    run("git", "switch", "main-01", cwd=worker)
                worktree_manager.save_leases(self.repo, leases)
                self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
                self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "main-01")
                self.assertTrue(worktree_manager.end_check(self.repo, worker)["complete"])

        self.manager("reconcile", "--confirm", "01")
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "pool/01")

    def test_missing_checkout_does_not_discard_active_lease(self):
        self.manager("acquire", "feature/lost-checkout")
        worker = self.repo / ".worktrees/01"
        before = worktree_manager.load_leases(self.repo)
        run("git", "worktree", "remove", str(worker), cwd=self.repo)
        attempt = self.manager("acquire", "feature/other", check=False)
        self.assertNotEqual(attempt.returncode, 0)
        self.assertIn("task lease", attempt.stderr)
        self.assertEqual(before, worktree_manager.load_leases(self.repo))

    def test_status_does_not_create_the_pool(self) -> None:
        self.assertFalse((self.repo / ".worktrees").exists())

        status = self.manager("status", "--json")

        self.assertEqual(len(json.loads(status.stdout)["worktrees"]), 1)
        self.assertFalse((self.repo / ".worktrees").exists())

    def test_acquire_status_and_release_reuse_numbered_slot(self) -> None:
        acquired = self.cli("acquire", "feature/runtime-target")
        worker = self.repo / ".worktrees" / "01"
        self.assertIn(str(worker), acquired.stdout)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/runtime-target")

        occupied = self.cli("status", "--json")
        rows = json.loads(occupied.stdout)["worktrees"]
        self.assertEqual(next(row for row in rows if row["path"] == str(worker))["state"], "occupied")
        lease_id = next(iter(worktree_manager.load_leases(self.repo).values()))["lease_id"]
        space = self.local / "tasks" / lease_id
        self.assertIn(str(space / "scratch"), acquired.stdout)
        (space / "evidence" / "result.json").write_text("{}", encoding="utf-8")
        (space / "scratch" / "image.tar").write_text("bulk", encoding="utf-8")

        self.cli("closeout", "--worktree", str(worker))
        preview = self.cli("release", "--worktree", str(worker))
        self.assertIn("Awaiting developer integration confirmation", preview.stdout)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/runtime-target")
        self.assertTrue((space / "scratch" / "image.tar").exists())

        released = self.cli("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
        self.assertIn("Released Worktree", released.stdout)
        self.assertFalse((space / "scratch").exists())
        self.assertTrue((space / "evidence" / "result.json").exists())
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "pool/01")
        self.assertEqual(
            run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip(),
            run("git", "rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )
        self.assertIn("available", self.cli("status").stdout)

    def test_acquire_reuses_stale_clean_detached_slot_after_fetch(self) -> None:
        worker = self.repo / ".worktrees" / "01"
        run("git", "worktree", "add", "--detach", str(worker), "origin/main", cwd=self.repo)
        (self.seed / "advance.txt").write_text("advance\n", encoding="utf-8")
        run("git", "add", "advance.txt", cwd=self.seed)
        run("git", "commit", "-m", "advance main", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)

        acquired = self.manager("acquire", "feature/reuse-stale-slot")

        self.assertIn(str(worker), acquired.stdout)
        self.assertEqual(
            run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip(),
            run("git", "rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/reuse-stale-slot")

    def test_reconcile_converts_selected_legacy_slots_to_pool_branches(self) -> None:
        worker = self.repo / ".worktrees" / "01"
        run("git", "worktree", "add", "-b", "main-01", str(worker), "origin/main", cwd=self.repo)
        status = json.loads(self.manager("status", "--json").stdout)
        self.assertEqual(status["pool_base_ref"], "origin/main")
        self.assertEqual(status["worktrees"][1]["branch"], "main-01")
        self.assertEqual(status["worktrees"][1]["state"], "available")
        (self.seed / "advance.txt").write_text("advance\n", encoding="utf-8")
        run("git", "add", "advance.txt", cwd=self.seed)
        run("git", "commit", "-m", "advance main", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)

        reconciled = self.manager("reconcile", "--confirm", "01")

        self.assertIn("pool/01", reconciled.stdout)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "pool/01")
        self.assertEqual(run("git", "branch", "--list", "main-01", cwd=self.repo).stdout.strip(), "")
        self.assertIn("renamed", run("git", "reflog", "show", "pool/01", cwd=self.repo).stdout)
        self.assertEqual(
            run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip(),
            run("git", "rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )
        self.assertEqual(
            subprocess.run(
                ["git", "config", "--get", "branch.pool/01.remote"],
                cwd=self.repo,
                text=True,
                capture_output=True,
                check=False,
            ).returncode,
            1,
        )

    def test_pool_base_switch_recycles_slots_parked_on_published_previous_base(self) -> None:
        run("git", "switch", "-c", "test", cwd=self.seed)
        (self.seed / "test-only.txt").write_text("test\n", encoding="utf-8")
        run("git", "add", "test-only.txt", cwd=self.seed)
        run("git", "commit", "-m", "test branch only", cwd=self.seed)
        run("git", "push", "origin", "test", cwd=self.seed)
        run("git", "switch", "main", cwd=self.seed)
        (self.seed / "main-only.txt").write_text("main\n", encoding="utf-8")
        run("git", "add", "main-only.txt", cwd=self.seed)
        run("git", "commit", "-m", "main branch only", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)
        run("git", "fetch", "origin", cwd=self.repo)
        parked = self.repo / ".worktrees" / "01"
        run("git", "worktree", "add", "-b", "pool/01", str(parked), "origin/main", cwd=self.repo)
        diverged = self.repo / ".worktrees" / "02"
        run("git", "worktree", "add", "-b", "main-02", str(diverged), "origin/main", cwd=self.repo)
        (diverged / "local.txt").write_text("local\n", encoding="utf-8")
        run("git", "add", "local.txt", cwd=diverged)
        run("git", "commit", "-m", "local-only work", cwd=diverged)

        with mock.patch.dict(os.environ, {"GEWUYOU_POOL_BASE_REF": "origin/test"}):
            rejected = self.manager("reconcile", "--confirm", "02", check=False)
            reconciled = self.manager("reconcile", "--confirm", "01")

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("dirty or occupied", rejected.stderr)
        self.assertIn("pool/01 | origin/test", reconciled.stdout)
        self.assertEqual(
            run("git", "rev-parse", "HEAD", cwd=parked).stdout.strip(),
            run("git", "rev-parse", "origin/test", cwd=self.repo).stdout.strip(),
        )

    def test_dev_pool_reports_and_restores_configured_base_after_origin_default_changes(self):
        self.manager("acquire", "feature/dev-pool")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        run("git", "branch", "-m", "pool/01", "main-01", cwd=self.repo)
        run("git", "commit", "--allow-empty", "-m", "dev base", cwd=self.seed)
        run("git", "push", "origin", "HEAD:dev", cwd=self.seed)
        run("git", "fetch", "origin", cwd=self.repo)
        run("git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main", cwd=self.repo)
        dev_head = run("git", "rev-parse", "origin/dev", cwd=self.repo).stdout.strip()
        with mock.patch.dict(os.environ, {"GEWUYOU_POOL_BASE_REF": ""}):
            main = json.loads(self.manager("status", "--json").stdout)
            self.assertEqual(main["pool_base_ref"], "origin/main")
            self.assertNotEqual(main["pool_base_sha"], dev_head)
        with mock.patch.dict(os.environ, {"GEWUYOU_POOL_BASE_REF": "origin/dev"}):
            released = self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main")
            for command in ("status", "doctor", "audit"):
                with self.subTest(command=command):
                    data = json.loads(self.manager(command, "--json").stdout)
                    self.assertEqual(data["pool_base_ref"], "origin/dev")
                    self.assertEqual(data["pool_base_sha"], dev_head)
        self.assertIn(f"pool/01 | origin/dev @ {dev_head}", released.stdout)
        self.assertEqual(run("git", "rev-parse", "HEAD", cwd=worker).stdout.strip(), dev_head)
        self.assertEqual(run("git", "branch", "--list", "main-01", cwd=self.repo).stdout.strip(), "")

    def test_conflicting_markers_and_external_checkout_block_slot_mutation(self):
        worker = self.repo / ".worktrees/01"
        run("git", "worktree", "add", "-b", "main-01", str(worker), "origin/main", cwd=self.repo)
        external = self.base / "external"
        run("git", "worktree", "add", "-b", "pool/01", str(external), "origin/main", cwd=self.repo)
        result = self.manager("reconcile", "--confirm", "01", check=False)
        self.assertIn("conflicting pool markers", result.stderr)
        self.assertEqual(run("git", "branch", "--show-current", cwd=external).stdout.strip(), "pool/01")
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "main-01")
        run("git", "switch", "--detach", cwd=worker)
        run("git", "branch", "-d", "main-01", cwd=self.repo)
        result = self.manager("acquire", "feature/blocked", check=False)
        self.assertIn("checked out outside its slot", result.stderr)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "")

    def test_slot_namespace_conflict_and_reserved_task_names(self):
        for branch in ("main-01", "pool/01", "pool", "pool/01/topic"):
            with self.subTest(branch=branch):
                self.assertIn("invalid or reserved task branch", self.manager("acquire", branch, check=False).stderr)
        run("git", "branch", "pool", "origin/main", cwd=self.repo)
        blocked = self.manager("acquire", "feature/blocked", check=False)
        self.assertIn("pool marker pool/01 conflicts with local branch pool", blocked.stderr)
        self.assertFalse((self.repo / ".worktrees").exists())

    def test_release_preserves_unpublished_dormant_marker(self):
        self.manager("acquire", "feature/closed")
        worker = self.repo / ".worktrees/01"
        self.closeout(worker)
        run("git", "commit", "--allow-empty", "-m", "unpublished", cwd=self.repo)
        unpublished = run("git", "rev-parse", "HEAD", cwd=self.repo).stdout.strip()
        run("git", "branch", "-m", "pool/01", "main-01", cwd=self.repo)
        run("git", "branch", "-f", "main-01", unpublished, cwd=self.repo)
        blocked = self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main", check=False)
        self.assertIn("contains unpublished commits", blocked.stderr)
        self.assertEqual(run("git", "rev-parse", "main-01", cwd=self.repo).stdout.strip(), unpublished)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/closed")
        self.assertNotIn("release_phase", worktree_manager.load_leases(self.repo)["1"])

    def test_reconcile_refuses_detached_worktree_with_unmerged_commit(self) -> None:
        worker = self.repo / ".worktrees" / "01"
        run("git", "worktree", "add", "--detach", str(worker), "origin/main", cwd=self.repo)
        (worker / "unmerged.txt").write_text("unmerged\n", encoding="utf-8")
        run("git", "add", "unmerged.txt", cwd=worker)
        run("git", "commit", "-m", "unmerged work", cwd=worker)

        rejected = self.manager("reconcile", "--confirm", "01", check=False)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("dirty or occupied", rejected.stderr)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "")

    def test_release_rejects_confirmation_without_integrated_branch(self) -> None:
        self.manager("acquire", "feature/runtime-target")
        worker = self.repo / ".worktrees" / "01"
        (worker / "worker.txt").write_text("worker\n", encoding="utf-8")
        run("git", "add", "worker.txt", cwd=worker)
        run("git", "commit", "-m", "worker change", cwd=worker)
        self.closeout(worker)

        rejected = self.manager("release", "--worktree", str(worker), "--confirm-integrated", "origin/main", check=False)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("does not contain task branch", rejected.stderr)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/runtime-target")

    def test_release_fetches_before_validating_integration_confirmation(self) -> None:
        self.manager("acquire", "feature/runtime-target")
        worker = self.repo / ".worktrees" / "01"
        (worker / "worker.txt").write_text("worker\n", encoding="utf-8")
        run("git", "add", "worker.txt", cwd=worker)
        run("git", "commit", "-m", "worker change", cwd=worker)
        self.closeout(worker)
        run("git", "push", "origin", "feature/runtime-target", cwd=worker)

        run("git", "fetch", "origin", "feature/runtime-target", cwd=self.seed)
        run("git", "merge", "--ff-only", "origin/feature/runtime-target", cwd=self.seed)
        run("git", "push", "origin", "main", cwd=self.seed)

        released = self.manager(
            "release", "--worktree", str(worker), "--confirm-integrated", "origin/main"
        )

        self.assertIn("Released Worktree", released.stdout)

    def test_acquire_rejects_codex_prefix_without_creating_a_task(self) -> None:
        for branch in ('codex/new-task', 'Codex/new-task'):
            with self.subTest(branch=branch):
                result = self.manager('acquire', branch, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('task type', result.stderr)
                self.assertFalse((self.repo / '.worktrees').exists())
                self.assertFalse(worktree_manager.branch_exists(self.repo, branch))
                self.assertEqual(worktree_manager.load_leases(self.repo), {})

    def test_acquire_rejects_duplicate_remote_or_local_branch(self) -> None:
        self.manager("acquire", "feature/runtime-target")
        duplicate = self.manager("acquire", "feature/runtime-target", check=False)
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertIn("branch already exists", duplicate.stderr)

    def test_acquire_applies_shared_links_to_existing_available_slot(self) -> None:
        worker = self.repo / ".worktrees" / "01"
        worker.parent.mkdir()
        run("git", "-C", str(self.repo), "worktree", "add", "--detach", str(worker), "origin/main", cwd=self.repo)
        (self.repo / ".env").write_text("shared\n", encoding="utf-8")
        (self.repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )

        self.manager("acquire", "feature/reuse-slot")

        self.assertTrue((worker / ".env").is_symlink())

    def test_reconcile_rebuilds_a_stale_shared_link(self) -> None:
        worker = self.repo / ".worktrees" / "01"
        run("git", "worktree", "add", "--detach", str(worker), "origin/main", cwd=self.repo)
        (self.repo / ".env").write_text("shared\n", encoding="utf-8")
        (self.repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )
        (worker / ".env").symlink_to("missing.env")

        self.manager("reconcile", "--confirm", "01")

        self.assertEqual((worker / ".env").resolve(), (self.repo / ".env").resolve())

    def test_acquire_recovers_lowest_safe_marker_slot(self) -> None:
        run("git", "branch", "main-03", "origin/main", cwd=self.repo)

        acquired = self.manager("acquire", "feature/recover-slot")
        worker = self.repo / ".worktrees" / "03"

        self.assertIn(str(worker), acquired.stdout)
        self.assertTrue(worker.is_dir())
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "feature/recover-slot")
        self.assertFalse((self.repo / ".worktrees" / "01").exists())

    def test_repair_restores_safe_marker_slot_to_idle_pool(self) -> None:
        run("git", "branch", "main-03", "origin/main", cwd=self.repo)

        repaired = self.manager("repair", "--confirm", "03")
        worker = self.repo / ".worktrees" / "03"

        self.assertIn("Repaired Worktree", repaired.stdout)
        self.assertEqual(run("git", "branch", "--show-current", cwd=worker).stdout.strip(), "pool/03")
        rows = json.loads(self.manager("status", "--json").stdout)["worktrees"]
        row = next(row for row in rows if row["path"] == str(worker))
        self.assertEqual(row["state"], "available")
        self.assertEqual(row["lifecycle"], "idle")

    def test_acquire_fills_lowest_missing_slot_when_registered_slots_are_occupied(self) -> None:
        for number in (1, 2, 4):
            worker = self.repo / ".worktrees" / f"{number:02d}"
            worker.parent.mkdir(exist_ok=True)
            run("git", "worktree", "add", "-b", f"feature/occupied-{number}", str(worker), "origin/main", cwd=self.repo)

        acquired = self.manager("acquire", "feature/fill-gap")

        self.assertIn(str(self.repo / ".worktrees" / "03"), acquired.stdout)
        self.assertFalse((self.repo / ".worktrees" / "05").exists())

    def test_acquire_refuses_broken_numbered_directory(self) -> None:
        broken = self.repo / ".worktrees" / "01"
        broken.mkdir(parents=True)

        rejected = self.manager("acquire", "feature/refuse-broken", check=False)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("repair broken pool slots", rejected.stderr)
        self.assertFalse((self.repo / ".worktrees" / "02").exists())

    def test_closeout_rejects_dirty_worktree_and_release_requires_closeout(self) -> None:
        self.manager("acquire", "feature/closeout-gate")
        worker = self.repo / ".worktrees" / "01"
        (worker / "worker.txt").write_text("worker\n", encoding="utf-8")

        dirty_closeout = self.manager("closeout", "--worktree", str(worker), check=False)
        self.assertNotEqual(dirty_closeout.returncode, 0)
        self.assertIn("clean worktree", dirty_closeout.stderr)

        run("git", "add", "worker.txt", cwd=worker)
        run("git", "commit", "-m", "worker change", cwd=worker)
        before_closeout = self.manager("release", "--worktree", str(worker), check=False)
        self.assertNotEqual(before_closeout.returncode, 0)
        self.assertIn("manager closeout", before_closeout.stderr)

        self.closeout(worker)
        rows = json.loads(self.manager("status", "--json").stdout)["worktrees"]
        self.assertEqual(next(row for row in rows if row["path"] == str(worker))["lifecycle"], "release-ready")

    def test_relocate_moves_clean_legacy_pool_and_rebuilds_shared_links(self) -> None:
        legacy = self.base / "workspace-wt-01"
        run("git", "-C", str(self.repo), "worktree", "add", "--detach", str(legacy), "origin/main", cwd=self.repo)
        (self.repo / ".git" / "info" / "exclude").write_text(".env\n", encoding="utf-8")
        (self.repo / ".env").write_text("shared\n", encoding="utf-8")
        (self.repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )
        (legacy / ".env").symlink_to("missing-source")

        relocated = self.manager("relocate", "--confirm")
        worker = self.repo / ".worktrees" / "01"

        self.assertIn("Relocated 1 worktree", relocated.stdout)
        self.assertFalse(legacy.exists())
        self.assertEqual((worker / ".env").resolve(), (self.repo / ".env").resolve())
        rows = json.loads(self.manager("status", "--json").stdout)["worktrees"]
        self.assertEqual(next(row for row in rows if row["path"] == str(worker))["state"], "available")

    def test_relocate_rolls_back_move_and_restores_old_links_when_rebuild_fails(self) -> None:
        legacy = self.base / "workspace-wt-01"
        run("git", "-C", str(self.repo), "worktree", "add", "--detach", str(legacy), "origin/main", cwd=self.repo)
        (self.repo / ".git" / "info" / "exclude").write_text(".env\n", encoding="utf-8")
        (self.repo / ".env").write_text("old\n", encoding="utf-8")
        (self.repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )
        (legacy / ".env").symlink_to("../workspace/.env")

        original_symlink_to = Path.symlink_to
        calls = 0

        def fail_once(path: Path, target: str | Path, *args: object, **kwargs: object) -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise OSError("disk full")
            original_symlink_to(path, target, *args, **kwargs)

        with mock.patch.object(Path, "symlink_to", new=fail_once):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "relocation"):
                worktree_manager.relocate(self.repo, True)

        self.assertTrue(legacy.exists())
        self.assertEqual((legacy / ".env").readlink(), Path("../workspace/.env"))

    def test_relocate_refuses_dirty_legacy_pool_without_moving_it(self) -> None:
        legacy = self.base / "workspace-wt-01"
        run("git", "-C", str(self.repo), "worktree", "add", "--detach", str(legacy), "origin/main", cwd=self.repo)
        (legacy / "scratch").write_text("dirty\n", encoding="utf-8")

        rejected = self.manager("relocate", "--confirm", check=False)

        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("legacy pool worktree must be clean", rejected.stderr)
        self.assertTrue(legacy.exists())
        self.assertFalse((self.repo / ".worktrees" / "01").exists())

    def test_relocate_ignores_primary_checkout_changes(self) -> None:
        legacy = self.base / "workspace-wt-01"
        run("git", "-C", str(self.repo), "worktree", "add", "--detach", str(legacy), "origin/main", cwd=self.repo)
        (self.repo / "integration-scratch").write_text("local work\n", encoding="utf-8")

        relocated = self.manager("relocate", "--confirm")

        self.assertIn("Relocated 1 worktree", relocated.stdout)
        self.assertTrue((self.repo / ".worktrees" / "01").is_dir())


class WorktreeManagerUnitTests(unittest.TestCase):
    def make_root(self) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def test_runtime_cleanup_rejects_foreign_identity_before_destroy(self):
        env = {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps({"status": ["status"], "destroy": ["destroy"]})}
        output = subprocess.CompletedProcess([], 0, json.dumps({"checkout": "/foreign", "task": "lease"}), "")
        with mock.patch.dict(os.environ, env), mock.patch.object(worktree_manager.subprocess, "run", return_value=output) as invoke:
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "identity"):
                worktree_manager.runtime_cleanup(Path("/owned"), {"lease_id": "lease"})
        self.assertEqual(invoke.call_count, 1)

    def test_runtime_cleanup_can_resume_failed_owned_instance(self):
        env = {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps({"status": ["status"], "destroy": ["destroy"]})}
        identity = {"schema": 1, "checkout": "/owned", "task": "lease", "instance": "instance"}
        outputs = [subprocess.CompletedProcess([], code, json.dumps({**identity, "status": state}), "")
                   for code, state in [(1, "cleanup_failed"), (0, "planned"), (0, "destroyed"), (0, "destroyed")]]
        with mock.patch.dict(os.environ, env), mock.patch.object(worktree_manager.subprocess, "run", side_effect=outputs) as invoke:
            worktree_manager.runtime_cleanup(Path("/owned"), {"lease_id": "lease"})
        self.assertEqual(invoke.call_count, 4)

    def test_runtime_cleanup_surfaces_stderr_on_invalid_json_report(self):
        env = {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps({"status": ["status"], "destroy": ["destroy"]})}
        failed = subprocess.CompletedProcess([], 1, "", "ERROR: Runtime belongs to another task ('standalone')\n")
        with mock.patch.dict(os.environ, env), mock.patch.object(worktree_manager.subprocess, "run", return_value=failed):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "standalone"):
                worktree_manager.runtime_cleanup(Path("/owned"), {"lease_id": "lease"})

    def test_acquire_bind_lifecycle_reuses_slot_without_process_launch(self):
        repo = self.make_root()
        remote = repo / "remote.git"
        seed = repo / "seed"
        worker_repo = repo / "work"
        run("git", "init", "--bare", "-b", "main", str(remote), cwd=repo)
        run("git", "clone", str(remote), str(seed), cwd=repo)
        run("git", "config", "user.name", "Test", cwd=seed)
        run("git", "config", "user.email", "test@example.com", cwd=seed)
        (seed / "README.md").write_text("seed\n", encoding="utf-8")
        run("git", "add", "README.md", cwd=seed)
        run("git", "commit", "-m", "seed", cwd=seed)
        run("git", "push", "-u", "origin", "main", cwd=seed)
        run("git", "clone", str(remote), str(worker_repo), cwd=repo)
        run("git", "config", "user.name", "Test", cwd=worker_repo)
        run("git", "config", "user.email", "test@example.com", cwd=worker_repo)
        with (worker_repo / ".git/info/exclude").open("a", encoding="utf-8") as stream:
            stream.write("\n.local/\n")

        fixture = repo / "bind_fixture.py"
        fixture.write_text(
            "import json, os, sys, uuid\n"
            "from pathlib import Path\n"
            "action = sys.argv[1]\n"
            "task = os.environ.get('PREVIEW_TASK_ID')\n"
            "if not task:\n"
            "    print('ERROR: missing PREVIEW_TASK_ID', file=sys.stderr); sys.exit(1)\n"
            "receipt = Path('.local/runtime.json')\n"
            "data = json.loads(receipt.read_text()) if receipt.exists() else None\n"
            "if data and data['task'] != task and not (data['status'] == 'destroyed' and data['resources_created'] is False):\n"
            "    print(f\"ERROR: owned by {data['task']!r}, got {task!r}\", file=sys.stderr); sys.exit(1)\n"
            "if action == 'bind':\n"
            "    if data and data['status'] != 'destroyed':\n"
            "        print(json.dumps(data)); sys.exit(0)\n"
            "    data = {'schema': 1, 'checkout': str(Path.cwd().resolve()), 'task': task, 'instance': uuid.uuid4().hex, 'status': 'bound', 'resources_created': False}\n"
            "    receipt.parent.mkdir(parents=True, exist_ok=True); receipt.write_text(json.dumps(data))\n"
            "elif action == 'status':\n"
            "    data = data or {'schema': 1, 'checkout': str(Path.cwd().resolve()), 'task': task, 'instance': 'none', 'status': 'stopped', 'resources_created': False}\n"
            "elif action == 'destroy':\n"
            "    if '--dry-run' in sys.argv:\n"
            "        data = {**data, 'status': 'planned'}\n"
            "    else:\n"
            "        assert sys.argv[-2:] == ['--confirm-instance', data['instance']]\n"
            "        data = {**data, 'status': 'destroyed', 'resources_created': False}\n"
            "        receipt.write_text(json.dumps(data))\n"
            "print(json.dumps(data))\n",
            encoding="utf-8",
        )
        capabilities = {name: [sys.executable, str(fixture), name] for name in ("status", "destroy", "bind")}
        env = {
            "GEWUYOU_MARKER_PREFIX": "workspace",
            "GEWUYOU_POOL_BASE_REF": "origin/main",
            "GEWUYOU_DEFAULT_BASE_BRANCH": "main",
            "GEWUYOU_RUNTIME_CAPABILITIES": json.dumps(capabilities),
        }
        with mock.patch.dict(os.environ, env):
            with contextlib.redirect_stdout(io.StringIO()):
                worktree_manager.acquire(worker_repo, "feat/bind-one", None)
            worker = worker_repo / ".worktrees/01"
            first_lease = worktree_manager.load_leases(worker_repo)["1"]["lease_id"]
            saved = json.loads((worker / ".local/runtime.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "bound")
            self.assertEqual(saved["task"], first_lease)
            with contextlib.redirect_stdout(io.StringIO()):
                worktree_manager.closeout(worker_repo, worker)
                worktree_manager.release(worker_repo, worker, "origin/main")
            destroyed = json.loads((worker / ".local/runtime.json").read_text(encoding="utf-8"))
            self.assertEqual(destroyed["status"], "destroyed")
            self.assertFalse(destroyed["resources_created"])
            with contextlib.redirect_stdout(io.StringIO()):
                worktree_manager.acquire(worker_repo, "feat/bind-two", None)
            second_lease = worktree_manager.load_leases(worker_repo)["1"]["lease_id"]
            rebound = json.loads((worker / ".local/runtime.json").read_text(encoding="utf-8"))
            self.assertEqual(rebound["status"], "bound")
            self.assertEqual(rebound["task"], second_lease)
            self.assertNotEqual(first_lease, second_lease)

            # Bind failure rolls back branch and lease while surfacing product stderr.
            bad_fixture = repo / "bad_bind.py"
            bad_fixture.write_text("import sys; print('ERROR: foreign receipt owns slot', file=sys.stderr); sys.exit(1)\n", encoding="utf-8")
            bad_caps = {**capabilities, "bind": [sys.executable, str(bad_fixture)]}
            with mock.patch.dict(os.environ, {"GEWUYOU_RUNTIME_CAPABILITIES": json.dumps(bad_caps)}):
                with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "foreign receipt owns slot"):
                    with contextlib.redirect_stdout(io.StringIO()):
                        worktree_manager.acquire(worker_repo, "feat/bind-fail", None)
            slot2 = worker_repo / ".worktrees/02"
            self.assertEqual(run("git", "branch", "--show-current", cwd=slot2).stdout.strip(), "pool/02")
            self.assertNotIn("2", worktree_manager.load_leases(worker_repo))
            self.assertNotIn("feat/bind-fail", run("git", "branch", "--list", "feat/bind-fail", cwd=worker_repo).stdout)

    def test_relocation_baseline_requires_detached_head_at_pool_base(self) -> None:
        repo = Path("/fixture/workspace")
        origin = worktree_manager.Worktree(repo, "main", "different-head")
        detached = worktree_manager.Worktree(repo / ".worktrees" / "01", None, "a" * 40)

        with mock.patch.object(worktree_manager, "pool_base_sha", return_value="origin-head"):
            self.assertFalse(worktree_manager.at_pool_baseline(detached, repo))
        with mock.patch.object(worktree_manager, "pool_base_sha", return_value=detached.head):
            self.assertFalse(worktree_manager.at_pool_baseline(origin, repo))
            self.assertTrue(worktree_manager.at_pool_baseline(detached, repo))

    def test_shared_link_manifest_rejects_required_or_unapproved_entries(self) -> None:
        repo = self.make_root()
        manifest = repo / ".worktree-shared.json"
        with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": json.dumps([[".env", ".env"]]), "GEWUYOU_MARKER_PREFIX": "workspace"}):
            manifest.write_text(
                json.dumps({"links": [{"source": ".env", "target": ".env", "required": True}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "remain optional"):
                worktree_manager.load_links(repo)

            manifest.write_text(
                json.dumps({"links": [{"source": "secrets.env", "target": ".env", "required": False}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "not allowed"):
                worktree_manager.load_links(repo)

    def test_pool_slots_require_two_digits_and_reject_out_of_range_repairs(self) -> None:
        repo = Path("/fixture/workspace")
        self.assertIsNone(worktree_manager.pool_slot(repo, repo / ".worktrees" / "003"))
        self.assertEqual(worktree_manager.pool_path(repo, 3), repo / ".worktrees" / "03")

        with mock.patch.object(worktree_manager, "fetch") as fetch_mock:
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "between 01 and 99"):
                worktree_manager.repair(repo, 100, True)

        fetch_mock.assert_not_called()

    def test_rebuild_links_reports_rollback_os_errors(self) -> None:
        repo = self.make_root()
        target = repo / ".worktrees" / "01"
        target.mkdir(parents=True)
        (repo / ".env").write_text("shared\n", encoding="utf-8")
        (repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )
        (target / ".env").symlink_to("old.env")

        with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": json.dumps([[".env", ".env"]]), "GEWUYOU_MARKER_PREFIX": "workspace"}), \
                mock.patch.object(Path, "symlink_to", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "rollback failed"):
                worktree_manager.rebuild_links(repo, target)

    def test_rebuild_links_wraps_initial_snapshot_read_errors(self) -> None:
        repo = self.make_root()
        target = repo / ".worktrees" / "01"
        target.mkdir(parents=True)
        (repo / ".worktree-shared.json").write_text(
            json.dumps({"links": [{"source": ".env", "target": ".env", "required": False}]}),
            encoding="utf-8",
        )
        (target / ".env").symlink_to("old.env")

        with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": json.dumps([[".env", ".env"]]), "GEWUYOU_MARKER_PREFIX": "workspace"}), \
                mock.patch.object(worktree_manager.os, "readlink", side_effect=OSError("read failed")):
            with self.assertRaisesRegex(worktree_manager.WorktreeManagerError, "read failed"):
                worktree_manager.rebuild_links(repo, target)


class InstalledProfileTests(unittest.TestCase):
    def test_no_implicit_links_and_explicit_adapter_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": "[]"}):
                self.assertEqual(worktree_manager.load_links(root), [])
            with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": '[[".env", ".env"]]'}):
                self.assertEqual(worktree_manager.load_links(root),
                                 [{"source": ".env", "target": ".env", "required": False}])
                (root / ".worktree-shared.json").write_text('{"links": []}')
                self.assertEqual(worktree_manager.load_links(root), [])

    def test_links_cannot_escape(self):
        with mock.patch.dict(os.environ, {"GEWUYOU_SHARED_LINKS": '[["../secret", ".env"]]'}):
            with self.assertRaises(worktree_manager.WorktreeManagerError):
                worktree_manager.allowed_shared_links()


if __name__ == "__main__":
    unittest.main()
