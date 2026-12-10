"""Contract tests for maintained harness navigation and runtime/maintainer boundaries."""
import tempfile
import unittest
from pathlib import Path

from validate_navigation import validate


class NavigationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'docs/maintainers').mkdir(parents=True)
        (self.root / 'AGENTS.md').write_text(
            '# Harness\n\n## Harness self-maintenance\n\nMaintainer notes.\n',
            encoding='utf-8',
        )
        (self.root / 'README.md').write_text('# Readme\n', encoding='utf-8')
        (self.root / 'CLAUDE.md').write_text('@AGENTS.md\n', encoding='utf-8')

    def test_valid_relative_anchors_and_external_links_pass(self):
        (self.root / 'docs' / 'guide.md').write_text('# Guide\n', encoding='utf-8')
        (self.root / 'docs/maintainers/architecture.md').write_text(
            '# Arch\n\n> Maintainer doc.\n', encoding='utf-8'
        )
        (self.root / 'AGENTS.md').write_text(
            '# Harness\n\n[Guide](docs/guide.md#section) and [Site](https://example.invalid)\n\n'
            '## Harness self-maintenance\n\n[Arch](docs/maintainers/architecture.md)\n',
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

    def test_agents_requires_self_maintenance_fence_and_blocks_runtime_and_roadmap_leaks(self):
        (self.root / 'docs/maintainers/architecture.md').write_text('# Arch\n\n> Maintainer.\n', encoding='utf-8')
        (self.root / 'docs/maintainers/roadmap.md').write_text('# Roadmap\n\n> Non-normative.\n', encoding='utf-8')
        (self.root / 'AGENTS.md').write_text('# Harness without fence\n', encoding='utf-8')
        self.assertTrue(any('missing' in f and 'Harness self-maintenance' in f for f in validate(self.root)))

        (self.root / 'AGENTS.md').write_text(
            '# Harness\n\n[Arch](docs/maintainers/architecture.md)\n\n'
            '## Harness self-maintenance\n\n[Roadmap](docs/maintainers/roadmap.md)\n',
            encoding='utf-8',
        )
        findings = validate(self.root)
        self.assertTrue(any('AGENTS.md (runtime section)' in f and 'architecture.md' in f for f in findings), findings)
        self.assertTrue(any('AGENTS.md (self-maintenance section)' in f and 'roadmap.md' in f for f in findings), findings)

    def test_runtime_docs_and_claude_md_cannot_link_to_maintainer_targets(self):
        (self.root / 'docs/maintainers/workflow-evaluation.md').write_text('# Eval\n\n> Maintainer.\n', encoding='utf-8')
        (self.root / 'docs/skills.md').write_text('# Skills\n\n[Eval](maintainers/workflow-evaluation.md)\n', encoding='utf-8')
        (self.root / 'docs/runtime.md').write_text('[Eval](maintainers/workflow-evaluation.md)\n', encoding='utf-8')
        (self.root / 'CLAUDE.md').write_text('[Readme](README.md)\n', encoding='utf-8')
        findings = validate(self.root)
        self.assertTrue(any('docs/runtime.md: runtime doc must not link' in f for f in findings), findings)
        self.assertTrue(any('CLAUDE.md: runtime doc must not link' in f for f in findings), findings)
        self.assertFalse(any('docs/skills.md:' in f for f in findings), findings)

    def test_runtime_skills_cannot_link_maintainer_or_metadata_while_intake_skill_may_link_maintainers_except_roadmap(self):
        (self.root / 'docs/maintainers/skill-authoring.md').write_text('# Authoring\n\n> Maintainer.\n', encoding='utf-8')
        (self.root / 'docs/maintainers/roadmap.md').write_text('# Roadmap\n\n> Non-normative.\n', encoding='utf-8')
        (self.root / 'skill-sources.json').write_text('{}\n', encoding='utf-8')

        normal = self.root / '.agents/skills/gewuyou-demo'
        normal.mkdir(parents=True)
        (normal / 'metadata.json').write_text('{}\n', encoding='utf-8')
        (normal / 'SKILL.md').write_text(
            '[Meta](metadata.json) [Sources](../../../skill-sources.json)\n', encoding='utf-8'
        )

        intake = self.root / '.agents/skills/gewuyou-skill-intake'
        intake.mkdir(parents=True)
        (intake / 'SKILL.md').write_text(
            '[Authoring](../../../docs/maintainers/skill-authoring.md)\n', encoding='utf-8'
        )
        findings = validate(self.root)
        self.assertTrue(any('gewuyou-demo/SKILL.md: runtime skill must not link' in f and 'metadata.json' in f for f in findings), findings)
        self.assertTrue(any('gewuyou-demo/SKILL.md: runtime skill must not link' in f and 'skill-sources.json' in f for f in findings), findings)
        self.assertFalse(any('gewuyou-skill-intake' in f for f in findings), findings)

        (intake / 'SKILL.md').write_text(
            '[Roadmap](../../../docs/maintainers/roadmap.md)\n', encoding='utf-8'
        )
        findings = validate(self.root)
        self.assertTrue(any('gewuyou-skill-intake/SKILL.md: forbidden link to non-normative target' in f for f in findings), findings)

    def test_maintainer_docs_require_scope_banner(self):
        (self.root / 'docs/maintainers/no-banner.md').write_text('# Maintainer Doc\n\nPlain body.\n', encoding='utf-8')
        findings = validate(self.root)
        self.assertTrue(any('docs/maintainers/no-banner.md' in f and 'scope banner' in f for f in findings), findings)


if __name__ == '__main__':
    unittest.main()
