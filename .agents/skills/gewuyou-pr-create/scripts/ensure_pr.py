#!/usr/bin/env python3
"""Create or reconcile the selected branch PR through its hosting provider."""

from __future__ import annotations

import argparse
import os
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'scripts'))
from hosting import for_repository, Blocked, add_arguments, configure_arguments
from pool_markers import reserved_task_branch

MARKER_PREFIX = os.environ.get("GEWUYOU_MARKER_PREFIX", "workspace")
DESCRIPTION_BLOCK_START = f"<!-- {MARKER_PREFIX}-pr-create:description-start -->"
DESCRIPTION_BLOCK_END = f"<!-- {MARKER_PREFIX}-pr-create:description-end -->"
METADATA_BLOCK_START = f"<!-- {MARKER_PREFIX}-pr-create:managed-start -->"
METADATA_BLOCK_END = f"<!-- {MARKER_PREFIX}-pr-create:managed-end -->"
DEFAULT_BASE_BRANCH = os.environ.get("GEWUYOU_DEFAULT_BASE_BRANCH") or None


def set_marker_prefix(prefix: str) -> None:
    """Select the explicit namespace before rendering any managed PR regions."""
    global MARKER_PREFIX, DESCRIPTION_BLOCK_START, DESCRIPTION_BLOCK_END, METADATA_BLOCK_START, METADATA_BLOCK_END
    MARKER_PREFIX = prefix
    DESCRIPTION_BLOCK_START = f"<!-- {prefix}-pr-create:description-start -->"
    DESCRIPTION_BLOCK_END = f"<!-- {prefix}-pr-create:description-end -->"
    METADATA_BLOCK_START = f"<!-- {prefix}-pr-create:managed-start -->"
    METADATA_BLOCK_END = f"<!-- {prefix}-pr-create:managed-end -->"


class PrCreateError(RuntimeError):
    """Raised when the PR workflow must fail closed."""

    def __init__(self, message: str, diagnostics: list[str] | None = None):
        super().__init__(message)
        self.diagnostics = diagnostics or []


def run_command(args: list[str]) -> str:
    """Run a command and return stdout."""
    process = subprocess.run(args, capture_output=True, text=True, check=False)
    if process.returncode != 0:
        raise PrCreateError(
            f"Command failed: {' '.join(args)}",
            diagnostics=[process.stderr.strip() or process.stdout.strip()],
        )
    return process.stdout.strip()


def run_optional_command(args: list[str]) -> str:
    """Run a command whose empty/missing result is an expected state."""
    process = subprocess.run(args, capture_output=True, text=True, check=False)
    if process.returncode not in (0, 1):
        raise PrCreateError(
            f"Command failed: {' '.join(args)}",
            diagnostics=[process.stderr.strip() or process.stdout.strip()],
        )
    return process.stdout.strip()


def hosting():
    return for_repository(Path.cwd())


def valid_task_branch(branch: str) -> bool:
    return bool(branch) and not branch.startswith("-") and not reserved_task_branch(branch) and subprocess.run(
        ["git", "check-ref-format", "--branch", branch],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def get_current_branch() -> str:
    branch = run_command(["git", "branch", "--show-current"])
    if not branch:
        raise PrCreateError("Detached HEAD is not supported for the workspace PR helper.")
    return branch


def get_status_lines() -> list[str]:
    output = run_command(["git", "status", "--short"])
    return [line for line in output.splitlines() if line.strip()]


def get_upstream_branch(branch: str) -> tuple[str, str]:
    remote = run_optional_command(["git", "config", "--get", f"branch.{branch}.remote"])
    merge_ref = run_optional_command(["git", "config", "--get", f"branch.{branch}.merge"])
    if not remote or not merge_ref:
        raise PrCreateError(
            f"Branch '{branch}' has no configured upstream.",
            diagnostics=["Run $gewuyou-push first so the PR source branch is explicit."],
        )
    if not merge_ref.startswith("refs/heads/"):
        raise PrCreateError(
            f"Branch '{branch}' has unsupported upstream ref '{merge_ref}'.",
        )
    return remote, merge_ref.removeprefix("refs/heads/")


def get_head_subject() -> str:
    # A base-update merge on top of the task commits does not describe the change; follow the
    # branch's own first-parent line so newer commits merged in from the base are not chosen.
    return (run_command(["git", "log", "-1", "--first-parent", "--no-merges", "--pretty=%s"])
            or run_command(["git", "log", "-1", "--pretty=%s"]))


def choose_base_branch(base_override: str | None, existing_base: str | None = None) -> str:
    """Preserve an existing PR target unless explicitly overridden."""
    return base_override or existing_base or DEFAULT_BASE_BRANCH or get_repo_info()["default_branch"]


def load_description_file(path: str) -> str:
    description = Path(path).read_text(encoding="utf-8").strip()
    if not description:
        raise PrCreateError("PR description file is empty.")
    reserved_markers = (
        DESCRIPTION_BLOCK_START,
        DESCRIPTION_BLOCK_END,
        METADATA_BLOCK_START,
        METADATA_BLOCK_END,
    )
    if any(marker in description for marker in reserved_markers):
        raise PrCreateError("PR description file must not contain workspace-managed markers.")
    return description


def get_repository_slug() -> str:
    return hosting().repository


def get_repo_info() -> dict[str, Any]:
    api = hosting()
    repo = api.repository_info()
    return {
        "name_with_owner": api.repository,
        "default_branch": repo['default_branch'],
        "viewer_default_merge_method": (api.config.get("merge_method") or repo.get("default_merge_style") or "merge").upper(),
        "merge_commit_allowed": bool(repo.get('allow_merge_commits')),
        "rebase_merge_allowed": bool(repo.get('allow_rebase')),
        "squash_merge_allowed": bool(repo.get('allow_squash_merge')),
        "auto_merge_allowed": repo.get('allow_auto_merge', api.provider == 'gitea'),
        "branch_protection_rules": [],
        "url": repo.get('html_url', ''),
    }


def branch_has_protection(repo_info: dict[str, Any], branch: str) -> bool:
    for rule in repo_info["branch_protection_rules"]:
        pattern = rule["pattern"]
        if pattern == branch or pattern == "*":
            if (
                rule["requiresStatusChecks"]
                or rule["requiresStrictStatusChecks"]
                or rule["requiresApprovingReviews"]
            ):
                return True
    return False


def get_open_pull_requests(branch: str) -> list[dict[str, Any]]:
    payload = hosting().pulls(branch)
    return [
        {
            "number": item["number"],
            "title": item.get("title", ""),
            "url": item.get("html_url", ""),
            "body": item.get("body", ""),
            "baseRefName": item.get("base", {}).get("ref", ""),
            "headRefName": item.get("head", {}).get("ref", branch),
        }
        for item in (payload or [])
    ]


def render_managed_block(
    *,
    head_branch: str,
    base_branch: str,
    repo_info: dict[str, Any],
    diagnostics: list[str],
) -> str:
    lines = [
        METADATA_BLOCK_START,
        "workspace PR helper managed metadata",
        f"- repository: {repo_info['name_with_owner']}",
        f"- head: {head_branch}",
        f"- base: {base_branch}",
    ]
    if diagnostics:
        lines.append("- diagnostics:")
        lines.extend(f"  - {item}" for item in diagnostics)
    else:
        lines.append("- diagnostics: none")
    lines.append(METADATA_BLOCK_END)
    return "\n".join(lines)


def stable_managed_diagnostics(items: list[str]) -> list[str]:
    """Keep only diagnostics that should persist in the managed PR body."""
    unstable_prefixes = (
        "no open PR matched branch ",
    )
    return [item for item in items if not item.startswith(unstable_prefixes)]


def render_description_block(description: str) -> str:
    return "\n".join((DESCRIPTION_BLOCK_START, description, DESCRIPTION_BLOCK_END))


def merge_managed_block(
    existing_body: str,
    *,
    start_marker: str,
    end_marker: str,
    managed_block: str,
) -> str:
    existing_body = existing_body or ""
    start_count = existing_body.count(start_marker)
    end_count = existing_body.count(end_marker)
    if start_count != end_count:
        raise PrCreateError("Existing PR body has incomplete workspace-managed markers.")
    if start_count > 1:
        raise PrCreateError("Existing PR body has multiple workspace-managed blocks.")
    if start_count:
        start_index = existing_body.index(start_marker)
        end_index = existing_body.index(end_marker) + len(end_marker)
        merged = existing_body[:start_index].rstrip()
        suffix = existing_body[end_index:].lstrip()
        parts = [part for part in [merged, managed_block, suffix] if part]
        return "\n\n".join(parts)
    if not existing_body.strip():
        return managed_block
    return f"{existing_body.rstrip()}\n\n{managed_block}"


def merge_body(existing_body: str, description_block: str, metadata_block: str) -> str:
    with_description = merge_managed_block(
        existing_body,
        start_marker=DESCRIPTION_BLOCK_START,
        end_marker=DESCRIPTION_BLOCK_END,
        managed_block=description_block,
    )
    return merge_managed_block(
        with_description,
        start_marker=METADATA_BLOCK_START,
        end_marker=METADATA_BLOCK_END,
        managed_block=metadata_block,
    )


def choose_merge_method(repo_info: dict[str, Any]) -> str:
    method = repo_info["viewer_default_merge_method"]
    allowed = {
        "MERGE": repo_info["merge_commit_allowed"],
        "REBASE": repo_info["rebase_merge_allowed"],
        "SQUASH": repo_info["squash_merge_allowed"],
    }
    if method in allowed and allowed[method]:
        return method
    for fallback in ("MERGE", "SQUASH", "REBASE"):
        if allowed.get(fallback):
            return fallback
    raise PrCreateError("No allowed merge method is available for auto-merge.")


def write_temp_body(content: str) -> Path:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix=f"{MARKER_PREFIX}-pr-create-body-",
        suffix=".md",
        delete=False,
    ) as handle:
        handle.write(content)
        return Path(handle.name)


def update_pull_request(
    pr_number: int,
    *,
    repository: str,
    base_branch: str | None,
    title: str | None,
    body: str | None,
) -> None:
    payload: dict[str, str] = {}
    if base_branch is not None:
        payload["base"] = base_branch
    if title is not None:
        payload["title"] = title
    if body is not None:
        payload["body"] = body
    if not payload:
        return
    hosting().update_pull(pr_number, payload)


def create_pull_request(*, title: str, body: str, base_branch: str, head_branch: str) -> dict[str, Any]:
    api = hosting()
    try:
        payload = api.create_pull({"title": title, "body": body, "base": base_branch, "head": head_branch})
    except Blocked:
        matches = api.pulls(head_branch)
        if len(matches) != 1 or matches[0]['base']['ref'] != base_branch:
            raise PrCreateError('PR creation outcome is uncertain; reconcile the remote before retrying')
        payload = matches[0]
    return {
        "number": payload["number"],
        "url": payload.get("html_url", ""),
        "title": payload.get("title", title),
        "body": payload.get("body", body),
        "baseRefName": payload.get("base", {}).get("ref", base_branch),
        "headRefName": payload.get("head", {}).get("ref", head_branch),
    }


def enable_auto_merge(pr_number: int, merge_method: str) -> None:
    return hosting().auto_merge(pr_number, run_command(['git', 'rev-parse', 'HEAD']), merge_method.lower())


def build_result(
    *,
    action: str,
    pr: dict[str, Any] | None,
    head_branch: str,
    base_branch: str,
    auto_merge: str,
    diagnostics: list[str],
    status_lines: list[str],
) -> dict[str, Any]:
    return {
        "action": action,
        "pr_number": pr["number"] if pr else None,
        "pr_url": pr["url"] if pr else None,
        "pr_title": pr["title"] if pr else None,
        "head_branch": head_branch,
        "base_branch": base_branch,
        "auto_merge": auto_merge,
        "diagnostics": diagnostics,
        "working_tree_dirty": bool(status_lines),
        "working_tree_status": status_lines,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument("--harness", action="store_true", help="Explicit harness self-maintenance target")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned action without changing remote state.")
    parser.add_argument(
        "--base",
        help=f"Override the default PR base branch ({DEFAULT_BASE_BRANCH}).",
    )
    parser.add_argument("--title", help="Override the PR title.")
    parser.add_argument(
        "--description-file",
        required=True,
        help="Read the complete authored PR description from a file.",
    )
    parser.add_argument("--enable-auto-merge", action="store_true", help="Request auto-merge enablement.")
    parser.add_argument(
        "--confirm-automerge",
        action="store_true",
        help="Second confirmation required before auto-merge can be enabled.",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--json-output", help="Write the JSON result to a file.")
    parser.add_argument('--issue-plan', help='Reviewed issue plan; same dry-run flag guards issue and PR writes')
    parser.add_argument('--issue-result', help='Durable issue journal outside the selected repository')
    return parser.parse_args()


def maybe_write_json(path: str | None, payload: dict[str, Any]) -> None:
    if not path:
        return
    Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def publish_evidence(description: str, base: Path, *, dry_run: bool) -> tuple[str, dict[str, list[str]]]:
    """Replace local evidence images: uploaded through the adapter capability, else a text note."""
    from evidence import EvidenceError, capability, publish
    try:
        return publish(description, base, capability(), dry_run)
    except EvidenceError as error:
        raise PrCreateError(str(error)) from error


def render_text(result: dict[str, Any]) -> str:
    lines = [
        f"Action: {result['action']}",
        f"Head: {result['head_branch']}",
        f"Base: {result['base_branch']}",
        f"Auto-merge: {result['auto_merge']}",
    ]
    if result["pr_number"] is not None:
        lines.append(f"PR: #{result['pr_number']} {result['pr_url']}")
    if result.get("evidence"):
        lines.append("Evidence: " + "; ".join(f"{key} {', '.join(names)}" for key, names in result["evidence"].items()))
    if result["diagnostics"]:
        lines.append("Diagnostics:")
        lines.extend(f"- {item}" for item in result["diagnostics"])
    return "\n".join(lines)


def main() -> int:
    global DEFAULT_BASE_BRANCH
    args = parse_args()
    try:
        if args.harness:
            set_marker_prefix("harness")
        if (not args.harness and not os.environ.get("GEWUYOU_MARKER_PREFIX")) or re.fullmatch(r"[A-Za-z0-9_-]+", MARKER_PREFIX) is None:
            raise PrCreateError("Select a valid adapter marker namespace before managing PR markers")
        target = os.environ.get("GEWUYOU_PROJECT_ROOT")
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
        from workspace import resolve_project, configure_harness_environment
        try:
            selected = (configure_harness_environment if args.harness else resolve_project)(target)
        except (OSError, ValueError) as error:
            raise PrCreateError(str(error)) from error
        os.chdir(selected)
        if args.harness:
            DEFAULT_BASE_BRANCH = os.environ.get('GEWUYOU_DEFAULT_BASE_BRANCH') or None
        configure_arguments(args)
        if args.enable_auto_merge and not args.confirm_automerge:
            raise PrCreateError('Auto-merge requires --confirm-automerge; rejected before remote writes.')
        branch = get_current_branch()
        status_lines = get_status_lines()
        repo_info = get_repo_info()
        if branch == repo_info["default_branch"]:
            raise PrCreateError("Current branch matches the repository default branch; refusing to create a PR.")
        if not valid_task_branch(branch):
            raise PrCreateError(
                "Current branch must be a valid Git branch."
            )
        _, upstream_branch = get_upstream_branch(branch)
        if upstream_branch != branch:
            raise PrCreateError(
                f"Current branch '{branch}' pushes to '{upstream_branch}', which is not supported for PR creation.",
            )
        remote_source = run_command(['git', 'ls-remote', '--exit-code', 'origin', 'refs/heads/' + branch]).splitlines()
        local_head = run_command(['git', 'rev-parse', 'HEAD'])
        if len(remote_source) != 1 or remote_source[0].split()[0] != local_head:
            raise PrCreateError('Origin source SHA differs from local HEAD; complete the authorized push before PR writes.')
        base_branch = choose_base_branch(args.base)
        existing_prs = get_open_pull_requests(branch)
        if len(existing_prs) > 1:
            raise PrCreateError(
                f"Multiple open PRs matched branch '{branch}'.",
                diagnostics=[f"Matched PR numbers: {', '.join(str(pr['number']) for pr in existing_prs)}"],
            )

        if existing_prs:
            base_branch = choose_base_branch(args.base, existing_prs[0]['baseRefName'])

        description = load_description_file(args.description_file)
        from task_state import current as current_task
        _, task = current_task(selected)
        if not args.dry_run and task and task.get('hold') and task.get('hold_scope','all') != 'merge':
            raise PrCreateError('Task hold prohibits publication; resolve the recorded human operation')
        if not args.dry_run and task and set(task.get('limits', [])) & {'read-only','implement-only','prepare-only','no-pr'}:
            raise PrCreateError('Recorded task limits prohibit PR or issue writes')
        description, evidence = publish_evidence(description, Path(args.description_file).resolve().parent,
                                                 dry_run=args.dry_run)
        # Validate existing managed regions before any optional issue creation.
        merge_body(existing_prs[0]['body'] if existing_prs else '',
                   render_description_block(description),
                   render_managed_block(head_branch=branch, base_branch=base_branch,
                                        repo_info=repo_info, diagnostics=[]))
        issue_result = None
        if args.issue_plan:
            from publication import reconcile
            if not args.dry_run and not args.issue_result:
                raise PrCreateError('--issue-result is required for reconciled issue writes')
            if args.issue_result and Path(args.issue_result).resolve().is_relative_to(selected):
                raise PrCreateError('Keep the issue journal outside the selected repository')
            try:
                issue_plan = json.loads(Path(args.issue_plan).read_text())
                issue_plan['base'] = base_branch
                issue_result = reconcile(selected, hosting(), issue_plan, args.dry_run, args.issue_result)
            except (Blocked, OSError, ValueError) as error:
                raise PrCreateError(str(error)) from error
            references = [item['reference'] for item in issue_result['issues'] if item.get('reference')]
            description += ''.join('\n\n' + ref for ref in references if ref not in description.splitlines())
        diagnostics: list[str] = []
        action = "dry_run" if args.dry_run else "created"
        pr: dict[str, Any] | None = None

        if existing_prs:
            pr = existing_prs[0]
            action = "reused"
            if pr["headRefName"] != branch:
                raise PrCreateError(
                    f"Open PR #{pr['number']} head branch '{pr['headRefName']}' does not match current branch '{branch}'."
                )
            if pr["baseRefName"] != base_branch:
                diagnostics.append(f"existing PR base is '{pr['baseRefName']}', target base is '{base_branch}'")
        else:
            diagnostics.append(f"no open PR matched branch '{branch}'")

        managed_block = render_managed_block(
            head_branch=branch,
            base_branch=base_branch,
            repo_info=repo_info,
            diagnostics=stable_managed_diagnostics(diagnostics),
        )
        body = merge_body(
            pr["body"] if pr else "",
            render_description_block(description),
            managed_block,
        )
        title = args.title or (pr["title"] if pr else get_head_subject())

        if not args.dry_run:
            if pr is None:
                pr = create_pull_request(title=title, body=body, base_branch=base_branch, head_branch=branch)
                action = "created"
            else:
                updates_needed = (
                    body != (pr.get("body") or "")
                    or (args.title is not None and args.title != pr["title"])
                    or pr["baseRefName"] != base_branch
                )
                if updates_needed:
                    update_pull_request(
                        pr["number"],
                        repository=repo_info["name_with_owner"],
                        base_branch=base_branch if pr["baseRefName"] != base_branch else None,
                        title=args.title if args.title is not None else None,
                        body=body if body != (pr.get("body") or "") else None,
                    )
                    pr["body"] = body
                    pr["baseRefName"] = base_branch
                    if args.title is not None:
                        pr["title"] = args.title
                    action = "updated"
        else:
            if pr is None:
                action = "dry_run"

        auto_merge = "not_requested"
        if args.enable_auto_merge:
            if task and (task.get('hold') or set(task.get('limits', [])) & {'read-only','implement-only','prepare-only','no-merge'}):
                auto_merge = 'blocked'
                diagnostics.append('Task hold or limits prohibit automatic merge; PR identity is retained')
            elif args.dry_run:
                auto_merge = 'would_enable'
            else:
                try:
                    if not repo_info['auto_merge_allowed']:
                        raise Blocked('Automatic merge is unavailable on this repository/server')
                    api = hosting()
                    rules = api.protections(base_branch)
                    if not any(p.get('enable_status_check') or p.get('required_approvals') or p.get('rules') for p in rules):
                        raise Blocked('No enforcing branch protection found; automatic merge was not enabled')
                    method = api.merge_method(api.repository_info())
                    auto_merge = enable_auto_merge(pr['number'], method.upper())
                except (Blocked, OSError, ValueError) as error:
                    auto_merge = 'blocked'
                    diagnostics.append(str(error))

        result = build_result(
            action=action,
            pr=pr,
            head_branch=branch,
            base_branch=base_branch,
            auto_merge=auto_merge,
            diagnostics=diagnostics,
            status_lines=status_lines,
        )
        if issue_result is not None:
            result['issues'] = issue_result
        if evidence:
            result['evidence'] = evidence
        if not args.dry_run and pr is not None:
            from task_state import bind_pr
            try:
                result['task_binding'] = bind_pr(selected,pr['number'],base_branch)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                result.update(action='association_pending',task_binding={'status':'pending','error':str(error)})
                maybe_write_json(args.json_output,result)
                print(json.dumps(result,indent=2,ensure_ascii=False))
                return 1
        maybe_write_json(args.json_output, result)
        if args.format == "json":
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(render_text(result))
        return 1 if auto_merge == 'blocked' else 0
    except (PrCreateError, Blocked, OSError, ValueError) as error:
        result = {
            "action": "blocked",
            "pr_number": None,
            "pr_url": None,
            "head_branch": None,
            "base_branch": None,
            "auto_merge": "blocked",
            "diagnostics": [str(error), *getattr(error, 'diagnostics', [])],
        }
        maybe_write_json(args.json_output, result)
        if args.format == "json":
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(render_text(result))
        return 1


if __name__ == "__main__":
    from platform_support import utf8_entry
    utf8_entry()
    sys.exit(main())
