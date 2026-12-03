import json
from pathlib import Path
import sys
import tempfile
import unittest

import evidence

UPLOADER = ('import json, pathlib, sys\n'
            'log = pathlib.Path(sys.argv[1])\n'
            'log.write_text(log.read_text() + sys.argv[2] + "\\n" if log.exists() else sys.argv[2] + "\\n")\n'
            'print(json.dumps({"url": "https://files.example/" + pathlib.Path(sys.argv[2]).name}))\n')


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.evidence = self.root / 'tasks' / 'lease' / 'evidence'
        self.evidence.mkdir(parents=True)
        for name in ('page.before.png', 'page.after.png'):
            (self.evidence / name).write_bytes(name.encode())
        self.description = ('| 场景 | 之前 | 之后 |\n| --- | --- | --- |\n'
                            f'| 第 2 页 | ![第 2 页 之前]({(self.evidence / "page.before.png").as_posix()}) '
                            '| <img alt="第 2 页 之后" src="tasks/lease/evidence/page.after.png" width="400"> |\n'
                            '![remote](https://cdn.example/x.png)\n'
                            '```\n![in code](not/a/real/file.png)\n```\n'
                            'Example: `![inline](tasks/lease/evidence/page.after.png)` stays.\n')
        self.log = self.root / 'uploads.log'
        script = self.root / 'upload.py'
        script.write_text(UPLOADER, encoding='utf-8')
        self.upload = {'argv': [sys.executable, str(script), str(self.log)], 'cwd': str(self.root)}

    def test_without_capability_images_become_notes_without_paths(self):
        text, summary = evidence.publish(self.description, self.root)
        self.assertNotIn(str(self.root.as_posix()), text)
        self.assertIn('`![inline](tasks/lease/evidence/page.after.png)` stays', text)
        self.assertEqual(text.count('tasks/lease'), 1)
        self.assertIn('`第 2 页 之前`（本地证据，未发布：page.before.png）', text)
        self.assertIn('`第 2 页 之后`（本地证据，未发布：page.after.png）', text)
        self.assertIn('![remote](https://cdn.example/x.png)', text)
        self.assertIn('![in code](not/a/real/file.png)', text)
        self.assertEqual(summary, {'local_only': ['page.before.png', 'page.after.png']})

    def test_capability_uploads_once_and_reuses_cached_urls(self):
        text, summary = evidence.publish(self.description, self.root, self.upload)
        self.assertIn('![第 2 页 之前](https://files.example/page.before.png)', text)
        self.assertIn('src="https://files.example/page.after.png" width="400"', text)
        self.assertEqual(summary, {'uploaded': ['page.before.png', 'page.after.png']})
        again, summary = evidence.publish(self.description, self.root, self.upload)
        self.assertEqual(again, text)
        self.assertEqual(summary, {'reused': ['page.before.png', 'page.after.png']})
        self.assertEqual(len(self.log.read_text().splitlines()), 2)

    def test_dry_run_plans_without_running_the_capability(self):
        text, summary = evidence.publish(self.description, self.root, self.upload, dry_run=True)
        self.assertEqual(summary, {'planned': ['page.before.png', 'page.after.png']})
        self.assertFalse(self.log.exists())
        self.assertNotIn('evidence/page.before.png', text)

    def test_failures_block_publication(self):
        failing = {'argv': [sys.executable, '-c', 'import sys; sys.exit("denied")'], 'cwd': str(self.root)}
        with self.assertRaisesRegex(evidence.EvidenceError, 'denied'):
            evidence.publish(self.description, self.root, failing)
        no_url = {'argv': [sys.executable, '-c', 'print(\'{"url": "file:///tmp/x"}\')'], 'cwd': str(self.root)}
        with self.assertRaisesRegex(evidence.EvidenceError, 'no http'):
            evidence.publish(self.description, self.root, no_url)
        with self.assertRaisesRegex(evidence.EvidenceError, 'missing: gone.png'):
            evidence.publish('![x](gone.png)', self.root)

    def test_capability_environment_is_validated(self):
        self.assertIsNone(evidence.capability({}))
        value = {'argv': ['upload'], 'cwd': '/repo'}
        self.assertEqual(evidence.capability({evidence.ENVIRONMENT: json.dumps(value)}), value)
        for bad in ('not json', '{"argv": []}', '{"argv": ["x"]}'):
            with self.assertRaises(evidence.EvidenceError):
                evidence.capability({evidence.ENVIRONMENT: bad})


if __name__ == '__main__':
    unittest.main()
