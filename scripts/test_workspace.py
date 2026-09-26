import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import project
import uninstall_user_skills as uninstall

class WorkspaceTests(unittest.TestCase):
    def test_explicit_project_and_harness_rejection(self):
        with self.assertRaises(ValueError): project.resolve_project(None)
        with self.assertRaises(ValueError): project.resolve_project(project.ROOT)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / 'Justfile').touch()
            (root / 'AGENTS.md').touch()
            self.assertEqual(project.resolve_project(root), root.resolve())
            (root / 'Justfile').unlink()
            with self.assertRaises(ValueError): project.resolve_project(root)

    def test_uninstall_protects_local_edits_and_unrelated_skills(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'harness'
            skill = root / '.agents/skills/gewuyou-example'
            skill.mkdir(parents=True)
            target = Path(temp) / 'user'
            dest = target / skill.name
            dest.mkdir(parents=True)
            (dest / 'SKILL.md').write_text('original')
            (target / 'unrelated').mkdir()
            (target / '.gewuyou-harness-source.json').write_text(json.dumps({'posix': str(root)}))
            (target / '.gewuyou-harness-install.json').write_text(json.dumps({skill.name: uninstall.inventory(dest)}))
            with patch.object(uninstall, 'ROOT', root):
                self.assertEqual(uninstall.uninstall(target), 1)
                (dest / 'SKILL.md').write_text('edited')
                with self.assertRaises(ValueError): uninstall.uninstall(target, True)
                self.assertTrue(dest.exists())
                (dest / 'SKILL.md').write_text('original')
                uninstall.uninstall(target, True)
                self.assertFalse(dest.exists())
                self.assertTrue((target / 'unrelated').exists())

    def test_old_owned_link_is_removed_without_touching_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'harness'
            skill = root / '.agents/skills/gewuyou-example'
            skill.mkdir(parents=True)
            target = Path(temp) / 'user'
            target.mkdir()
            dest = target / skill.name
            dest.symlink_to(root / 'skills' / skill.name)
            (target / '.gewuyou-harness-source.json').write_text(json.dumps({'posix': str(root)}))
            with patch.object(uninstall, 'ROOT', root): uninstall.uninstall(target, True)
            self.assertFalse(dest.is_symlink())
            self.assertTrue(skill.exists())
