#!/usr/bin/env python3
"""Small workspace bridge: resolve, describe, and call repository-owned entrypoints."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from workspace import (ROOT, head, load_workspace, member_for, local_config, hosting_context,
                       validate_manifest, contained, select_checkout, instruction_context)
from diagnostics import compact_context, diagnose, finding
from pool_markers import RECYCLE_PHASES, recycle_marker
from task_start import StartBlocked, synchronize

def environment(ws, member):
    env={key:value for key,value in os.environ.items() if not key.startswith("GEWUYOU_")}
    env.pop('PREVIEW_TASK_ID', None)
    env.update(GEWUYOU_TARGET_KIND='member', GEWUYOU_WORKSPACE=ws.name, GEWUYOU_MEMBER=member.name,
               GEWUYOU_PROJECT_ROOT=str(member.path), GEWUYOU_ADAPTER_ROOT=str(ws.adapter),
               GEWUYOU_MARKER_PREFIX=ws.marker_prefix,
               GEWUYOU_SHARED_LINKS=json.dumps(ws.shared_links),
               GEWUYOU_DEFAULT_BASE_BRANCH=ws.default_base_branch or "",
               GEWUYOU_POOL_BASE_REF=ws.data.get("worktree",{}).get("base_ref",""),
               GEWUYOU_REPORTING_ENABLED="1" if ws.reporting_enabled else "0")
    env['GEWUYOU_MAX_WORKTREE_SLOTS']=str((ws.policy or {}).get('max_slots',8))
    hosting = ws.data['members'][member.name].get('hosting', {})
    origin = subprocess.run(['git', '-C', str(member.path), 'config', '--get', 'remote.origin.url'],
                            capture_output=True, text=True)
    env['GEWUYOU_HOSTING'] = json.dumps({**hosting, **({'origin': origin.stdout.strip()} if origin.returncode == 0 else {})})
    if (ws.policy or {}).get('runtime_checkout'):
        env['GEWUYOU_RUNTIME_CHECKOUT']=ws.policy['runtime_checkout']
    # Optional CI report capability is an interface, not a hardcoded task runner.
    report=ws.data.get("capabilities",{}).get("ci-report")
    if report and report["member"]==member.name:
        env["GEWUYOU_CI_REPORT_ARGV"]=json.dumps(report["argv"])
    # Optional evidence upload; absent means descriptions keep local images as text notes.
    upload=ws.data.get("capabilities",{}).get("evidence-upload")
    if upload and upload["member"]==member.name:
        env["GEWUYOU_EVIDENCE_UPLOAD"]=json.dumps({"argv":upload["argv"],
                                                   "cwd":str(contained(member.path,upload.get("cwd",".")))})
    runtime = ws.data.get("worktree", {}).get("runtime", {})
    if runtime and ws.data["capabilities"][runtime["status"]]["member"] == member.name:
        env["GEWUYOU_RUNTIME_CAPABILITIES"] = json.dumps({action: ws.data["capabilities"][name]["argv"]
                                                         for action, name in runtime.items()})
    common = subprocess.check_output(['git', '-C', str(member.path), 'rev-parse',
                                     '--path-format=absolute', '--git-common-dir'], text=True).strip()
    leases = Path(common) / f'{ws.marker_prefix}-worktree-manager-leases.json'
    if leases.exists():
        for slot, lease in json.loads(leases.read_text()).get('leases', {}).items():
            if lease.get('checkout') == str(member.path) and lease.get('lease_id'):
                branch = subprocess.check_output(['git', '-C', str(member.path), 'branch', '--show-current'], text=True).strip()
                if branch != lease['branch']:
                    restoring=(lease.get('release_phase') in RECYCLE_PHASES
                               and Path(member.path).name == f'{int(slot):02d}'
                               and branch == recycle_marker(int(slot), lease)
                               and subprocess.check_output(['git','-C',str(member.path),'rev-parse','HEAD'],text=True).strip() == lease.get('recycle_base'))
                    if not restoring:
                        raise ValueError('Worktree lease branch mismatch')
                env['PREVIEW_TASK_ID'] = lease['lease_id']
    return env

def context(ws, selected=None):
    return {
        "workspace": ws.name, "adapter": str(ws.adapter), "manifest": str(ws.manifest),
        "members": [{"name": m.name, "role": m.role, "checkout": str(m.path),
                     "head": head(m.path), "instructions": str(m.path/"AGENTS.md"),
                     "instructions_exist": (m.path/"AGENTS.md").is_file(),
                     "hosting": hosting_context(m, ws.data['members'][m.name])}
                    for m in ws.members.values() if selected is None or m.name==selected],
        "relations": ws.data.get("relations",[]),
        "capabilities": ws.data.get("capabilities",{}),
        "workflows": ws.data.get("workflows",{}),
        **instruction_context(ws)
    }

def execute(ws, member, argv, cwd=".", dry_run=False):
    directory=contained(member.path,cwd)
    if not directory.is_dir(): raise ValueError("command cwd is missing")
    print(f"workspace={ws.name} member={member.name} checkout={member.path} head={head(member.path)}", file=sys.stderr)
    if dry_run:
        print(json.dumps({"cwd":str(directory),"argv":argv}))
        return 0
    env=environment(ws,member)
    from task_state import command_guard, current
    from contextlib import nullcontext
    _, task=current(member.path,namespace=ws.marker_prefix)
    if task and argv[:2] == ['git','commit'] and set(task.get('limits',[])) & {'read-only','implement-only','prepare-only','no-commit'}:
        raise ValueError('Recorded task limits prohibit committing')
    management=any(Path(arg).name in {'worktree_manager.py','merge_pr.py'} for arg in argv)
    with (nullcontext() if management or not task else command_guard(member.path,namespace=ws.marker_prefix)):
        return subprocess.run(argv,cwd=directory,env=env).returncode

def nonempty_identity(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("identity must not be empty")
    return value


def parser():
    root=argparse.ArgumentParser(description=__doc__)
    commands=root.add_subparsers(dest="operation", required=True)
    work=commands.add_parser("workspace").add_subparsers(dest="action",required=True)
    work.add_parser("list")
    for name in ("doctor","context","start"):
        p=work.add_parser(name); p.add_argument("workspace",nargs="?")
        p.add_argument("--member")
        p.add_argument("--checkout", type=Path)
        if name == "context":
            p.add_argument("--compact", action="store_true")
        if name == "start":
            p.add_argument("--harness", action="store_true")
            p.add_argument("--repo-dir", type=Path)
    from workspace_remove import add_arguments as add_remove_arguments
    add_remove_arguments(work)
    from workspace_onboarding import add_arguments as add_onboarding_arguments
    add_onboarding_arguments(work)
    from workspace_bootstrap import (
        add_adapter_arguments,
        add_bootstrap_arguments,
    )
    add_bootstrap_arguments(work)
    add_adapter_arguments(commands)
    from harness_status import add_arguments as add_status_arguments
    add_status_arguments(commands)
    session=commands.add_parser("session").add_subparsers(dest="action",required=True)
    p=session.add_parser("start")
    p.add_argument("--client", required=True, type=nonempty_identity)
    p.add_argument("--session", required=True, type=nonempty_identity)
    p.add_argument("--retry", action="store_true")
    p=commands.add_parser("validate")
    p.add_argument("adapter",type=Path)
    p=commands.add_parser("run")
    p.add_argument("--workspace"); p.add_argument("--member")
    p.add_argument("--checkout", type=Path)
    p.add_argument("--capability"); p.add_argument("--dry-run",action="store_true")
    p.add_argument("command",nargs=argparse.REMAINDER)
    p=commands.add_parser("workflow")
    p.add_argument("name"); p.add_argument("--workspace"); p.add_argument("--dry-run",action="store_true")
    p=commands.add_parser("editor")
    p.add_argument("--workspace")
    from local_space import add_arguments
    add_arguments(commands.add_parser("local", help="task-scoped .local space and its cleanup").add_subparsers(
        dest="action", required=True))
    return root

def main():
    args=parser().parse_args()
    try:
        if args.operation == 'session':
            from session_start import start
            print(json.dumps(start(ROOT, args.client, args.session, retry=args.retry), indent=2))
            return 0
        if args.operation == 'status':
            from harness_status import run as run_status
            return run_status(args)
        if args.operation == 'adapter':
            from workspace_bootstrap import run_adapter_status
            return run_adapter_status(args)
        if args.operation == 'local':
            from local_space import run as run_local
            return run_local(args)
        if args.operation=="validate":
            data=validate_manifest(args.adapter)
            print(f"Valid adapter: {data['workspace']['id']} (schema 1)")
            return 0
        if args.operation=="workspace" and args.action=="list":
            _,data=local_config(allow_empty=True)
            invalid = False
            for name in data["workspaces"]:
                try:
                    print(json.dumps(context(load_workspace(name)),indent=2))
                except (ValueError, OSError, subprocess.CalledProcessError) as error:
                    invalid = True
                    print(json.dumps({
                        "workspace": name,
                        "status": "invalid",
                        "error": str(error),
                        "recovery": f"Inspect or remove with `python3 scripts/harness.py workspace remove {name}`",
                    }, indent=2))
            return 2 if invalid else 0
        if args.operation == "workspace" and args.action == "remove":
            from workspace_remove import run as run_remove
            return run_remove(args)
        if args.operation == "workspace" and args.action == "default":
            from workspace_onboarding import run_default
            return run_default(args)
        if args.operation == "workspace" and args.action == "add":
            from workspace_onboarding import run_add
            return run_add(args)
        if args.operation == "workspace" and args.action == "bootstrap":
            from workspace_bootstrap import run_bootstrap
            return run_bootstrap(args)
        if args.operation == 'workspace' and args.action == 'start' and args.harness:
            if args.workspace or args.member or args.checkout:
                raise ValueError('Self-maintenance start requires --repo-dir without product selections')
            from workspace import resolve_harness_checkout
            report = synchronize(resolve_harness_checkout(args.repo_dir), namespace='harness')
            report['instructions'] = str(Path(report['primary_checkout']) / 'AGENTS.md')
            print(json.dumps(report, indent=2))
            return 0
        if args.operation == 'workspace' and args.action == 'start' and args.repo_dir:
            raise ValueError('--repo-dir requires explicit --harness')
        ws=load_workspace(args.workspace)
        if getattr(args, 'checkout', None):
            selected = getattr(args, 'member', None)
            if getattr(args, 'capability', None):
                cap = ws.data.get('capabilities', {}).get(args.capability)
                if cap is None: raise ValueError('unknown capability')
                selected = cap['member']
            ws = select_checkout(ws, selected, args.checkout)
        if args.operation=="workspace":
            selected=member_for(ws,args.member).name if args.member else None
            if args.action == 'start':
                member = member_for(ws, args.member)
                report = synchronize(member.path, ws.default_base_branch or 'main', ws.marker_prefix)
                baseline = select_checkout(ws, member.name, Path(report['primary_checkout']))
                report.update(workspace=ws.name, member=member.name,
                              context=compact_context(baseline, member.name))
                print(json.dumps(report, indent=2))
                return 0
            if args.action == "doctor":
                report = diagnose(ws, selected)
                print(json.dumps(report, indent=2))
                return 0 if report['status'] == 'ready' else 2
            result = (compact_context(ws, member_for(ws, args.member).name)
                      if args.compact else context(ws, selected))
            from task_state import read as read_tasks
            result['active_tasks']=[{'member':m.name,'slot':slot,
                **{k:lease[k] for k in ('goal','branch','checkout','next_action','hold','limits','release_phase') if k in lease}}
                for m in ws.members.values() if selected is None or m.name==selected
                for slot,lease in read_tasks(m.path,ws.marker_prefix).items()]
            print(json.dumps(result,indent=2))
            return 0
        if args.operation=="editor":
            folder=ROOT/".local"
            folder.mkdir(exist_ok=True)
            output=folder/f"{ws.name}.code-workspace"
            if output.exists(): raise ValueError(f"workspace already exists; preserve local edits: {output}")
            data={"folders":[{"name":m.name,"path":str(m.path)} for m in ws.members.values()]
                            +[{"name":"adapter","path":str(ws.adapter)},{"name":"harness","path":str(ROOT)}],
                  "settings":{"terminal.integrated.cwd":str(member_for(ws).path)}}
            output.write_text(json.dumps(data,indent=2)+"\n")
            print(output)
            return 0
        caps=ws.data.get("capabilities",{})
        if args.operation=="workflow":
            flow=ws.data.get("workflows",{}).get(args.name)
            if flow is None: raise ValueError("unknown workflow")
            # Validate all execution directories before the first side effect.
            for name in flow["steps"]:
                cap=caps[name]
                if not contained(ws.members[cap["member"]].path,cap.get("cwd",".")).is_dir():
                    raise ValueError("workflow cwd is missing")
            for name in flow["steps"]:
                cap=caps[name]
                result=execute(ws,ws.members[cap["member"]],cap["argv"],cap.get("cwd","."),args.dry_run)
                if result: return result
            return 0
        command=args.command[1:] if args.command[:1]==["--"] else args.command
        if args.capability:
            if command or args.member: raise ValueError("capability owns member and argv; do not combine overrides")
            cap=caps.get(args.capability)
            if cap is None: raise ValueError("unknown capability")
            return execute(ws,ws.members[cap["member"]],cap["argv"],cap.get("cwd","."),args.dry_run)
        if not command: raise ValueError("provide --capability or a command after --")
        return execute(ws,member_for(ws,args.member),command,dry_run=args.dry_run)
    except StartBlocked as error:
        print(json.dumps(error.report, indent=2))
        return 2
    except (ValueError,OSError,subprocess.CalledProcessError) as error:
        if args.operation == 'workspace' and args.action == 'doctor':
            print(json.dumps({'schema': 1, 'status': 'blocked', 'findings': [finding(
                'WORKSPACE_INVALID', args.workspace or '(selected workspace)', 'missing', str(error),
                'Repair the local binding or adapter; no alternative checkout was selected.')]}, indent=2))
            return 2
        print(f"harness: {error}",file=sys.stderr)
        return 2

if __name__=="__main__":
    from platform_support import utf8_entry
    utf8_entry()
    raise SystemExit(main())
