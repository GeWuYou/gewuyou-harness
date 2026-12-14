import json
import sys

import test_adapter_runtime as fixtures


class DiagnosticTests(fixtures.AdapterFixture):
    def test_doctor_does_not_execute_capabilities(self):
        result = self.cli('workspace', 'doctor')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['status'], 'ready')
        self.assertTrue(any(f['code'] == 'RUNTIME_NOT_PROBED' for f in data['findings']))
        interpreter = [f for f in data['findings'] if f['code'] == 'HARNESS_PYTHON']
        self.assertEqual(len(interpreter), 1)
        self.assertIn(interpreter[0]['status'], {'ok', 'unavailable'})
        self.assertFalse((self.repos['alpha'] / 'ran').exists())

    def test_claude_setup_finding_reports_absent_stale_and_current(self):
        from unittest.mock import patch
        import diagnostics
        import agent_adapters
        root = self.root / 'claude-root'
        self.assertEqual(diagnostics.claude_setup_finding(root)['code'], 'CLAUDE_SETUP_ABSENT')
        (root / '.claude').mkdir(parents=True)
        (root / '.claude/settings.local.json').write_text('{}', encoding='utf-8')
        stale = diagnostics.claude_setup_finding(root)
        self.assertEqual((stale['code'], stale['status']), ('CLAUDE_SETUP_STALE', 'stale'))
        with patch.object(agent_adapters, 'local_directories', return_value=[]):
            agent_adapters.setup(root, 'claude')
            self.assertEqual(diagnostics.claude_setup_finding(root)['code'], 'CLAUDE_SETUP_CURRENT')

    def test_doctor_reports_missing_tool(self):
        path = self.adapter / 'workspace.toml'
        path.write_text(self.manifest.replace(json.dumps(sys.executable), '"certainly-missing-harness-tool"'))
        result = self.run_main('workspace', 'doctor')
        self.assertEqual(result.returncode, 2)
        self.assertIn('EXECUTABLE_MISSING', result.stdout)

    def test_invalid_doctor_has_structured_failure(self):
        result = self.run_main('workspace', 'doctor', 'not-configured')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['findings'][0]['code'], 'WORKSPACE_INVALID')

    def test_context_exposes_policy_sources_without_resolving_or_executing_them(self):
        readme = self.adapter / 'README.md'
        instructions = self.repos['alpha'] / 'AGENTS.md'
        policy = self.repos['alpha'] / 'delivery.md'
        instructions.write_text('Delivery follows delivery.md.', encoding='utf-8')
        scenarios = (
            ('Track CI through merge and cleanup.', 'Return after auto-merge setup.'),
            ('Hand off after setup and retain task resources.', 'Track until merged.'),
            ('Workers hand off. The coordinator monitors through cleanup.', 'No monitors.'),
        )
        for project_policy, adapter_policy in scenarios:
            policy.write_text(project_policy, encoding='utf-8')
            readme.write_text(adapter_policy, encoding='utf-8')
            for flags in ((), ('--compact',)):
                with self.subTest(project_policy=project_policy, flags=flags):
                    result = self.run_main('workspace', 'context', *flags)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads(result.stdout)
                    self.assertEqual(data['adapter_guidance'], {'path': str(readme), 'exists': True})
                    self.assertIn('docs/maintainers/*', data['rule'])
                    member = next(m for m in data['members'] if m['name'] == 'alpha')
                    self.assertEqual(member['instructions'], str(instructions))
                    self.assertEqual(instructions.read_text(encoding='utf-8'), 'Delivery follows delivery.md.')
                    self.assertEqual(policy.read_text(encoding='utf-8'), project_policy)
                    self.assertEqual(readme.read_text(encoding='utf-8'), adapter_policy)
                    self.assertNotIn(project_policy, result.stdout)
                    self.assertNotIn(adapter_policy, result.stdout)
                    self.assertFalse((self.repos['alpha'] / 'ran').exists())

    def test_context_reports_missing_optional_readme_without_breaking_schema_one(self):
        for flags in ((), ('--compact',)):
            with self.subTest(flags=flags):
                result = self.run_main('workspace', 'context', *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['adapter_guidance'],
                                 {'path': str(self.adapter / 'README.md'), 'exists': False})

    def test_context_rejects_adapter_readme_symlink_outside_adapter(self):
        outside = self.adapter.parent / 'outside-readme.md'
        outside.write_text('Foreign guidance')
        (self.adapter / 'README.md').symlink_to(outside)
        result = self.run_main('workspace', 'context')
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('Foreign guidance', result.stdout)
        self.assertIn('escapes', result.stderr)

    def test_compact_context_preserves_default_output(self):
        compact = json.loads(self.run_main('workspace', 'context', '--compact').stdout)
        original = json.loads(self.run_main('workspace', 'context').stdout)
        self.assertEqual(len(compact['members']), 1)
        self.assertIn('dirty', compact['members'][0])
        self.assertEqual(len(original['members']), 2)
        self.assertNotIn('dirty', original['members'][0])

    def test_doctor_emits_nonblocking_local_space_warning_when_over_threshold(self):
        import os
        from unittest.mock import patch
        local_dir = self.root / 'local-space'
        (local_dir / 'junk').mkdir(parents=True)
        (local_dir / 'junk/blob.bin').write_bytes(b'x' * 4096)
        with patch.dict(os.environ, {'GEWUYOU_LOCAL_DIR': str(local_dir), 'GEWUYOU_LOCAL_WARN_BYTES': '1024'}):
            result = self.run_main('workspace', 'doctor')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['status'], 'ready')
        space = [f for f in data['findings'] if f['code'] == 'LOCAL_SPACE_HIGH']
        self.assertEqual(len(space), 1)
        self.assertEqual(space[0]['status'], 'warn')

        with patch.dict(os.environ, {'GEWUYOU_LOCAL_DIR': str(local_dir), 'GEWUYOU_LOCAL_WARN_BYTES': '99999999'}):
            clean = json.loads(self.run_main('workspace', 'doctor').stdout)
        self.assertFalse(any(f['code'] == 'LOCAL_SPACE_HIGH' for f in clean['findings']))

    def test_context_reports_default_and_disabled_reporting(self):
        for flags in ((), ('--compact',)):
            with self.subTest(state='default', flags=flags):
                result = self.run_main('workspace', 'context', *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['reporting'], {'enabled': True})
        manifest = self.adapter / 'workspace.toml'
        manifest.write_text(manifest.read_text(encoding='utf-8') + '\n[reporting]\nenabled = false\n', encoding='utf-8')
        for flags in ((), ('--compact',)):
            with self.subTest(state='disabled', flags=flags):
                result = self.run_main('workspace', 'context', *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['reporting'], {'enabled': False})
