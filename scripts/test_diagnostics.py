import json
import unittest
from unittest.mock import patch
import test_adapter_runtime as fixtures


class DiagnosticTests(unittest.TestCase):
    setUp = fixtures.AdapterRuntimeTests.setUp
    cli = fixtures.AdapterRuntimeTests.cli
    def test_doctor_does_not_execute_capabilities(self):
        result = self.cli('workspace', 'doctor')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['status'], 'ready')
        self.assertTrue(any(f['code'] == 'RUNTIME_NOT_PROBED' for f in data['findings']))
        self.assertFalse((self.repos['alpha'] / 'ran').exists())

    def test_doctor_reports_missing_tool(self):
        path = self.adapter / 'workspace.toml'
        path.write_text(self.manifest.replace('"python3"', '"certainly-missing-harness-tool"'))
        result = self.cli('workspace', 'doctor')
        self.assertEqual(result.returncode, 2)
        self.assertIn('EXECUTABLE_MISSING', result.stdout)

    def test_invalid_doctor_has_structured_failure(self):
        result = self.cli('workspace', 'doctor', 'not-configured')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['findings'][0]['code'], 'WORKSPACE_INVALID')

    def test_compact_context_preserves_default_output(self):
        compact = json.loads(self.cli('workspace', 'context', '--compact').stdout)
        original = json.loads(self.cli('workspace', 'context').stdout)
        self.assertEqual(len(compact['members']), 1)
        self.assertIn('dirty', compact['members'][0])
        self.assertEqual(len(original['members']), 2)
        self.assertNotIn('dirty', original['members'][0])
