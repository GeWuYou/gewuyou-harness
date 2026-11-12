"""Vendor adapter projection, drift detection, local setup and session hook output."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

import agent_adapters

SKILL = '---\nname: {name}\ndescription: {description}\n---\n\n# Body stays canonical\n'


class AdapterFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.skill('gewuyou-explicit', 'Advanced protocol, use only when selected.', explicit=True)
        self.skill('gewuyou-daily', 'Prepare commits; preparation alone does not commit.')

    def skill(self, name, description, explicit=False):
        package = self.root / '.agents/skills' / name
        (package / 'agents').mkdir(parents=True, exist_ok=True)
        (package / 'SKILL.md').write_text(SKILL.format(name=name, description=description), encoding='utf-8')
        policy = '\npolicy:\n  allow_implicit_invocation: false\n' if explicit else ''
        (package / 'agents/openai.yaml').write_text('interface:\n  display_name: "Gewuyou · x"\n' + policy,
                                                   encoding='utf-8')

    def stub(self, name):
        return self.root / '.claude/skills' / name / 'SKILL.md'


class ProjectionTests(AdapterFixture):
    def test_claude_stub_keeps_discovery_metadata_and_points_to_canonical_body(self):
        agent_adapters.sync(self.root, ['claude'])
        text = self.stub('gewuyou-daily').read_text(encoding='utf-8')
        front = yaml.safe_load(text.split('---\n')[1])
        self.assertEqual(front, {'name': 'gewuyou-daily',
                                 'description': 'Prepare commits; preparation alone does not commit.'})
        self.assertIn('../../../.agents/skills/gewuyou-daily/SKILL.md', text)
        self.assertNotIn('Body stays canonical', text)
        target = (self.stub('gewuyou-daily').parent / '../../../.agents/skills/gewuyou-daily/SKILL.md').resolve()
        self.assertTrue(target.is_file())

    def test_explicit_only_policy_disables_model_invocation(self):
        agent_adapters.sync(self.root, ['claude'])
        explicit = yaml.safe_load(self.stub('gewuyou-explicit').read_text(encoding='utf-8').split('---\n')[1])
        daily = yaml.safe_load(self.stub('gewuyou-daily').read_text(encoding='utf-8').split('---\n')[1])
        self.assertIs(explicit['disable-model-invocation'], True)
        self.assertNotIn('disable-model-invocation', daily)

    def test_generated_files_use_lf(self):
        agent_adapters.sync(self.root, ['claude'])
        self.assertNotIn(b'\r\n', self.stub('gewuyou-daily').read_bytes())

    def test_drift_is_reported_and_sync_repairs_only_generated_files(self):
        self.assertEqual(len(agent_adapters.check(self.root)), 2)
        agent_adapters.sync(self.root, ['claude'])
        self.assertEqual(agent_adapters.check(self.root), [])
        self.skill('gewuyou-daily', 'Changed trigger description.')
        user_owned = self.stub('personal-note')
        user_owned.parent.mkdir(parents=True)
        user_owned.write_text('---\nname: personal-note\ndescription: mine\n---\n', encoding='utf-8')
        orphan = self.stub('gewuyou-removed')
        orphan.parent.mkdir(parents=True)
        orphan.write_text(f'<!-- {agent_adapters.GENERATED} -->\n', encoding='utf-8')
        findings = agent_adapters.check(self.root)
        self.assertTrue(any('gewuyou-daily/SKILL.md: stale' in f for f in findings), findings)
        self.assertTrue(any('gewuyou-removed/SKILL.md: orphan' in f for f in findings), findings)
        self.assertFalse(any('personal-note' in f for f in findings), findings)
        agent_adapters.sync(self.root, ['claude'])
        self.assertEqual(agent_adapters.check(self.root), [])
        self.assertFalse(orphan.parent.exists())
        self.assertTrue(user_owned.is_file())

    def test_repository_adapter_output_is_current(self):
        self.assertEqual(agent_adapters.check(agent_adapters.ROOT), [])


class SetupTests(AdapterFixture):
    def test_setup_merges_managed_keys_and_is_idempotent(self):
        settings = self.root / '.claude/settings.local.json'
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({'model': 'keep', 'permissions': {'allow': ['Bash(ls)'],
                                        'additionalDirectories': ['/kept']},
                                        'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'mine'}]}]}}),
                            encoding='utf-8')
        with patch.object(agent_adapters, 'local_directories', return_value=['/member']):
            agent_adapters.setup(self.root, 'claude')
            agent_adapters.setup(self.root, 'claude')
        data = json.loads(settings.read_text(encoding='utf-8'))
        self.assertEqual(data['model'], 'keep')
        self.assertEqual(data['permissions']['allow'], ['Bash(ls)'])
        self.assertEqual(data['permissions']['additionalDirectories'], ['/kept', '/member'])
        commands = [hook['command'] for entry in data['hooks']['SessionStart'] for hook in entry['hooks']]
        self.assertEqual(commands[0], 'mine')
        self.assertEqual(sum('agent_adapters.py' in c and 'hook session-start' in c for c in commands), 1)

    def test_dry_run_writes_nothing(self):
        agent_adapters.setup(self.root, 'claude', dry_run=True)
        self.assertFalse((self.root / '.claude/settings.local.json').exists())

    def test_local_directories_are_existing_mapped_checkouts(self):
        member = self.root / 'member'
        member.mkdir()
        config = self.root / 'targets.toml'
        config.write_text('[workspaces.one]\nadapter = "missing-adapter"\n[workspaces.one.members.app]\npath = "member"\n',
                          encoding='utf-8')
        with patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(config)}):
            self.assertEqual(agent_adapters.local_directories(), [member.resolve().as_posix()])


class HookTests(unittest.TestCase):
    def test_session_start_hook_returns_bounded_context_json(self):
        result = subprocess.run([sys.executable, str(agent_adapters.ROOT / 'scripts/agent_adapters.py'),
                                 'hook', 'session-start'], input=json.dumps({'session_id': 's-1', 'source': 'compact'}),
                                capture_output=True, encoding='utf-8', timeout=120,
                                env={**os.environ, 'GEWUYOU_TARGETS_FILE': str(Path(tempfile.gettempdir()) / 'absent.toml')})
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], 'SessionStart')
        self.assertIn('session_id: s-1 (source: compact)', output['additionalContext'])
        self.assertIn('workspace context unavailable', output['additionalContext'])
        self.assertLess(len(output['additionalContext']), 8000)


if __name__ == '__main__':
    unittest.main()
