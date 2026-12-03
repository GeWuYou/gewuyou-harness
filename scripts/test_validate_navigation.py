"""Contract tests for maintained harness navigation link validation."""
import tempfile
import unittest
from pathlib import Path

from validate_navigation import validate


class NavigationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'docs').mkdir()
        for name in ('AGENTS.md', 'README.md', 'ARCHITECTURE.md', 'ADAPTERS.md'):
            (self.root / name).write_text('# Doc\n', encoding='utf-8')

    def test_valid_relative_anchors_and_external_links_pass(self):
        (self.root / 'docs' / 'guide.md').write_text('# Guide\n', encoding='utf-8')
        (self.root / 'AGENTS.md').write_text(
            '[Guide](docs/guide.md#section) and [Site](https://example.invalid)\n',
            encoding='utf-8',
        )
        self.assertEqual(validate(self.root), [])

    def test_broken_links_in_root_and_nested_docs_are_reported(self):
        (self.root / 'README.md').write_text('[Missing](docs/absent.md#top)\n', encoding='utf-8')
        (self.root / 'docs' / 'nested.md').write_text('[Gone](../gone.md)\n', encoding='utf-8')
        findings = validate(self.root)
        self.assertTrue(any('README.md: broken link docs/absent.md' in f for f in findings), findings)
        self.assertTrue(any('docs/nested.md: broken link ../gone.md' in f for f in findings), findings)

    def test_links_inside_fenced_examples_are_not_navigation(self):
        (self.root / 'docs' / 'guide.md').write_text(
            '```markdown\n![Before](shot.before.png)\n```\n[Gone](absent.md)\n', encoding='utf-8')
        self.assertEqual([f for f in validate(self.root) if 'guide.md' in f],
                         ['docs/guide.md: broken link absent.md; repair the link or restore its authority.'])


if __name__ == '__main__':
    unittest.main()
