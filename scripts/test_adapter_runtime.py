"""Behavior tests use independent disposable repositories, no network or product checkout."""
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
from unittest.mock import patch

import harness
import workspace

CLI = workspace.ROOT / "scripts/harness.py"


class AdapterFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._template = tempfile.TemporaryDirectory()
        root = Path(cls._template.name)
        for name in ("alpha", "beta"):
            path = root / name
            path.mkdir()
            subprocess.run(["git", "init", "-q", str(path)], check=True)
            (path / "AGENTS.md").write_text("Repository-owned instructions.", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._template.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.adapter = self.root / "adapter"
        self.adapter.mkdir()
        self.repos = {}
        for name in ("alpha", "beta"):
            path = self.root / name
            shutil.copytree(Path(self._template.name) / name, path, symlinks=True)
            self.repos[name] = path
        self.manifest = """[workspace]
id = "fixture"
schema = 1
default_member = "alpha"
marker_prefix = "legacy"
[members.alpha]
role = "service"
required_files = ["AGENTS.md"]
[members.beta]
role = "client"
required_files = ["AGENTS.md"]
[[relations]]
from = "beta"
to = "alpha"
kind = "API consumer"
[capabilities.first]
member = "alpha"
argv = ["python3", "-c", "import pathlib; pathlib.Path('ran').touch()"]
effect = "check"
[capabilities.fail]
member = "alpha"
argv = ["python3", "-c", "raise SystemExit(7)"]
effect = "check"
[capabilities.last]
member = "beta"
argv = ["python3", "-c", "import pathlib; pathlib.Path('ran').touch()"]
effect = "check"
[workflows.success]
steps = ["first", "last"]
[workflows.failure]
steps = ["fail", "last"]
"""
        # Use this interpreter: `python3` is not portable to Windows (Store stub).
        self.manifest = self.manifest.replace('"python3"', json.dumps(sys.executable))
        (self.adapter / "workspace.toml").write_text(self.manifest, encoding="utf-8")
        self.config = self.root / "targets.toml"
        self.config.write_text(f"""default_workspace = "fixture"
[workspaces.fixture]
adapter = "{self.adapter.as_posix()}"
[workspaces.fixture.members.alpha]
path = "{self.repos['alpha'].as_posix()}"
[workspaces.fixture.members.beta]
path = "{self.repos['beta'].as_posix()}"
""", encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {
            key: value for key, value in os.environ.items()
            if not key.startswith("GEWUYOU_")
        }, clear=True))

    def cli(self, *args, extra_env=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            text=True, capture_output=True,
            env={**os.environ, "GEWUYOU_TARGETS_FILE": str(self.config), **(extra_env or {})},
        )

    def run_main(self, *args, extra_env=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        env = {"GEWUYOU_TARGETS_FILE": str(self.config), **(extra_env or {})}
        with patch.dict(os.environ, env), patch.object(sys, "argv", ["harness.py", *args]), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = harness.main()
        return subprocess.CompletedProcess([str(CLI), *args], code, stdout.getvalue(), stderr.getvalue())


class AdapterRuntimeTests(AdapterFixture):
    def test_default_context_contains_topology_without_copied_instructions(self):
        result = self.run_main("workspace", "context")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(len(data["members"]), 2)
        self.assertEqual(data["relations"][0]["from"], "beta")
        self.assertNotIn("Repository-owned instructions.", result.stdout)
        self.assertEqual(data["members"][0]["head"], "(unborn)")

    def test_run_cwd_environment_and_namespace(self):
        code = "import os,json; print(json.dumps([os.getcwd(),os.environ['GEWUYOU_MEMBER'],os.environ['GEWUYOU_MARKER_PREFIX']]))"
        result = self.cli("run", "--member", "beta", "--", sys.executable, "-c", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [str(self.repos["beta"]), "beta", "legacy"])

    def test_recycled_marker_can_resume_only_matching_cleanup_phase(self):
        repo = self.repos["alpha"]
        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE).strip()
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "add", "AGENTS.md")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "initial")
        worker = repo / ".worktrees/01"
        git("worktree", "add", "-b", "main-01", str(worker))
        lease = {"branch": "feature/finished", "checkout": str(worker), "lease_id": "a" * 32,
                 "recycle_base": git("rev-parse", "HEAD"), "release_phase": "marker-restored"}
        path = repo / ".git/legacy-worktree-manager-leases.json"
        path.write_text(json.dumps({"version": 2, "leases": {"1": lease}}))
        args = ("run", "--checkout", str(worker), "--", sys.executable, "-c", "pass")
        self.assertEqual(self.run_main(*args).returncode, 0)

        git("branch", "-m", "main-01", "pool/01")
        self.assertNotEqual(self.run_main(*args).returncode, 0)
        lease["recycle_marker"] = "pool/01"
        path.write_text(json.dumps({"version": 2, "leases": {"1": lease}}))
        self.assertEqual(self.run_main(*args).returncode, 0)

        base = lease["recycle_base"]
        lease["recycle_base"] = "0" * 40
        path.write_text(json.dumps({"version": 2, "leases": {"1": lease}}))
        self.assertNotEqual(self.run_main(*args).returncode, 0)
        lease["recycle_base"] = base
        lease["release_phase"] = "resources-cleaning"
        path.write_text(json.dumps({"version": 2, "leases": {"1": lease}}))
        self.assertNotEqual(self.run_main(*args).returncode, 0)

    def test_local_capacity_policy_is_validated_and_exported(self):
        self.config.write_text(self.config.read_text() + "\n[workspaces.fixture.worktree]\nmax_slots = 8\n")
        result = self.cli("run", "--", sys.executable, "-c", 'import os; print(os.environ["GEWUYOU_MAX_WORKTREE_SLOTS"])')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "8")
        self.config.write_text(self.config.read_text().replace("max_slots = 8", "max_slots = 0"))
        self.assertNotEqual(self.run_main("workspace", "context").returncode, 0)

    def test_parameter_wins_over_session_member_and_workspace(self):
        result = self.cli("run", "--workspace", "fixture", "--member", "alpha", "--", sys.executable, "-c", "import os; print(os.getcwd())",
                          extra_env={"GEWUYOU_WORKSPACE": "wrong", "GEWUYOU_MEMBER": "beta"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(result.stdout.strip()).resolve(), self.repos["alpha"].resolve())

    def test_invalid_session_selection_does_not_fall_back(self):
        result = self.run_main("workspace", "context", extra_env={"GEWUYOU_WORKSPACE": "wrong"})
        self.assertNotEqual(result.returncode, 0)

    def test_real_capabilities_and_cross_repository_workflow(self):
        result = self.cli("workflow", "success")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in self.repos.values():
            self.assertTrue((path / "ran").exists())

    def test_failure_stops_later_workflow_steps(self):
        result = self.cli("workflow", "failure")
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertFalse((self.repos["beta"] / "ran").exists())

    def test_dry_run_does_not_execute_and_capability_rejects_override(self):
        result = self.run_main("workflow", "success", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in self.repos.values():
            self.assertFalse((path / "ran").exists())
        result = self.run_main("run", "--capability", "first", "--member", "beta")
        self.assertNotEqual(result.returncode, 0)

    def test_identity_mismatch(self):
        manifest = self.manifest.replace('role = "service"', 'role = "service"\nrepository = "https://example.invalid/owner/app.git"')
        (self.adapter / "workspace.toml").write_text(manifest)
        result = self.run_main("workspace", "context")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("identity mismatch", result.stderr)

    def test_mismatched_id_unknown_field_and_schema_fail(self):
        for change in (
            self.manifest.replace('id = "fixture"', 'id = "other"'),
            self.manifest.replace("schema = 1", "schema = 2"),
            self.manifest.replace('role = "service"', 'role = "service"\ncustom_business_rule = "bad"'),
            self.manifest.replace('from = "beta"', 'from = "unknown"'),
        ):
            with self.subTest(change=change[:60]), self.assertRaises(ValueError):
                (self.adapter / "workspace.toml").write_text(change)
                workspace.load_workspace(config_path=self.config)

    def test_missing_member_and_duplicate_checkout_fail(self):
        original = self.config.read_text()
        self.config.write_text(original.replace(self.repos["beta"].as_posix(), (self.root / "absent").as_posix()))
        with self.assertRaises(FileNotFoundError):
            workspace.load_workspace(config_path=self.config)
        self.config.write_text(original.replace(self.repos["beta"].as_posix(), self.repos["alpha"].as_posix()))
        with self.assertRaises(ValueError):
            workspace.load_workspace(config_path=self.config)

    def test_nested_skill_in_adapter_rejected(self):
        path = self.adapter / "notes/SKILL.md"
        path.parent.mkdir()
        path.write_text("Do not duplicate repository instructions.")
        self.assertNotEqual(self.run_main("validate", str(self.adapter)).returncode, 0)

    def test_cwd_escape_and_symlink_escape_fail_before_execution(self):
        path = self.adapter / "workspace.toml"
        path.write_text(self.manifest.replace('effect = "check"', 'effect = "check"\ncwd = "../outside"', 1))
        self.assertNotEqual(self.run_main("run", "--capability", "first").returncode, 0)
        (self.repos["alpha"] / "outside").symlink_to(self.root, target_is_directory=True)
        path.write_text(self.manifest.replace('effect = "check"', 'effect = "check"\ncwd = "outside"', 1))
        self.assertNotEqual(self.run_main("run", "--capability", "first").returncode, 0)

    def test_harness_and_adapter_cannot_be_members(self):
        original = self.config.read_text()
        for value in (workspace.ROOT, self.adapter):
            with self.subTest(value=str(value)), self.assertRaises(ValueError):
                self.config.write_text(original.replace(self.repos["alpha"].as_posix(), Path(value).as_posix()))
                workspace.load_workspace(config_path=self.config)

    def test_relative_bindings_are_relative_to_config_not_process_cwd(self):
        self.config.write_text(
            self.config.read_text()
            .replace(self.adapter.as_posix(), "adapter")
            .replace(self.repos["alpha"].as_posix(), "alpha")
            .replace(self.repos["beta"].as_posix(), "beta")
        )
        self.assertEqual(self.run_main("workspace", "context").returncode, 0)

    def test_required_files_and_workflow_capabilities_fail_closed(self):
        (self.repos["alpha"] / "AGENTS.md").unlink()
        with self.assertRaises(ValueError):
            workspace.load_workspace(config_path=self.config)
        (self.adapter / "workspace.toml").write_text(self.manifest.replace('["first", "last"]', '["unknown"]'))
        with self.assertRaises(ValueError):
            workspace.validate_manifest(self.adapter)
