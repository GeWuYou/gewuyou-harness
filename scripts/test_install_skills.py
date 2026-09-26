import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import install_skills as installer

class InstallTests(unittest.TestCase):
    def test_reinstall_and_protect_local_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'harness'
            skill = root / 'skills/gewuyou-example'
            skill.mkdir(parents=True)
            (skill / 'SKILL.md').write_text('one')
            target = Path(temp) / 'user'
            with patch.object(installer, 'ROOT', root):
                installer.install(target, True)
                (skill / 'SKILL.md').write_text('two')
                installer.install(target, True)
                self.assertEqual((target / skill.name / 'SKILL.md').read_text(), 'two')
                (target / skill.name / 'SKILL.md').write_text('user edit')
                with self.assertRaises(ValueError): installer.install(target, True)
                self.assertEqual((target / skill.name / 'SKILL.md').read_text(), 'user edit')

    def test_unowned_directory_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'skills/gewuyou-example').mkdir(parents=True)
            target = root / 'user'
            (target / 'gewuyou-example').mkdir(parents=True)
            with patch.object(installer, 'ROOT', root):
                with self.assertRaises(ValueError): installer.install(target, True)
