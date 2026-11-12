"""Exercise both diagnosis entrypoints without a network or member policy tool."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.git('init','-q','-b','main')
        self.git('config','user.name','Fixture')
        self.git('config','user.email','fixture@example.invalid')
        (self.repo/'README.md').write_text('fixture', newline='\n')
        self.git('add','README.md')
        self.git('commit','-qm','seed')
        self.sha = self.git('rev-parse','HEAD')
        self.bin = self.root/'bin'
        self.bin.mkdir()
        self.calls = self.root/'calls.jsonl'
        transport = '''#!PYTHON
import json,os,sys
a=sys.argv[1:]
with open(os.environ['FAKE_CALLS'],'a') as f: f.write(json.dumps(a)+'\\n')
if a[0] == 'logins': print(json.dumps([{'name':'fixture','url':'https://git.example'}])); raise SystemExit(0)
if a[0] != 'api': raise SystemExit('unexpected non-API call')
if a[a.index('-X')+1] != 'GET': raise SystemExit('unexpected remote write')
p=a[-1]
if 'page=2' in p: value=[]
elif '/actions/runs/4/jobs' in p: value={'jobs':[{'id':9,'name':'test','conclusion':'failure','steps':[{'name':'test fixture','conclusion':'failure'}]}]}
elif '/actions/runs/4' in p: value={'id':4,'head_sha':os.environ['FAKE_SHA'],'conclusion':'failure','status':'completed'}
elif '/actions/runs' in p: value={'workflow_runs':[{'id':4,'head_sha':os.environ['FAKE_SHA']}]}
else: raise SystemExit('unexpected endpoint')
if 'page=2' in p: value={'jobs':[]} if '/jobs' in p else {'workflow_runs':[]}
print(json.dumps(value))
'''.replace('PYTHON',sys.executable)
        for name in ('gh','tea'):
            path = self.bin/name
            path.write_text(transport)
            path.chmod(0o755)

    def git(self,*args):
        return subprocess.check_output(['git',*args],cwd=self.repo,stderr=subprocess.PIPE,text=True).strip()

    def invoke(self,provider,legacy=False,extra=()):
        host = 'github.com' if provider=='github' else 'git.example'
        if self.git('remote'):
            self.git('remote','remove','origin')
        self.git('remote','add','origin',f'https://{host}/team/app.git')
        skill = 'gewuyou-gitea-pipeline-diagnosis' if legacy else 'gewuyou-pipeline-diagnosis'
        script = ROOT/'.agents/skills'/skill/'scripts/diagnose_pipeline.py'
        env = {**os.environ, 'GEWUYOU_PROJECT_ROOT':str(self.repo), 'GEWUYOU_HOSTING':json.dumps({'provider':provider}),
               'FAKE_CALLS':str(self.calls),'FAKE_SHA':self.sha,'PATH':str(self.bin)+os.pathsep+os.environ['PATH']}
        env.pop('GEWUYOU_CI_REPORT_ARGV',None)
        result = subprocess.run([sys.executable,str(script),'--read-only',*extra],cwd=self.repo,env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        return json.loads(result.stdout)

    @unittest.skipIf(os.name == 'nt', 'fake CLI fixture needs POSIX shebang execution')
    def test_missing_ci_policy_does_not_prevent_remote_diagnosis_on_either_platform(self):
        for provider in ('gitea','github'):
            with self.subTest(provider=provider):
                report=self.invoke(provider)
                self.assertEqual(report['local']['status'],'unavailable')
                self.assertEqual(report['remote']['status'],'ok')
                failure=report['remote']['matching_runs'][0]['failed_jobs'][0]
                self.assertEqual(failure['failed_steps'][0]['name'],'test fixture')
                self.assertEqual(self.git('status','--porcelain'),'')

    @unittest.skipIf(os.name == 'nt', 'fake CLI fixture needs POSIX shebang execution')
    def test_old_entrypoint_forwards_without_a_second_implementation(self):
        report=self.invoke('gitea',legacy=True)
        self.assertEqual(report['remote']['hosting']['provider'],'gitea')

    def test_no_remote_mode_never_invokes_a_platform_tool(self):
        report=self.invoke('github',extra=('--no-remote',))
        self.assertEqual(report['remote']['status'],'skipped')
        self.assertFalse(self.calls.exists())


if __name__=='__main__':
    unittest.main()
