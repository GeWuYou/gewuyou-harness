"""Data-only workspace adapters; repository rules remain authoritative."""
from __future__ import annotations
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
import os
import json
import re
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[1]
LOCAL_CONFIG = ROOT / ".local/targets.toml"
ID = re.compile(r"[a-z0-9][a-z0-9_-]*")
EFFECTS = {"check", "generate", "service", "publish", "deploy"}

def identifier(value):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise ValueError(f"invalid identifier: {value!r}")
    return value

def relative(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError(f"invalid relative path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise ValueError(f"path escapes checkout: {value}")
    return value

def keys(table, allowed, label):
    if not isinstance(table, dict) or set(table) - set(allowed):
        raise ValueError(f"invalid or unknown fields in {label}")


def validate_hosting(hosting, *, local=False):
    from hosting import PROVIDERS
    keys(hosting, {'provider', 'api_url'} if local else {'provider', 'api_url', 'merge_method', 'merge_queue'}, 'member hosting')
    if ('provider' in hosting or (hosting and not local)) and hosting.get('provider') not in PROVIDERS:
        raise ValueError('hosting.provider must be one of ' + ', '.join(sorted(PROVIDERS)))
    if 'api_url' in hosting:
        from urllib.parse import urlsplit
        if not isinstance(hosting['api_url'], str):
            raise ValueError('hosting.api_url must be a credential-free HTTP API base')
        url = urlsplit(hosting['api_url'])
        if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('hosting.api_url must be a credential-free HTTP API base')
    if 'merge_method' in hosting and hosting['merge_method'] not in {'merge', 'squash', 'rebase'}:
        raise ValueError('invalid hosting.merge_method')
    if 'merge_queue' in hosting and type(hosting['merge_queue']) is not bool:
        raise ValueError('hosting.merge_queue must be a boolean')

def read_toml(path):
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        hint = " (copy targets.toml.example to .local/targets.toml)" if path.name == "targets.toml" else ""
        raise ValueError(f"missing TOML configuration: {path}{hint}") from error
    except OSError as error:
        raise ValueError(f"unreadable TOML configuration: {path}") from error
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"invalid TOML configuration: {path}: {error}") from error

def _git_root(path):
    try:
        return Path(subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
            text=True, stderr=subprocess.PIPE).strip()).resolve()
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError(f"not a Git checkout: {path}") from error

def resolve_project(value):
    if not value:
        raise ValueError("an explicit checkout is required")
    path = Path(value).expanduser().resolve(strict=True)
    root = _git_root(path)
    if root == ROOT or ROOT in root.parents or root in ROOT.parents:
        raise ValueError("target overlaps the harness")
    common = subprocess.check_output(['git', '-C', str(root), 'rev-parse', '--path-format=absolute', '--git-common-dir'], text=True).strip()
    own_common = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', '--path-format=absolute', '--git-common-dir'], text=True).strip()
    if Path(common).resolve() == Path(own_common).resolve():
        raise ValueError('target overlaps the harness; self-maintenance requires explicit --harness')
    if path != root:
        raise ValueError("select the Git root; command cwd is a separate relative path")
    return root

def resolve_harness_checkout(value):
    """Explicit self-maintenance target; never relax product resolution."""
    if not value:
        raise ValueError("an explicit harness checkout is required")
    root = Path(value).expanduser().resolve(strict=True)
    if _git_root(root) != root:
        raise ValueError("select the harness Git root")
    def git(path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], text=True, stderr=subprocess.PIPE).strip()
    own_common = Path(git(ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    selected_common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    registered = {Path(line[9:]).resolve() for line in git(ROOT, "worktree", "list", "--porcelain").splitlines()
                  if line.startswith("worktree ")}
    if selected_common != own_common or root not in registered:
        raise ValueError("explicit self-maintenance target must be a registered worktree of this harness")
    return root


def primary_checkout(checkout, timeout=60, deadline=None):
    """Resolve the registered primary checkout from shared Git metadata."""
    import time

    def git(path, *args):
        remaining = timeout if deadline is None else min(timeout, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError('Harness refresh deadline exceeded.')
        return subprocess.check_output(
            ['git', '-C', str(path), *args], text=True, stderr=subprocess.PIPE,
            timeout=remaining).strip()

    common = Path(git(checkout, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()
    if common.name != '.git':
        raise ValueError(f'unsupported git common directory: {common}')
    primary = common.parent
    registered = git(checkout, 'worktree', 'list', '--porcelain')
    roots = {Path(line[9:]).resolve() for line in registered.splitlines()
             if line.startswith('worktree ')}
    if primary not in roots or Path(git(primary, 'rev-parse', '--show-toplevel')).resolve() != primary:
        raise ValueError('canonical primary checkout is unavailable or unregistered')
    return primary


def harness_environment(value, environ=None):
    """Build an explicit self-maintenance context without product configuration."""
    root = resolve_harness_checkout(value)
    inherited = dict(os.environ if environ is None else environ)
    common = subprocess.check_output(
        ['git', '-C', str(root), 'rev-parse', '--path-format=absolute', '--git-common-dir'], text=True).strip()
    default = subprocess.run(['git', '-C', str(root), 'symbolic-ref', '--quiet', '--short',
                              'refs/remotes/origin/HEAD'], capture_output=True, text=True)
    base = default.stdout.strip() if default.returncode == 0 else ''
    if base and not base.startswith('origin/'):
        raise ValueError('origin/HEAD must name a branch of the origin remote')
    origin = subprocess.check_output(['git', '-C', str(root), 'config', '--get', 'remote.origin.url'], text=True).strip()
    hosting = {}
    capacity = '8'
    if inherited.get('GEWUYOU_TARGET_KIND') == 'harness' and inherited.get('GEWUYOU_PROJECT_ROOT'):
        previous = subprocess.run(['git', '-C', inherited['GEWUYOU_PROJECT_ROOT'], 'rev-parse',
                                   '--path-format=absolute', '--git-common-dir'], capture_output=True, text=True)
        if previous.returncode == 0 and Path(previous.stdout.strip()).resolve() == Path(common).resolve():
            capacity = inherited.get('GEWUYOU_MAX_WORKTREE_SLOTS', '8')
            hosting = json.loads(inherited.get('GEWUYOU_HOSTING', '{}'))
            if not isinstance(hosting, dict) or hosting.get('origin', origin) != origin:
                raise ValueError('Self-maintenance hosting identity changed')
    env = {key: val for key, val in inherited.items() if not key.startswith('GEWUYOU_')}
    env.pop('PREVIEW_TASK_ID', None)
    env.update(GEWUYOU_TARGET_KIND='harness', GEWUYOU_PROJECT_ROOT=str(root),
               GEWUYOU_MARKER_PREFIX='harness', GEWUYOU_SHARED_LINKS='[]',
               GEWUYOU_POOL_BASE_REF=base, GEWUYOU_DEFAULT_BASE_BRANCH=base.removeprefix('origin/'),
               GEWUYOU_MAX_WORKTREE_SLOTS=capacity, GEWUYOU_HOSTING=json.dumps({**hosting, 'origin': origin}))
    return env


def configure_harness_environment(value):
    env = harness_environment(value)
    for key in list(os.environ):
        if key.startswith('GEWUYOU_') or key == 'PREVIEW_TASK_ID':
            os.environ.pop(key)
    os.environ.update(env)
    return Path(env['GEWUYOU_PROJECT_ROOT'])


def contained(root, value):
    path = (root / relative(value)).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"resolved path escapes checkout: {value}")
    return path

def validate_manifest(adapter):
    adapter = Path(adapter).expanduser().resolve(strict=True)
    data = read_toml(adapter / "workspace.toml")
    keys(data, {"workspace","members","capabilities","relations","workflows","worktree","reporting"}, "manifest")
    info = data.get("workspace")
    keys(info, {"id","schema","default_member","marker_prefix","default_base_branch"}, "workspace")
    if type(info.get("schema")) is not int or info["schema"] != 1:
        raise ValueError("unsupported workspace schema")
    identifier(info.get("id"))
    identifier(info.get("marker_prefix", info["id"]))
    if "default_base_branch" in info:
        branch = info["default_base_branch"]
        if not isinstance(branch, str) or subprocess.run(
                ["git","check-ref-format","refs/heads/"+branch],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
            raise ValueError("invalid default base branch")
    # Structural guard only; prose semantics still require review.
    forbidden = {"AGENTS.md","CLAUDE.md","SKILL.md",".agents",".codex",".claude","skills"}
    for path in adapter.rglob("*"):
        parts = path.relative_to(adapter).parts
        if any(part in {".git",".local"} for part in parts):
            continue
        if path.name in forbidden:
            raise ValueError(f"adapter contains project knowledge or agent configuration: {path.name}")
    members = data.get("members")
    if not isinstance(members,dict) or not members:
        raise ValueError("declare at least one repository member")
    for name,spec in members.items():
        identifier(name)
        keys(spec, {"role","required_files","repository","hosting"}, f"member {name}")
        hosting = spec.get('hosting', {})
        validate_hosting(hosting)
        if not isinstance(spec.get("role"),str) or not spec["role"]:
            raise ValueError("member role is required")
        files=spec.get("required_files",[])
        if not isinstance(files,list):
            raise ValueError("required_files must be a list")
        for path in files: relative(path)
        if "repository" in spec and (not isinstance(spec["repository"],str) or not spec["repository"]):
            raise ValueError("repository identity must be a nonempty string")
    if info.get("default_member") and info["default_member"] not in members:
        raise ValueError("unknown default member")
    capabilities=data.get("capabilities",{})
    if not isinstance(capabilities,dict):
        raise ValueError("capabilities must be a table")
    for name,spec in capabilities.items():
        identifier(name)
        keys(spec, {"member","argv","cwd","effect"}, f"capability {name}")
        if spec.get("member") not in members:
            raise ValueError("capability references an unknown member")
        argv=spec.get("argv")
        if not isinstance(argv,list) or not argv or not all(isinstance(a,str) and a and "\0" not in a for a in argv):
            raise ValueError("capability argv must be nonempty strings")
        relative(spec.get("cwd","."))
        if spec.get("effect") not in EFFECTS:
            raise ValueError("capability must declare its effect")
    relations=data.get("relations",[])
    if not isinstance(relations,list): raise ValueError("relations must be an array")
    for relation in relations:
        keys(relation, {"from","to","kind"}, "relation")
        if relation.get("from") not in members or relation.get("to") not in members:
            raise ValueError("relation references an unknown member")
        if relation["from"] == relation["to"] or not isinstance(relation.get("kind"),str) or not relation["kind"]:
            raise ValueError("relation must describe two distinct repositories")
    workflows=data.get("workflows",{})
    if not isinstance(workflows,dict): raise ValueError("workflows must be a table")
    for name,spec in workflows.items():
        identifier(name)
        keys(spec, {"steps"}, f"workflow {name}")
        steps=spec.get("steps")
        if not isinstance(steps,list) or not steps or not all(isinstance(x,str) and x in capabilities for x in steps):
            raise ValueError("workflow steps must reference declared capabilities")
    worktree=data.get("worktree",{})
    keys(worktree, {"shared_links", "base_ref", "runtime"}, "worktree")
    runtime = worktree.get("runtime", {})
    keys(runtime, {"status", "destroy", "recover", "bind"}, "worktree runtime")
    if runtime and not {'status', 'destroy'} <= set(runtime):
        raise ValueError("runtime requires status and destroy capabilities")
    for action, name in runtime.items():
        identifier(name)
        if name not in capabilities or capabilities[name].get("cwd", ".") != ".":
            raise ValueError("runtime must reference a root capability")
        if capabilities[name]["effect"] != ("check" if action == "status" else "service"):
            raise ValueError("runtime capability effect mismatch")
    if runtime and len({capabilities[name]["member"] for name in runtime.values()}) != 1:
        raise ValueError("runtime capabilities must belong to one member")
    if "base_ref" in worktree:
        base = worktree["base_ref"]
        if not isinstance(base, str) or not base or base.startswith("-") or any(c.isspace() for c in base):
            raise ValueError("invalid worktree base_ref")
    links=worktree.get("shared_links",[])
    if not isinstance(links,list): raise ValueError("shared_links must be an array")
    seen=set()
    for link in links:
        if not isinstance(link,list) or len(link)!=2: raise ValueError("invalid shared link")
        for value in link: relative(value)
        if link[1] in seen: raise ValueError("duplicate shared-link target")
        seen.add(link[1])
    reporting=data.get("reporting",{})
    keys(reporting, {"enabled"}, "reporting")
    if "enabled" in reporting and type(reporting["enabled"]) is not bool:
        raise ValueError("reporting.enabled must be a boolean")
    return data

def _manifest(adapter):
    return Path(adapter)/"workspace.toml", validate_manifest(adapter)

def head(path):
    result=subprocess.run(["git","-C",str(path),"rev-parse","--short","HEAD"],
                          text=True,capture_output=True)
    return result.stdout.strip() if result.returncode==0 else "(unborn)"

def repo_identity(value):
    value=value.rstrip("/").removesuffix(".git")
    if "://" in value:
        from urllib.parse import urlsplit
        url=urlsplit(value)
        return f"{url.hostname}{url.path}".lower()
    if "@" in value and ":" in value:
        host,path=value.split("@",1)[1].split(":",1)
        # Git's scp-style remotes often use a local SSH Host alias while the
        # adapter records the server's canonical address.
        try:
            ssh_config=subprocess.run(
                ["ssh", "-G", host], capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            ssh_config=None
        if ssh_config and ssh_config.returncode==0:
            for line in ssh_config.stdout.splitlines():
                key, _, resolved=line.partition(" ")
                if key.lower()=="hostname" and resolved.strip():
                    host=resolved.strip()
                    break
        return f"{host}/{path}".lower()
    return value.lower()

@dataclass(frozen=True)
class Member:
    workspace: str
    name: str
    role: str
    path: Path

@dataclass(frozen=True)
class Workspace:
    name: str
    adapter: Path
    data: dict
    members: dict[str, Member]
    default_member: str | None
    policy: dict = None
    @property
    def manifest(self): return self.adapter/"workspace.toml"
    @property
    def marker_prefix(self): return self.data["workspace"].get("marker_prefix",self.name)
    @property
    def shared_links(self): return self.data.get("worktree",{}).get("shared_links",[])
    @property
    def default_base_branch(self): return self.data["workspace"].get("default_base_branch")
    @property
    def reporting_enabled(self): return self.data.get("reporting", {}).get("enabled", True)

def hosting_context(member, spec):
    from hosting import configuration, Blocked
    try:
        value = configuration(member.path, settings=spec.get('hosting', {}))
        context = {k: value[k] for k in ('provider', 'host', 'repository', 'api_url')}
        context.update({k: value[k] for k in ('merge_method', 'merge_queue') if k in value})
        return context
    except (Blocked, ValueError) as error:
        return {'status': 'unresolved', 'reason': str(error)}


def instruction_context(ws):
    readme = contained(ws.adapter, "README.md")
    return {
        "adapter_guidance": {"path": str(readme), "exists": readme.is_file()},
        "reporting": {"enabled": ws.reporting_enabled},
        "rule": ("Before starting work, read the file at adapter_guidance.path when "
                 "adapter_guidance.exists is true for entrypoints and policy references. "
                 "For delivery, CI waiting, monitoring and handoff, apply current user instructions, "
                 "then the selected repository's rules and the authorities it names, then adapter "
                 "supplements, then harness defaults. Resolve conflicts in that order and follow "
                 "the project's role assignments through its required completion and cleanup. "
                 "Before editing, read applicable repository AGENTS.md files including nested "
                 "instructions. During product tasks, do not read harness maintenance, "
                 "architecture, roadmap, or evaluation docs (README.md, docs/skills.md, "
                 "docs/maintainers/*). Mapping does not grant "
                 "publication or deployment authority.")
    }

def local_config(config_path=None, *, allow_empty=False):
    path=Path(config_path or os.environ.get("GEWUYOU_TARGETS_FILE", LOCAL_CONFIG)).expanduser().resolve()
    data=read_toml(path)
    keys(data, {"default_workspace","workspaces"}, "local targets")
    workspaces = data.get("workspaces")
    if allow_empty:
        if workspaces is None:
            data["workspaces"] = {}
        elif not isinstance(workspaces, dict):
            raise ValueError("local targets must define workspaces")
    elif not isinstance(workspaces,dict) or not workspaces:
        raise ValueError("local targets must define workspaces")
    return path,data

def load_workspace(name=None, config_path=None):
    config_path,data=local_config(config_path)
    selected=name or os.environ.get("GEWUYOU_WORKSPACE") or data.get("default_workspace")
    if selected is None:
        raise ValueError("no workspace selected; pass a workspace name, set GEWUYOU_WORKSPACE, or set default_workspace")
    identifier(selected)
    raw=data["workspaces"].get(selected)
    keys(raw, {"adapter","members","default_member","worktree"}, "workspace mapping")
    policy=raw.get('worktree',{})
    keys(policy, {'max_slots','runtime_checkout'}, 'local worktree policy')
    if type(policy.get('max_slots',8)) is not int or not 1 <= policy.get('max_slots',8) <= 99:
        raise ValueError('worktree.max_slots must be an integer between 1 and 99')
    if 'runtime_checkout' in policy and not isinstance(policy['runtime_checkout'],str):
        raise ValueError('worktree.runtime_checkout must be a local checkout path')
    def local_path(value):
        if not isinstance(value,str) or not value: raise ValueError("a local path is required")
        path=Path(value).expanduser()
        return (path if path.is_absolute() else config_path.parent/path).resolve(strict=True)
    adapter=local_path(raw.get("adapter"))
    manifest=validate_manifest(adapter)
    if manifest["workspace"]["id"]!=selected:
        raise ValueError("adapter id does not match selected workspace")
    mapped=raw.get("members")
    if not isinstance(mapped,dict) or set(mapped)!=set(manifest["members"]):
        raise ValueError("local member mapping must exactly match declared repositories")
    members={}
    roots=set()
    for name,spec in manifest["members"].items():
        keys(mapped[name], {"path", "hosting"}, "local member")
        local_hosting = mapped[name].get('hosting', {})
        validate_hosting(local_hosting, local=True)
        declared = spec.get('hosting', {})
        if declared.get('provider') and local_hosting.get('provider', declared['provider']) != declared['provider']:
            raise ValueError('local hosting provider conflicts with adapter')
        if declared or local_hosting:
            spec['hosting'] = {**declared, **local_hosting}
        root=resolve_project(local_path(mapped[name].get("path")))
        if root==adapter or root in adapter.parents or adapter in root.parents:
            raise ValueError("member overlaps adapter")
        if root in roots: raise ValueError("declare a Git repository once; use capabilities for its components")
        roots.add(root)
        for required in spec.get("required_files",[]):
            if not contained(root,required).is_file(): raise ValueError(f"{name}: missing required file {required}")
        if spec.get("repository"):
            remote=subprocess.run(["git","-C",str(root),"remote","get-url","origin"],capture_output=True,text=True)
            if remote.returncode or repo_identity(remote.stdout.strip())!=repo_identity(spec["repository"]):
                raise ValueError(f"{name}: repository identity mismatch")
        members[name]=Member(selected,name,spec["role"],root)
    default=raw.get("default_member") or manifest["workspace"].get("default_member")
    if default is not None and default not in members: raise ValueError("unknown default member")
    if default is None and len(members)==1: default=next(iter(members))
    return Workspace(selected,adapter,manifest,members,default,policy)

def member_for(workspace, name=None):
    selected=name or os.environ.get("GEWUYOU_MEMBER") or workspace.default_member
    if selected not in workspace.members:
        raise ValueError("select an explicit, declared member")
    return workspace.members[selected]


def select_checkout(workspace, member_name, checkout):
    """Select a registered checkout without rewriting shared machine bindings."""
    member = member_for(workspace, member_name)
    target = resolve_project(checkout)
    def git(path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()
    common = lambda path: Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    registered = {Path(line[9:]).resolve() for line in git(member.path, "worktree", "list", "--porcelain").splitlines()
                  if line.startswith("worktree ")}
    if common(target) != common(member.path) or target not in registered:
        raise ValueError("checkout must be a registered worktree of the selected member")
    spec = workspace.data["members"][member.name]
    for required in ["AGENTS.md", *spec.get("required_files", [])]:
        if not contained(target, required).is_file():
            raise ValueError(f"selected checkout is missing {required}")
    if spec.get("repository") and repo_identity(git(target, "remote", "get-url", "origin")) != repo_identity(spec["repository"]):
        raise ValueError("selected checkout repository identity mismatch")
    return replace(workspace, members={**workspace.members, member.name: replace(member, path=target)})
