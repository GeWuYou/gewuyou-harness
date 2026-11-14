"""Durable task facts do not grant new authorization."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import task_state
from publication import Blocked
from hosting import Gitea


class TaskStateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        subprocess.run(['git','init','-b','main',str(self.root)],check=True,capture_output=True)
        for key,value in [('user.name','Test'),('user.email','test@example.invalid')]:
            subprocess.run(['git','config',key,value],cwd=self.root,check=True)
        (self.root/'README.md').write_text('source')
        subprocess.run(['git','add','README.md'],cwd=self.root,check=True)
        subprocess.run(['git','commit','-m','initial'],cwd=self.root,check=True,capture_output=True)
        subprocess.run(['git','switch','-c','feature/task'],cwd=self.root,check=True,capture_output=True)
        namespace=patch.dict(os.environ,{'GEWUYOU_MARKER_PREFIX':'test'})
        namespace.start()
        self.addCleanup(namespace.stop)
        self.lease={'branch':'feature/task','checkout':str(self.root),'lease_id':'a'*32,'goal':'test task','limits':[]}
        self.leases={'1':self.lease}
        task_state.write(self.root,self.leases)

    def test_version_one_migrates_with_original_backup(self):
        path=task_state.lease_path(self.root)
        old={'version':1,'leases':self.leases}
        task_state.atomic_json(path,old)
        task_state.write(self.root,task_state.read(self.root))
        self.assertEqual(json.loads(path.with_suffix('.v1-backup.json').read_text()),old)
        self.assertEqual(json.loads(path.read_text())['version'],2)

    def test_binding_idempotence_and_identity(self):
        root=self.root
        class Remote(Gitea):
            config = dict(provider="gitea", host="example.invalid", repository="owner/repo", api_url="https://example.invalid/api/v1", origin="https://example.invalid/owner/repo.git")
            def __init__(self):
                pass
            prefix='/repos/owner/repo'
            repository='owner/repo'
            def request(self,path):
                return {'number':1,'state':'open','html_url':'https://example.invalid/pulls/1',
                        'head':{'sha':task_state.git(root,'rev-parse','HEAD'),'ref':'feature/task','repo':{'full_name':self.repository}},
                        'base':{'ref':'test','repo':{'full_name':self.repository}}}
        api=Remote()
        self.assertEqual(task_state.bind_pr(root,1,'test',api)['status'],'bound')
        task_state.bind_pr(root,1,'test',api)
        with self.assertRaises(Blocked):
            task_state.bind_pr(root,2,'test',api)
        self.assertEqual(task_state.read(root)['1']['pr']['number'],1)

    def test_hold_preserves_merged_proof_and_resources(self):
        self.lease['hold']='required user approval'
        task_state.write(self.root,self.leases)
        result=task_state.automatic_release(self.root,{'status':'merged','head':'source'})
        self.assertEqual(result['task_release']['status'],'held')
        self.assertEqual(task_state.read(self.root)['1']['delivery_proof']['head'],'source')

    def test_receipt_survives_removal_of_active_lease(self):
        path=task_state.receipt(self.root,self.lease,'superseded')
        task_state.write(self.root,{})
        self.assertEqual(json.loads(Path(path).read_text())['outcome'],'superseded')
        self.assertEqual(task_state.read(self.root),{})

    def test_independent_checkout_needs_no_pool_lock_for_pr_binding(self):
        task_state.write(self.root, {})
        with patch.object(task_state, 'locked', side_effect=AssertionError('independent checkout has no lease')):
            self.assertEqual(task_state.bind_pr(self.root, 1, 'main'), {'status': 'not-pooled'})

    def test_automatic_release_passes_explicit_harness_mode_to_both_steps(self):
        with patch.dict(os.environ, {'GEWUYOU_TARGET_KIND': 'harness'}), patch.object(task_state, 'common', return_value=self.root / '.git'), patch.object(
                task_state.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            result = task_state.automatic_release(self.root, {'status': 'merged', 'number': 1, 'base': 'main'})
        self.assertEqual(result['task_release']['status'], 'released')
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertIn('--harness', call.args[0])
        self.assertIn('closeout', run.call_args_list[0].args[0])
        self.assertIn('release', run.call_args_list[1].args[0])

    def test_old_helper_roundtrip_does_not_erase_limits_or_pr_identity(self):
        self.lease.update(limits=['no-merge'],pr={'number':3,'head':'exact-source'})
        legacy={field:str(value) for field,value in self.lease.items()}
        task_state.atomic_json(task_state.lease_path(self.root),{'version':1,'leases':{'1':legacy}})
        restored=task_state.read(self.root)['1']
        self.assertEqual(restored['limits'],['no-merge'])
        self.assertEqual(restored['pr'],{'number':3,'head':'exact-source'})


if __name__=='__main__':
    unittest.main()
