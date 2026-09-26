#!/usr/bin/env python3
"""Generate the AI-facing Aruhaia tool inventory from raw local facts."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = Path(
    subprocess.run(
        ["git", "-C", os.environ.get("GEWUYOU_PROJECT_ROOT", os.getcwd()), "rev-parse", "--show-toplevel"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
)
RAW_PATH = SCRIPT_DIR.parent / ".local" / "environment" / "tools.raw.yaml"
AI_PATH = SCRIPT_DIR.parent / ".local" / "environment" / "tools.ai.yaml"


def parse_scalar(value: str) -> Any:
    if value == "true":
        return True
    if value == "false":
        return False
    if value.startswith('"') and value.endswith('"'):
        return json.loads(value)
    if value.isdigit():
        return int(value)
    return value


def parse_simple_yaml(path: Path) -> dict[str, Any]:
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        key, separator, tail = raw_line.strip().partition(":")
        if not separator:
            raise ValueError(f"invalid inventory line: {raw_line}")
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        current = stack[-1][1]
        if not tail.strip():
            child: dict[str, Any] = {}
            current[key] = child
            stack.append((indent, child))
        else:
            current[key] = parse_scalar(tail.strip())
    return root


def nested(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def installed(raw: dict[str, Any], section: str, name: str) -> bool:
    return bool(nested(raw, section, name, "installed", default=False))


def read_go_manifest() -> dict[str, str]:
    text = (ROOT_DIR / "backend" / "go.mod").read_text(encoding="utf-8")
    module = re.search(r"^module\s+(\S+)$", text, re.MULTILINE)
    version = re.search(r"^go\s+(\S+)$", text, re.MULTILINE)
    return {
        "module": module.group(1) if module else "unknown",
        "go_version": version.group(1) if version else "unknown",
    }


def read_frontend_manifest() -> dict[str, Any]:
    package = json.loads((ROOT_DIR / "frontend" / "package.json").read_text(encoding="utf-8"))
    return {
        "name": str(package.get("name", "unknown")),
        "scripts": sorted(str(name) for name in package.get("scripts", {})),
        "bun_lock": (ROOT_DIR / "bun.lock").is_file(),
        "package_manager": "bun",
    }


def tool_choice(preferred: str, available: bool, use_for: str, fallback: str = "unavailable") -> dict[str, str]:
    return {
        "preferred": preferred if available else fallback,
        "fallback": fallback,
        "use_for": use_for,
    }


def build_inventory(raw: dict[str, Any]) -> dict[str, Any]:
    go_manifest = read_go_manifest()
    frontend_manifest = read_frontend_manifest()
    has_python = installed(raw, "runtimes", "python3")
    has_bash = installed(raw, "tools", "bash")
    has_just = installed(raw, "tools", "just")
    has_tea = installed(raw, "tools", "tea")
    has_gh = installed(raw, "tools", "gh")
    gh_authenticated = bool(nested(raw, "tools", "gh", "authenticated", default=False))
    ai_venv_present = bool(nested(raw, "repository", "project_ai_venv", "present", default=False))
    pyyaml_configured = bool(nested(raw, "python_packages", "pyyaml", "configured", default=False))
    pyyaml_installed = bool(nested(raw, "python_packages", "pyyaml", "installed", default=False))

    capabilities = {
        "wsl": bool(nested(raw, "platform", "wsl", default=False)),
        "go": installed(raw, "runtimes", "go"),
        "bun": installed(raw, "runtimes", "bun"),
        "node": installed(raw, "runtimes", "node"),
        "python": has_python,
        "git": installed(raw, "tools", "git"),
        "gh": has_gh,
        "gh_authenticated": gh_authenticated,
        "bash": has_bash,
        "just": has_just,
        "gitea_cli": has_tea,
        "rg": installed(raw, "tools", "rg"),
        "jq": installed(raw, "tools", "jq"),
        "docker": installed(raw, "tools", "docker"),
        "compose": installed(raw, "tools", "compose"),
        "vscode": installed(raw, "tools", "code"),
        "atlas": installed(raw, "tools", "atlas"),
        "delve": installed(raw, "tools", "dlv"),
        "codex_cli": installed(raw, "tools", "codex"),
        "powershell": installed(raw, "tools", "pwsh"),
        "ai_python_tools": ai_venv_present and pyyaml_installed,
    }

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_from": ".local/environment/tools.raw.yaml",
        "generator": "scripts/generate-ai-environment.py",
        "platform": {
            "family": "wsl-linux" if capabilities["wsl"] else str(nested(raw, "platform", "os", default="unknown")).lower(),
            "distro": nested(raw, "platform", "distro", default="unknown"),
            "shell": "bash",
        },
        "repository": {
            "backend": go_manifest,
            "frontend": frontend_manifest,
            "task_runner": {
                "manifest": "Justfile",
                "present": bool(nested(raw, "repository", "root_justfile", "present", default=False)),
            },
            "ai_tools": {
                "venv": {
                    "path": ".ai/venv",
                    "present": ai_venv_present,
                },
                "requirements": {
                    "path": ".ai/requirements.txt",
                    "present": bool(nested(raw, "repository", "ai_tools_requirements", "present", default=False)),
                },
                "pyyaml": {
                    "configured": pyyaml_configured,
                    "required_version": nested(raw, "python_packages", "pyyaml", "required_version", default="not-configured"),
                    "installed": pyyaml_installed,
                    "installed_version": nested(raw, "python_packages", "pyyaml", "installed_version", default="not-installed"),
                },
            },
        },
        "capabilities": capabilities,
        "tool_selection": {
            "search": tool_choice("rg", capabilities["rg"], "Repository text and file search.", "grep"),
            "json": tool_choice("jq", capabilities["jq"], "JSON inspection and transformation.", "python3" if has_python else "unavailable"),
            "shell": tool_choice("bash", has_bash, "Repository shell scripts."),
            "scripting": tool_choice("python3", has_python, "Non-trivial repository automation.", "bash" if has_bash else "unavailable"),
            "task_runner": tool_choice("just", has_just, "Repository setup, development, generation, Compose, and validation shortcuts."),
            "gitea_cli": tool_choice("tea", has_tea, "Gitea repository and Actions diagnostics; publication uses the scoped project skills."),
            "frontend_package_manager": tool_choice("bun", capabilities["bun"], "Frontend install, development, and build commands."),
            "backend_build_and_test": tool_choice("go", capabilities["go"], "Backend builds and tests."),
            "database_migrations": tool_choice("atlas", capabilities["atlas"], "Executes explicit forward migrations using Atlas Community v1.3.0; install with scripts/install-atlas.sh."),
            "go_debugger": tool_choice("dlv", capabilities["delve"], "Backend debugging from VS Code."),
            "powershell": tool_choice("pwsh", capabilities["powershell"], "Cross-host development and Windows environment automation."),
            "ai_governance": tool_choice(
                ".ai/venv/bin/python",
                capabilities["ai_python_tools"],
                "Runs YAML-backed repository governance validators.",
                "unavailable",
            ),
        },
        "rules": [
            "Optional personal environment observations; project requirements remain in the target checkout.",
            "Prefer root Justfile recipes when task_runner is available; otherwise use the documented direct Go, Bun, and Docker commands.",
            "Use Bun for all frontend dependency and script commands; there is no supported package-manager fallback.",
            "Commits use the staged-only pre-commit hook; pushes use the pushed-SHA full pre-push hook. Do not manually pre-run full gates or duplicate hooks solely to commit or push; timing authority: docs/development/agent-validation.md",
            "For explicit full backend validation use just check-backend; direct fallback: cd backend && make check",
            "For explicit full frontend validation use just check-frontend; direct fallback: cd frontend && bun run check",
            "Run Compose validation with just check-compose when available; equivalent fallback and validation cadence: docs/development/agent-validation.md",
            "Use rg for repository search when available.",
            "Gitea is the project development authority; gh availability is optional discovery, not a project prerequisite or PR tool.",
            "Bootstrap project-local governance dependencies with bash scripts/bootstrap-ai-tools.sh; do not install them into system Python.",
            "Do not infer support for tools, packages, MCP servers, or browser automation not listed here.",
        ],
    }


def emit_yaml(value: Any, indent: int = 0) -> list[str]:
    prefix = " " * indent
    if isinstance(value, dict):
        lines: list[str] = []
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                lines.append(f"{prefix}{key}:")
                lines.extend(emit_yaml(child, indent + 2))
            else:
                lines.append(f"{prefix}{key}: {format_scalar(child)}")
        return lines
    if isinstance(value, list):
        lines = []
        for child in value:
            if isinstance(child, (dict, list)):
                lines.append(f"{prefix}-")
                lines.extend(emit_yaml(child, indent + 2))
            else:
                lines.append(f"{prefix}- {format_scalar(child)}")
        return lines
    return [f"{prefix}{format_scalar(value)}"]


def format_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def main() -> None:
    raw = parse_simple_yaml(RAW_PATH)
    AI_PATH.parent.mkdir(parents=True, exist_ok=True)
    AI_PATH.write_text("\n".join(emit_yaml(build_inventory(raw))) + "\n", encoding="utf-8")
    print(f"Wrote {AI_PATH}")


if __name__ == "__main__":
    main()
