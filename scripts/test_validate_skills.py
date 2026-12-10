"""Exercise discovery failures when skills are added, renamed or misconfigured."""
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from validate_skills import validate


class SkillDiscoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.guide = self.root / 'docs/skills.md'
        self.guide.parent.mkdir()
        self.guide.write_text('# Tasks\n', encoding='utf-8')
        self.package, self.ui = self.add_skill('gewuyou-example')

    def add_skill(self, name, catalog=True):
        package = self.root / '.agents/skills' / name
        (package / 'agents').mkdir(parents=True)
        (package / 'SKILL.md').write_text(
            f'---\nname: {name}\ndescription: Summarize selected evidence.\n---\n\nInstructions.\n',
            encoding='utf-8')
        ui = package / 'agents/openai.yaml'
        self.write_ui({'interface': {
            'display_name': f'Gewuyou · {name}',
            'short_description': '整理当前任务的已有执行证据并列出缺口，供后续审查与交接使用',
            'default_prompt': f'使用 ${name} 整理当前证据。',
        }}, ui)
        if catalog:
            with self.guide.open('a', encoding='utf-8') as stream:
                stream.write(f'[Task](../.agents/skills/{name}/SKILL.md) `${name}`\n')
        return package, ui

    def write_ui(self, data, ui=None):
        (ui or self.ui).write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf-8')

    def assert_finding(self, text):
        findings = validate(self.root)
        self.assertTrue(any(text in finding for finding in findings), findings)
        self.assertTrue(all('docs/maintainers/skill-authoring.md' in finding for finding in findings))

    def test_new_skills_are_discovered_without_a_fixed_inventory(self):
        self.add_skill('gewuyou-another')
        self.assertEqual([], validate(self.root))

    def test_new_skill_requires_ui_and_catalog(self):
        _, ui = self.add_skill('gewuyou-new', catalog=False)
        ui.unlink()
        self.assert_finding('gewuyou-new/agents/openai.yaml: cannot read')
        self.assert_finding('missing skill entry linking to gewuyou-new/SKILL.md')

    def test_rename_requires_prompt_and_catalog_updates(self):
        old = self.package
        renamed = old.with_name('gewuyou-renamed')
        old.rename(renamed)
        entry = renamed / 'SKILL.md'
        entry.write_text(entry.read_text().replace('gewuyou-example', 'gewuyou-renamed'))
        self.assert_finding('exact skill invocation')
        self.assert_finding('broken link')
        self.assert_finding('unknown skill invocation $gewuyou-example')
        self.assert_finding('missing skill entry linking to gewuyou-renamed/SKILL.md')

    def test_prefix_match_is_not_an_exact_invocation(self):
        data = yaml.safe_load(self.ui.read_text())
        data['interface']['default_prompt'] = '$gewuyou-example-old'
        self.write_ui(data)
        self.assert_finding('exact skill invocation')

    def test_removed_skill_is_not_a_valid_catalog_entry(self):
        shutil.rmtree(self.package)
        self.assert_finding('broken link')
        self.assert_finding('unknown skill invocation')

    def test_invalid_ui_shapes_report_paths_instead_of_crashing(self):
        for text in ('interface: [', '[]', 'interface: []', 'interface: {default_prompt: 3}', 'policy: []'):
            with self.subTest(text=text):
                self.ui.write_text(text)
                self.assert_finding('gewuyou-example/agents/openai.yaml:')

    def test_short_description_bounds_and_duplicate_titles(self):
        first = yaml.safe_load(self.ui.read_text())
        for length in (24, 25, 64, 65):
            with self.subTest(length=length):
                first['interface']['short_description'] = '文' * length
                self.write_ui(first)
                self.assertEqual(length in (24, 65), bool(validate(self.root)))
        first['interface']['short_description'] = '文' * 25
        self.write_ui(first)
        _, second_ui = self.add_skill('gewuyou-second')
        second = yaml.safe_load(second_ui.read_text())
        second['interface']['display_name'] = first['interface']['display_name']
        self.write_ui(second, second_ui)
        self.assert_finding('duplicate display_name')

    def test_invocation_policy_accepts_default_or_booleans_and_rejects_other_types(self):
        data = yaml.safe_load(self.ui.read_text())
        self.assertEqual([], validate(self.root))
        for allowed in (True, False):
            with self.subTest(allowed=allowed):
                data['policy'] = {'allow_implicit_invocation': allowed}
                self.write_ui(data)
                self.assertEqual([], validate(self.root))
        for invalid in ('false', 'true', 0, 1, None, []):
            with self.subTest(invalid=invalid):
                data['policy'] = {'allow_implicit_invocation': invalid}
                self.write_ui(data)
                self.assert_finding('must be a boolean')

    def test_missing_frontmatter_or_broken_nested_links_are_reported(self):
        entry = self.package / 'SKILL.md'
        entry.write_text('Instructions without frontmatter.\n')
        self.assert_finding('invalid name/description')
        (self.package / 'references').mkdir()
        (self.package / 'references/more.md').write_text('[Missing](gone.md)\n')
        self.assert_finding('references/more.md: broken link gone.md')


if __name__ == '__main__':
    unittest.main()
