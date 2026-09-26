#!/usr/bin/env python3
"""Regression tests for the Aruhaia environment inventory."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT_PATH = Path(__file__).with_name("collect-dev-environment.sh")
GENERATOR_PATH = Path(__file__).with_name("generate-ai-environment.py")


def call_function(function_name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-c", 'source "$1"; shift; "$@"', "bash", str(SCRIPT_PATH), function_name, *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def load_generator():
    spec = importlib.util.spec_from_file_location("generate_ai_environment", GENERATOR_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EnvironmentCollectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.raw_path = Path(cls.temp.name) / "tools.raw.yaml"
        result = subprocess.run(["bash", str(SCRIPT_PATH), "--check"], check=True, capture_output=True, text=True)
        cls.raw_path.write_text(result.stdout)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_missing_os_release_returns_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            missing = Path(temporary_dir) / "missing"
            result = call_function("read_os_release", "PRETTY_NAME", str(missing))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "unknown\n")

    def test_failed_command_probe_is_not_installed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            fake_rg = Path(temporary_dir) / "rg"
            fake_rg.write_text("#!/usr/bin/env bash\nexit 126\n", encoding="utf-8")
            fake_rg.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", 'source "$1"; PATH="$2:/usr/bin:/bin"; command_installed rg', "bash", str(SCRIPT_PATH), temporary_dir],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "false")

    def test_just_probe_records_installation_and_version(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            fake_just = Path(temporary_dir) / "just"
            fake_just.write_text("#!/usr/bin/env bash\nprintf 'just 1.40.0\\n'\n", encoding="utf-8")
            fake_just.chmod(0o755)
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    'source "$1"; PATH="$2:/usr/bin:/bin"; command_installed just; printf "\\n"; command_version just',
                    "bash",
                    str(SCRIPT_PATH),
                    temporary_dir,
                ],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "true\njust 1.40.0\n")

    def test_tea_probe_rejects_same_named_editor(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_dir:
            fake_tea = Path(temporary_dir) / "tea"
            fake_tea.write_text("#!/usr/bin/env bash\nprintf 'editor\\n'\n", encoding="utf-8")
            fake_tea.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", 'source "$1"; PATH="$2:/usr/bin:/bin"; tea_cli_installed', "bash", str(SCRIPT_PATH), temporary_dir],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_check_output_has_required_tools_and_no_private_sources(self) -> None:
        result = subprocess.run(["bash", str(SCRIPT_PATH), "--check"], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for key in ("go:", "bun:", "node:", "python3:", "git:", "gh:", "just:", "atlas:", "tea:", "compose:", "code:", "dlv:", "codex:", "pwsh:", "pyyaml:"):
            self.assertIn(key, result.stdout)
        self.assertIn('  root_justfile:\n    present: true\n    path: "Justfile"', result.stdout)
        self.assertIn('  ai_tools_requirements:\n    present: true\n    path: ".ai/requirements.txt"', result.stdout)
        self.assertIn('    interpreter: ".ai/venv/bin/python"', result.stdout)
        lowered = result.stdout.lower()
        for forbidden in ("token", "password", "private_url", "/home/", "\\\\users\\"):
            self.assertNotIn(forbidden, lowered)

        if "  dlv:\n    installed: true" in result.stdout:
            dlv_section = result.stdout.split("  dlv:\n", 1)[1].split("  codex:\n", 1)[0]
            self.assertNotIn('version: ""', dlv_section)

    def test_generator_requires_bun_without_package_manager_fallback(self) -> None:
        module = load_generator()
        raw = module.parse_simple_yaml(self.raw_path)
        inventory = module.build_inventory(raw)
        selection = inventory["tool_selection"]["frontend_package_manager"]
        self.assertEqual(selection["fallback"], "unavailable")
        self.assertEqual(inventory["repository"]["frontend"]["package_manager"], "bun")
        self.assertTrue(inventory["repository"]["frontend"]["bun_lock"])

    def test_generator_detects_justfile_and_unavailable_task_runner(self) -> None:
        module = load_generator()
        raw = module.parse_simple_yaml(self.raw_path)
        raw.setdefault("repository", {}).setdefault("root_justfile", {})["present"] = True
        raw.setdefault("tools", {}).setdefault("just", {})["installed"] = False
        inventory = module.build_inventory(raw)
        self.assertEqual(inventory["repository"]["task_runner"], {"manifest": "Justfile", "present": True})
        self.assertFalse(inventory["capabilities"]["just"])
        self.assertEqual(
            inventory["tool_selection"]["task_runner"],
            {
                "preferred": "unavailable",
                "fallback": "unavailable",
                "use_for": "Repository setup, development, generation, Compose, and validation shortcuts.",
            },
        )

        raw["tools"]["just"]["installed"] = True
        available_inventory = module.build_inventory(raw)
        self.assertTrue(available_inventory["capabilities"]["just"])
        self.assertEqual(available_inventory["tool_selection"]["task_runner"]["preferred"], "just")
        self.assertEqual(available_inventory["tool_selection"]["task_runner"]["fallback"], "unavailable")

    def test_generator_records_project_local_ai_tools_without_absolute_paths(self) -> None:
        module = load_generator()
        raw = module.parse_simple_yaml(self.raw_path)
        raw.setdefault("repository", {}).setdefault("project_ai_venv", {})["present"] = True
        raw["repository"].setdefault("ai_tools_requirements", {})["present"] = True
        raw.setdefault("python_packages", {})["pyyaml"] = {
            "configured": True,
            "required_version": "6.0.3",
            "installed": True,
            "installed_version": "6.0.3",
        }
        inventory = module.build_inventory(raw)

        self.assertTrue(inventory["capabilities"]["ai_python_tools"])
        self.assertEqual(inventory["repository"]["ai_tools"]["venv"]["path"], ".ai/venv")
        self.assertEqual(inventory["repository"]["ai_tools"]["pyyaml"]["required_version"], "6.0.3")
        self.assertEqual(inventory["tool_selection"]["ai_governance"]["preferred"], ".ai/venv/bin/python")
        self.assertNotIn(str(module.ROOT_DIR), str(inventory))

    def test_generator_records_powershell_capability(self) -> None:
        module = load_generator()
        raw = module.parse_simple_yaml(self.raw_path)
        raw.setdefault("tools", {}).setdefault("pwsh", {})["installed"] = True
        inventory = module.build_inventory(raw)

        self.assertTrue(inventory["capabilities"]["powershell"])
        self.assertEqual(inventory["tool_selection"]["powershell"]["preferred"], "pwsh")

    def test_optional_github_cli_does_not_select_project_operations(self) -> None:
        module = load_generator()
        for installed in (True, False):
            with self.subTest(installed=installed):
                raw = module.parse_simple_yaml(self.raw_path)
                raw.setdefault("tools", {})["gh"] = {"installed": installed, "authenticated": installed}
                inventory = module.build_inventory(raw)
                self.assertEqual(inventory["capabilities"]["gh"], installed)
                self.assertNotIn("github_cli", inventory["tool_selection"])
                self.assertNotIn("GitHub PR operations", str(inventory))

    def test_generator_records_gitea_cli_capability(self) -> None:
        module = load_generator()
        raw = module.parse_simple_yaml(self.raw_path)
        raw.setdefault("tools", {}).setdefault("tea", {})["installed"] = True
        inventory = module.build_inventory(raw)

        self.assertTrue(inventory["capabilities"]["gitea_cli"])
        self.assertEqual(inventory["tool_selection"]["gitea_cli"]["preferred"], "tea")


if __name__ == "__main__":
    unittest.main()
