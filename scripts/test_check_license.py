#!/usr/bin/env python3
"""Unit tests for scripts/check_license.py."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_license


class CheckLicenseTests(unittest.TestCase):
    def _make_repo(self, license_text: str, *, notice: str | None = None, pkg: dict | None = None) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'LICENSE').write_text(license_text, encoding='utf-8', newline='\n')
        if notice is not None:
            (root / 'NOTICE').write_text(notice, encoding='utf-8', newline='\n')
        if pkg is not None:
            (root / 'package.json').write_text(json.dumps(pkg), encoding='utf-8')
        return root

    def test_exact_apache_with_notice_passes(self) -> None:
        root = self._make_repo(
            check_license.load_canonical('Apache-2.0'),
            notice='Demo\nCopyright 2026 GeWuYou\n',
            pkg={'name': 'demo', 'license': 'Apache-2.0'},
        )
        res = check_license.check_repo(root, expected='Apache-2.0', require_notice=True, require_manifest_license=True)
        self.assertTrue(res['ok'], res['errors'])
        self.assertEqual(res['checks'][0]['dice'], 1.0)

    def test_exact_mit_passes(self) -> None:
        mit = check_license.load_canonical('MIT').replace('[year] [fullname]', '2026 GeWuYou')
        root = self._make_repo(mit, pkg={'name': 'demo', 'license': 'MIT'})
        res = check_license.check_repo(root, expected='MIT', require_manifest_license=True)
        self.assertTrue(res['ok'], res['errors'])

    def test_exact_agpl_passes(self) -> None:
        agpl = check_license.load_canonical('AGPL-3.0-only')
        root = self._make_repo(agpl, pkg={'name': 'demo', 'license': 'AGPL-3.0-only'})
        res = check_license.check_repo(root, expected='AGPL-3.0-only', require_manifest_license=True)
        self.assertTrue(res['ok'], res['errors'])

    def test_rejects_gkit_style_section_9_corruption(self) -> None:
        corrupted = check_license.load_canonical('Apache-2.0').replace(
            'You may choose to offer,\n      and charge a fee for, acceptance of support, warranty, indemnity,',
            'You may accept assistance from any obligations consistent with the License,',
        )
        root = self._make_repo(corrupted)
        res = check_license.check_repo(root, expected='Apache-2.0')
        self.assertFalse(res['ok'])
        self.assertTrue(any('deviates from canonical' in e for e in res['errors']))

    def test_rejects_subtle_section_1_drift(self) -> None:
        drifted = check_license.load_canonical('Apache-2.0').replace(
            'submitted to Licensor for inclusion',
            'submitted to the Licensor for inclusion',
        )
        root = self._make_repo(drifted)
        res = check_license.check_repo(root, expected='Apache-2.0')
        self.assertFalse(res['ok'])

    def test_rejects_truncated_mit_disclaimer(self) -> None:
        mit = check_license.load_canonical('MIT').replace('[year] [fullname]', '2026 GeWuYou')
        truncated = mit.split('THE SOFTWARE IS PROVIDED')[0] + 'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.\n'
        root = self._make_repo(truncated)
        res = check_license.check_repo(root, expected='MIT')
        self.assertFalse(res['ok'])
        self.assertTrue(any('MIT body deviates' in e for e in res['errors']))

    def test_rejects_stale_or_placeholder_mit_copyright(self) -> None:
        for bad in ('2026 Agent Foundry', '[year] [fullname]'):
            mit = check_license.load_canonical('MIT').replace('[year] [fullname]', bad)
            root = self._make_repo(mit)
            res = check_license.check_repo(root, expected='MIT')
            self.assertFalse(res['ok'])

    def test_extra_license_and_manifest_conflict(self) -> None:
        mit = check_license.load_canonical('MIT').replace('[year] [fullname]', '2026 GeWuYou')
        root = self._make_repo(mit, pkg={'name': 'demo', 'license': 'Apache-2.0'})
        (root / 'template').mkdir()
        (root / 'template' / 'LICENSE').write_text('MIT License\n\nCopyright (c) 2026 GeWuYou\n\nTHE SOFTWARE IS PROVIDED "AS IS".\n', encoding='utf-8')
        res = check_license.check_repo(root, expected='MIT', extra_licenses=[('template/LICENSE', 'MIT')])
        self.assertFalse(res['ok'])
        self.assertTrue(any('package.json' in e for e in res['errors']))
        self.assertTrue(any('template/LICENSE' in e for e in res['errors']))

    def test_notice_validation(self) -> None:
        root = self._make_repo(check_license.load_canonical('Apache-2.0'))
        self.assertFalse(check_license.check_repo(root, expected='Apache-2.0', require_notice=True)['ok'])
        (root / 'NOTICE').write_text('Copyright [yyyy] [name of copyright owner]\n', encoding='utf-8')
        self.assertFalse(check_license.check_repo(root, expected='Apache-2.0', require_notice=True)['ok'])


if __name__ == '__main__':
    unittest.main()
