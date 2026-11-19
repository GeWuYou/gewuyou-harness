"""Regression tests for the workspace-pr-create helper."""

from __future__ import annotations

from contextlib import redirect_stderr
import importlib.util
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
import unittest
from unittest.mock import patch


MODULE_PATH = Path(__file__).with_name("ensure_pr.py")
SPEC = importlib.util.spec_from_file_location("ensure_pr", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
ensure_pr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ensure_pr)
from hosting import GitHub


class MergeBodyTests(unittest.TestCase):
    def test_explicit_harness_namespace_updates_all_owned_regions(self):
        previous = ensure_pr.MARKER_PREFIX
        try:
            ensure_pr.set_marker_prefix("harness")
            self.assertIn("harness-pr-create:", ensure_pr.DESCRIPTION_BLOCK_START)
            self.assertIn("harness-pr-create:", ensure_pr.METADATA_BLOCK_END)
        finally:
            ensure_pr.set_marker_prefix(previous)

    def test_merge_body_appends_description_and_metadata_to_existing_user_content(self) -> None:
        merged = ensure_pr.merge_body("User content", "description block", "metadata block")
        self.assertEqual(merged, "User content\n\ndescription block\n\nmetadata block")

    def test_merge_body_replaces_owned_regions_only(self) -> None:
        original = (
            "User intro\n\n"
            f"{ensure_pr.DESCRIPTION_BLOCK_START}\nold description\n{ensure_pr.DESCRIPTION_BLOCK_END}\n\n"
            "Reviewer content\n\n"
            f"{ensure_pr.METADATA_BLOCK_START}\nold metadata\n{ensure_pr.METADATA_BLOCK_END}\n\n"
            "User footer"
        )
        description = f"{ensure_pr.DESCRIPTION_BLOCK_START}\nnew description\n{ensure_pr.DESCRIPTION_BLOCK_END}"
        metadata = f"{ensure_pr.METADATA_BLOCK_START}\nnew metadata\n{ensure_pr.METADATA_BLOCK_END}"
        merged = ensure_pr.merge_body(original, description, metadata)
        self.assertEqual(
            merged,
            "User intro\n\n"
            f"{ensure_pr.DESCRIPTION_BLOCK_START}\nnew description\n{ensure_pr.DESCRIPTION_BLOCK_END}\n\n"
            "Reviewer content\n\n"
            f"{ensure_pr.METADATA_BLOCK_START}\nnew metadata\n{ensure_pr.METADATA_BLOCK_END}\n\n"
            "User footer",
        )

    def test_merge_managed_block_rejects_incomplete_markers(self) -> None:
        with self.assertRaisesRegex(ensure_pr.PrCreateError, "incomplete"):
            ensure_pr.merge_managed_block(
                ensure_pr.DESCRIPTION_BLOCK_START,
                start_marker=ensure_pr.DESCRIPTION_BLOCK_START,
                end_marker=ensure_pr.DESCRIPTION_BLOCK_END,
                managed_block="replacement",
            )


class DescriptionInputTests(unittest.TestCase):
    def test_load_description_file_rejects_empty_content(self) -> None:
        # Close before reading: Windows cannot reopen a file that is still open.
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete_on_close=False) as handle:
            handle.write(" \n")
            handle.close()
            with self.assertRaisesRegex(ensure_pr.PrCreateError, "empty"):
                ensure_pr.load_description_file(handle.name)

    def test_load_description_file_rejects_managed_markers(self) -> None:
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete_on_close=False) as handle:
            handle.write(ensure_pr.DESCRIPTION_BLOCK_START)
            handle.close()
            with self.assertRaisesRegex(ensure_pr.PrCreateError, "managed markers"):
                ensure_pr.load_description_file(handle.name)

    def test_parse_args_requires_description_file(self) -> None:
        with patch("sys.argv", ["ensure_pr.py"]), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as error:
                ensure_pr.parse_args()
        self.assertEqual(error.exception.code, 2)


class UpstreamTests(unittest.TestCase):
    @patch.object(ensure_pr, "run_optional_command", return_value="")
    def test_missing_upstream_reports_push_route(self, _run_optional_command) -> None:
        with self.assertRaisesRegex(ensure_pr.PrCreateError, "no configured upstream") as error:
            ensure_pr.get_upstream_branch("feature/pr-helper")

        self.assertIn("$gewuyou-push", error.exception.diagnostics[0])


class BranchProtectionTests(unittest.TestCase):
    def test_branch_has_protection_requires_matching_rule(self) -> None:
        repo_info = {
            "branch_protection_rules": [
                {
                    "pattern": "main",
                    "requiresStatusChecks": True,
                    "requiresStrictStatusChecks": False,
                    "requiresApprovingReviews": False,
                }
            ]
        }
        self.assertTrue(ensure_pr.branch_has_protection(repo_info, "main"))
        self.assertFalse(ensure_pr.branch_has_protection(repo_info, "develop"))

    def test_branch_has_protection_rejects_non_enforcing_rule(self) -> None:
        repo_info = {
            "branch_protection_rules": [
                {
                    "pattern": "main",
                    "requiresStatusChecks": False,
                    "requiresStrictStatusChecks": False,
                    "requiresApprovingReviews": False,
                }
            ]
        }
        self.assertFalse(ensure_pr.branch_has_protection(repo_info, "main"))


class BaseBranchTests(unittest.TestCase):
    def test_choose_base_branch_defaults_to_repository_default(self) -> None:
        with patch.object(ensure_pr, "get_repo_info", return_value={"default_branch": "main"}):
            self.assertEqual(ensure_pr.choose_base_branch(None), "main")

    def test_choose_base_branch_honors_explicit_main_override(self) -> None:
        self.assertEqual(ensure_pr.choose_base_branch("main"), "main")

    def test_existing_pr_base_is_preserved_without_explicit_override(self):
        self.assertEqual(ensure_pr.choose_base_branch(None, 'existing-integration'), 'existing-integration')
        self.assertEqual(ensure_pr.choose_base_branch('requested', 'existing-integration'), 'requested')


class RepositoryDiscoveryTests(unittest.TestCase):
    def test_github_native_repository_permissions_reach_pr_merge_selection(self):
        api = GitHub(Path('/fixture'), {'provider':'github','repository':'team/app','merge_method':'merge'})
        native = {'full_name':'team/app','default_branch':'main','allow_merge_commit':True,
                  'allow_squash_merge':True,'allow_rebase_merge':True,'allow_auto_merge':True}
        with patch.object(ensure_pr,'hosting',return_value=api), patch.object(api,'request',return_value=native):
            info = ensure_pr.get_repo_info()
            self.assertIs(info['merge_commit_allowed'],True)
            self.assertIs(info['rebase_merge_allowed'],True)
            self.assertEqual(ensure_pr.choose_merge_method(info),'MERGE')
            self.assertEqual(api.merge_method(api.repository_info()),'merge')

    @patch.object(ensure_pr, 'hosting')
    def test_get_repo_info_uses_selected_provider(self, hosting):
        api = hosting.return_value
        api.repository = 'example/fork'
        api.repository_info.return_value = {
            'default_branch':'trunk', 'allow_merge_commits':True, 'allow_rebase':False,
            'allow_squash_merge':True, 'html_url':'https://example.invalid/example/fork'}
        api.merge_method.return_value = 'merge'
        info = ensure_pr.get_repo_info()
        self.assertEqual(info['name_with_owner'], 'example/fork')
        self.assertEqual(info['default_branch'], 'trunk')
        api.repository_info.assert_called_once_with()

    def test_branch_syntax_without_product_naming_policy(self):
        for branch in ("feature/pr-helper", "feat/pr-helper", "team/PR-helper"):
            self.assertTrue(ensure_pr.valid_task_branch(branch))
        for branch in ("", "-danger", "bad..name", "two words", "main-01", "pool/01"):
            self.assertFalse(ensure_pr.valid_task_branch(branch))


class MergeMethodTests(unittest.TestCase):
    def test_choose_merge_method_prefers_viewer_default_when_allowed(self) -> None:
        repo_info = {
            "viewer_default_merge_method": "MERGE",
            "merge_commit_allowed": True,
            "squash_merge_allowed": True,
            "rebase_merge_allowed": True,
        }
        self.assertEqual(ensure_pr.choose_merge_method(repo_info), "MERGE")

    def test_choose_merge_method_falls_back_when_default_not_allowed(self) -> None:
        repo_info = {
            "viewer_default_merge_method": "MERGE",
            "merge_commit_allowed": False,
            "squash_merge_allowed": True,
            "rebase_merge_allowed": False,
        }
        self.assertEqual(ensure_pr.choose_merge_method(repo_info), "SQUASH")


class ResultRenderingTests(unittest.TestCase):
    def test_stable_managed_diagnostics_drops_ephemeral_creation_message(self) -> None:
        diagnostics = [
            "no open PR matched branch 'feat/test'",
            "base branch 'main' has no detected protection or required checks; auto-merge was not enabled",
        ]
        self.assertEqual(
            ensure_pr.stable_managed_diagnostics(diagnostics),
            ["base branch 'main' has no detected protection or required checks; auto-merge was not enabled"],
        )

    def test_render_managed_block_includes_diagnostics_without_closeout(self) -> None:
        block = ensure_pr.render_managed_block(
            head_branch="feat/test",
            base_branch="main",
            repo_info={"name_with_owner": "example/selected workspace"},
            diagnostics=["needs checks"],
        )
        self.assertIn("repository: example/selected workspace", block)
        self.assertIn("- diagnostics:", block)
        self.assertIn("  - needs checks", block)
        self.assertNotIn("- closeout:", block)

    def test_build_result_preserves_dirty_tree_status(self) -> None:
        result = ensure_pr.build_result(
            action="dry_run",
            pr=None,
            head_branch="feat/test",
            base_branch="main",
            auto_merge="would_enable",
            diagnostics=[],
            status_lines=[" M AGENTS.md"],
        )
        self.assertTrue(result["working_tree_dirty"])
        self.assertEqual(result["working_tree_status"], [" M AGENTS.md"])


class HeadSubjectTests(unittest.TestCase):
    def test_base_update_merge_does_not_become_the_title(self) -> None:
        import os
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            def git(*args: str, at: int = 0) -> None:
                stamp = f"{1_700_000_000 + at} +0000"
                subprocess.run(["git", "-C", temp, "-c", "user.name=F", "-c", "user.email=f@example.invalid",
                                "-c", "core.autocrlf=false", *args], check=True, capture_output=True,
                               env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "base", at=0)
            git("checkout", "-q", "-b", "task")
            git("commit", "-q", "--allow-empty", "-m", "feat: task change", at=10)
            git("checkout", "-q", "main")
            # The base gains a newer commit than the task's own before it is merged back in.
            git("commit", "-q", "--allow-empty", "-m", "other work", at=20)
            git("checkout", "-q", "task")
            git("merge", "-q", "--no-edit", "main", at=30)
            previous = os.getcwd()
            os.chdir(temp)
            try:
                self.assertEqual(ensure_pr.get_head_subject(), "feat: task change")
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
