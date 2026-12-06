#!/usr/bin/env python3
"""Produce a bounded local and remote CI diagnosis through the selected hosting provider."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any


sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from workspace import resolve_project
from hosting import for_repository, add_arguments, configure_arguments, Blocked
ROOT = resolve_project(os.environ.get("GEWUYOU_PROJECT_ROOT"))
WORKFLOW_DIRECTORY = None
BASH_SENSITIVE_MARKERS = (
    "set -euo pipefail",
    "set -o pipefail",
    "[[",
    "]]",
    " =~ ",
    "source ",
    "shopt ",
    "declare -",
    "<<<",
)
SAFE_CACHE_FALLBACK_PATHS = ("~/.bun/install/cache", "~/.cache/trivy")
MANUAL_REPAIR_BOUNDARY = (
    "High-risk repairs remain confirmation-gated: external reruns/dispatches/deployments, "
    "secrets or credentials, auth policy, database/data changes, production exposure, "
    "broad unpinned toolchain upgrades, destructive filesystem actions, and history rewrites. "
    "Safe source, test, Dockerfile, Compose, and workflow fixes are expected to be applied "
    "outside this workflow-only helper and validated before closeout."
)


def command(args: list[str], *, cwd: Path = ROOT) -> tuple[int, str, str]:
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    return completed.returncode, completed.stdout, completed.stderr


def resolve_sha(requested: str) -> str:
    code, stdout, stderr = command(["git", "rev-parse", "--verify", f"{requested}^{{commit}}"])
    if code != 0:
        raise RuntimeError(f"cannot resolve commit {requested!r}: {stderr.strip() or 'git rev-parse failed'}")
    return stdout.strip()


def origin_slug() -> str | None:
    code, stdout, _ = command(["git", "config", "--get", "remote.origin.url"])
    if code != 0:
        return None
    remote = stdout.strip().removesuffix(".git")
    if ":" in remote and "@" in remote.split(":", 1)[0]:
        path = remote.rsplit(":", 1)[-1]
    else:
        path = remote.rstrip("/").rsplit("/", 2)[-2:]
        path = "/".join(path)
    return path if path.count("/") == 1 else None


def extract_snapshot(sha: str, destination: Path) -> None:
    archive = subprocess.run(["git", "archive", sha], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        tar.extractall(destination, filter="data")


def workflow_findings(workflow_dir: Path) -> list[dict[str, str]]:
    try:
        argv = json.loads(os.environ.get("GEWUYOU_CI_REPORT_ARGV", "null"))
    except json.JSONDecodeError as error:
        raise RuntimeError("Invalid CI report capability") from error
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
        raise RuntimeError("Select an adapter ci-report capability before policy diagnosis")
    result = subprocess.run([*argv, str(workflow_dir)], cwd=workflow_dir.parent.parent,
                            text=True, capture_output=True)
    if result.returncode not in (0, 1):
        raise RuntimeError('Project workflow validation entrypoint failed: ' + result.stderr)
    try:
        findings = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError('Project workflow validation did not return JSON') from error
    if not isinstance(findings, list):
        raise RuntimeError('Invalid project workflow validation report')
    return findings


def local_findings(sha: str) -> list[dict[str, str]]:
    with tempfile.TemporaryDirectory(prefix="workspace-ci-diagnosis-") as temporary:
        snapshot = Path(temporary)
        extract_snapshot(sha, snapshot)
        return workflow_findings(snapshot / WORKFLOW_DIRECTORY)


def line_indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def step_ranges(lines: list[str]) -> list[tuple[int, int]]:
    starts = [
        index
        for index, line in enumerate(lines)
        if line.lstrip().startswith("-") and line.lstrip()[1:2].isspace()
    ]
    return [
        (start, starts[position + 1] if position + 1 < len(starts) else len(lines))
        for position, start in enumerate(starts)
    ]


def property_lines(lines: list[str], start: int, end: int, name: str) -> list[int]:
    candidates = [
        index
        for index in range(start, end)
        if lines[index].lstrip().startswith(f"{name}:")
    ]
    if not candidates:
        return []
    property_indent = line_indent(lines[candidates[0]])
    return [index for index in candidates if line_indent(lines[index]) == property_indent]


def run_text(lines: list[str], run_index: int, end: int) -> str:
    line = lines[run_index]
    _, _, inline = line.partition(":")
    text = inline.strip()
    if text not in {"|", ">", "|-", ">-", "|+", ">+"}:
        return text
    run_indent = line_indent(line)
    block: list[str] = []
    for candidate in lines[run_index + 1 : end]:
        if candidate.strip() and line_indent(candidate) <= run_indent:
            break
        block.append(candidate)
    return "".join(block)


def bash_sensitive(text: str) -> bool:
    return any(marker in text for marker in BASH_SENSITIVE_MARKERS) or bool(
        re.search(r"\$\{[^}\n]+,,\}", text)
    )


def cache_value(lines: list[str], index: int) -> str:
    return lines[index].split(":", 1)[1].strip()


def repair_workflow(path: Path, *, write: bool = True) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    replacements: dict[int, str] = {}
    insertions: dict[int, list[str]] = {}
    changes: list[dict[str, str]] = []
    relative_path = path.relative_to(path.parents[2]).as_posix()

    for start, end in step_ranges(lines):
        run_indices = property_lines(lines, start, end, "run")
        if run_indices and bash_sensitive(run_text(lines, run_indices[0], end)):
            run_index = run_indices[0]
            shell_indices = property_lines(lines, start, end, "shell")
            if shell_indices:
                shell_index = shell_indices[0]
                shell_value = cache_value(lines, shell_index).strip("'\"").lower()
                if shell_value in {"sh", "default"}:
                    replacements[shell_index] = (
                        f"{' ' * line_indent(lines[shell_index])}shell: bash\n"
                    )
                    changes.append(
                        {
                            "path": relative_path,
                            "kind": "bash-shell",
                            "detail": "changed an incompatible shell declaration to bash for Bash-specific syntax",
                        }
                    )
            else:
                indent = " " * line_indent(lines[run_index])
                insertions.setdefault(run_index, []).append(f"{indent}shell: bash\n")
                changes.append(
                    {
                        "path": relative_path,
                        "kind": "bash-shell",
                        "detail": "declared bash for a run step using Bash-specific syntax",
                    }
                )

        uses_indices = property_lines(lines, start, end, "uses")
        if not uses_indices or not lines[uses_indices[0]].lstrip().startswith("uses: actions/cache@"):
            continue
        path_indices = property_lines(lines, start, end, "path")
        key_indices = property_lines(lines, start, end, "key")
        if not path_indices or not key_indices:
            continue
        cache_path = cache_value(lines, path_indices[0]).strip("'\"")
        key_index = key_indices[0]
        key_value = cache_value(lines, key_index)
        if (
            cache_path == "~/.cache/trivy"
            and key_value.startswith("trivy-db-")
            and "${{ runner.arch }}" not in key_value
        ):
            updated_key = key_value.replace(
                "${{ runner.os }}", "${{ runner.os }}-${{ runner.arch }}", 1
            )
            replacements[key_index] = f"{' ' * line_indent(lines[key_index])}key: {updated_key}\n"
            changes.append(
                {
                    "path": relative_path,
                    "kind": "cache-key",
                    "detail": "added runner architecture to the Trivy database cache key",
                }
            )
            key_value = updated_key

        restore_indices = property_lines(lines, start, end, "restore-keys")
        if restore_indices:
            restore_index = restore_indices[0]
            restore_indent = line_indent(lines[restore_index])
            for index in range(restore_index + 1, end):
                if lines[index].strip() and line_indent(lines[index]) <= restore_indent:
                    break
                if "${{ runner.os }}" not in lines[index] or "${{ runner.arch }}" in lines[index]:
                    continue
                replacements[index] = lines[index].replace(
                    "${{ runner.os }}", "${{ runner.os }}-${{ runner.arch }}", 1
                )
                changes.append(
                    {
                        "path": relative_path,
                        "kind": "cache-fallback",
                        "detail": "kept the cache fallback within the same runner architecture",
                    }
                )
        elif cache_path in SAFE_CACHE_FALLBACK_PATHS and "${{ hashFiles(" in key_value:
            prefix = key_value.split("-${{ hashFiles(", 1)[0] + "-"
            indent = " " * line_indent(lines[key_index])
            child_indent = indent + "  "
            insertions.setdefault(key_index + 1, []).extend(
                [f"{indent}restore-keys: |\n", f"{child_indent}{prefix}\n"]
            )
            changes.append(
                {
                    "path": relative_path,
                    "kind": "cache-fallback",
                    "detail": "added a version/OS/architecture-scoped fallback for a safe download/database cache",
                }
            )

    if not changes:
        return changes
    repaired: list[str] = []
    for index, line in enumerate(lines):
        repaired.extend(insertions.get(index, []))
        repaired.append(replacements.get(index, line))
    repaired.extend(insertions.get(len(lines), []))
    if write:
        path.write_text("".join(repaired), encoding="utf-8")
    return changes


def repair_snapshot(sha: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="workspace-ci-repair-") as temporary:
        snapshot = Path(temporary)
        extract_snapshot(sha, snapshot)
        workflow_dir = snapshot / WORKFLOW_DIRECTORY
        before = workflow_findings(workflow_dir)
        changes: list[dict[str, str]] = []
        for path in sorted((*workflow_dir.glob("*.yaml"), *workflow_dir.glob("*.yml"))):
            changes.extend(repair_workflow(path, write=True))
        after = workflow_findings(workflow_dir)
        return {
            "status": "applied" if changes else "not_applicable",
            "snapshot": "temporary archived snapshot only",
            "changed_files": sorted({change["path"] for change in changes}),
            "changes": changes,
            "workflow_findings_before": before,
            "workflow_findings_after": after,
            "manual_only": [MANUAL_REPAIR_BOUNDARY],
            "reason": None if changes else "No deterministic known workflow repair matched the archived snapshot.",
        }


def workflow_status() -> list[str]:
    code, stdout, stderr = command(
        ["git", "status", "--porcelain=v1", "--untracked-files=all", "--", WORKFLOW_DIRECTORY]
    )
    if code != 0:
        raise RuntimeError(f"cannot inspect workflow changes: {stderr.strip() or 'git status failed'}")
    return [line for line in stdout.splitlines() if line.strip()]


def blocked_repair(reason: str, *, target_sha: str, current_sha: str, paths: list[str] | None = None) -> dict[str, Any]:
    return {
        "status": "blocked",
        "scope": "current checkout",
        "target_sha": target_sha,
        "current_checkout_sha": current_sha,
        "changed_files": [],
        "changes": [],
        "blocking_paths": paths or [],
        "reason": reason,
        "manual_only": [MANUAL_REPAIR_BOUNDARY],
    }


def repair_current_checkout(sha: str) -> dict[str, Any]:
    current_sha = resolve_sha("HEAD")
    if sha != current_sha:
        return blocked_repair(
            "Current-checkout repair requires the target to resolve to HEAD; use --snapshot-only for another commit.",
            target_sha=sha,
            current_sha=current_sha,
        )

    dirty_workflows = workflow_status()
    if dirty_workflows:
        return blocked_repair(
            "Current-checkout repair refuses to overlap pre-existing local workflow changes.",
            target_sha=sha,
            current_sha=current_sha,
            paths=dirty_workflows,
        )

    workflow_dir = ROOT / WORKFLOW_DIRECTORY
    paths = sorted((*workflow_dir.glob("*.yaml"), *workflow_dir.glob("*.yml")))
    before = workflow_findings(workflow_dir)
    planned: list[dict[str, str]] = []
    for path in paths:
        planned.extend(repair_workflow(path, write=False))
    if planned:
        changes: list[dict[str, str]] = []
        for path in paths:
            changes.extend(repair_workflow(path, write=True))
    else:
        changes = []
    after = workflow_findings(workflow_dir)
    return {
        "status": "applied" if changes else "not_applicable",
        "scope": "current checkout",
        "target_sha": sha,
        "current_checkout_sha": current_sha,
        "changed_files": sorted({change["path"] for change in changes}),
        "changes": changes,
        "workflow_findings_before": before,
        "workflow_findings_after": after,
        "manual_only": [MANUAL_REPAIR_BOUNDARY],
        "reason": None if changes else "No deterministic known workflow repair matched the current checkout.",
    }


def redact_log(log: str) -> str:
    log = re.sub(r'(?i)(authorization\s*[:=]\s*)(?:(?:bearer|basic)\s+)?\S+', r'\1[redacted]', log)
    log = re.sub(r'(?i)(\b\w*(?:token|password|secret|api_key)\s*[:=]\s*)\S+', r'\1[redacted]', log)
    log = re.sub(r'(?i)(\bbearer\s+)\S+', r'\1[redacted]', log)
    return re.sub(r'https?://[^\s/@]+:[^\s/@]+@', 'https://[redacted]@', log)


def remote_evidence(api, sha: str, include_logs=False) -> dict[str, Any]:
    evidence = {'hosting': api.identity(), 'repo': api.repository, 'matching_runs': []}
    for candidate in api.runs(sha):
        detail = api.get_run(candidate['id'])
        if detail.get('head_sha') != sha:
            raise Blocked('Workflow run source changed during diagnosis')
        jobs = api.jobs(detail['id'])
        failures = []
        for job in jobs:
            if job.get('conclusion') not in {'failure','cancelled','timed_out','action_required'}:
                continue
            item = {k: job.get(k) for k in ('id','name','status','conclusion')}
            item['failed_steps'] = [{k: step.get(k) for k in ('name','conclusion')} for step in job.get('steps', [])
                                    if step.get('conclusion') in {'failure','cancelled','timed_out'}]
            if include_logs:
                try:
                    log = redact_log(api.job_log(detail['id'], job['id']))
                    item.update(log_excerpt=log[-12000:], log_truncated=len(log)>12000)
                except (OSError, RuntimeError):
                    item.update(log_status='unavailable', reason='Failed-job log could not be retrieved')
            failures.append(item)
        evidence['matching_runs'].append({**{k: detail.get(k) for k in
            ('id','status','conclusion','head_sha','head_branch','event','html_url')}, 'failed_jobs': failures})
    return evidence


def workflow_repair(api, sha: str, snapshot_only: bool) -> dict[str, Any]:
    # Strategies are opt-in provider capabilities and always require member policy evidence.
    strategies = {"bash-cache": repair_snapshot if snapshot_only else repair_current_checkout}
    if api.workflow_repair is not None and api.workflow_repair not in strategies:
        raise Blocked('Unknown provider workflow repair strategy')
    if api.workflow_repair is None or not os.environ.get("GEWUYOU_CI_REPORT_ARGV"):
        return {'status': 'not_applicable', 'changed_files': [],
                'reason': 'No applicable built-in repair with member policy evidence; use repository-owned fixes'}
    return strategies[api.workflow_repair](sha)


def main() -> int:
    global WORKFLOW_DIRECTORY
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument("--sha", default="HEAD", help="commit, tag, or branch to inspect (default: HEAD)")
    parser.add_argument("--repo", help="Expected owner/repository identity (must match origin)")
    parser.add_argument("--login", help="Legacy Tea login; use its existing server authentication")
    parser.add_argument("--logs", action="store_true", help="Include bounded, redacted failed-job excerpts")
    parser.add_argument("--no-remote", action="store_true", help="skip remote Actions queries")
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="diagnose without repairing the current checkout (default mode performs guarded repair)",
    )
    parser.add_argument(
        "--repair",
        action="store_true",
        help="explicitly request the default guarded current-checkout repair mode (backward-compatible spelling)",
    )
    parser.add_argument(
        "--snapshot-only",
        action="store_true",
        help="preview deterministic repairs in a temporary archive without changing the current checkout",
    )
    args = parser.parse_args()
    if args.read_only and args.snapshot_only:
        parser.error("--read-only cannot be combined with --snapshot-only")
    if args.read_only and args.repair:
        parser.error("--read-only cannot be combined with --repair")

    repair_requested = not args.read_only

    try:
        configure_arguments(args)
        api = for_repository(ROOT)
        if args.login:
            api.select_login(args.login)
        if args.repo and args.repo.casefold() != api.repository.casefold():
            raise Blocked('Requested repository differs from origin')
        if not api.workflow_directory:
            raise Blocked('Workflow diagnosis is unavailable for the selected provider')
        WORKFLOW_DIRECTORY = api.workflow_directory
        resolved = resolve_sha(args.sha)
        report: dict[str, Any] = {
            "requested_sha": args.sha,
            "resolved_sha": resolved,
            "branch": command(["git", "branch", "--show-current"])[1].strip() or None,
            "local": ({"status": "ok", "workflow_findings": local_findings(resolved)}
                      if os.environ.get('GEWUYOU_CI_REPORT_ARGV') else
                      {"status": "unavailable", "reason": "No member ci-report capability declared"}),
        }
        if repair_requested:
            report["repair"] = workflow_repair(api, resolved, args.snapshot_only)
        if args.no_remote:
            report["remote"] = {"status": "skipped", "reason": "--no-remote"}
        else:
            try:
                report['remote'] = {'status': 'ok', **remote_evidence(api, resolved, args.logs)}
            except (OSError, RuntimeError) as error:
                report['remote'] = {'status': 'unavailable', 'reason': str(error)}
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return 3 if report.get("repair", {}).get("status") == "blocked" else 0
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"diagnosis failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
