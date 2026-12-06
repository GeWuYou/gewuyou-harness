"""Source drift must remain distinguishable from missing or invalid evidence."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError

import check_skill_sources as sources

BASE = 'a' * 40
CANDIDATE = 'b' * 40
BLOB = 'c' * 40
CHANGED = 'd' * 40


class SourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'SKILL.md').write_text('local adapted skill\n')
        (self.root / 'LICENSE').write_text('retained license\n')
        data = (self.root / 'LICENSE').read_bytes()
        self.license_blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        self.upstream = {
            'id': 'example', 'repository': 'owner/skills', 'revision': BASE,
            'candidate_ref': 'main', 'relationship': 'conceptual-reference',
            'license': 'MIT', 'license_files': ['LICENSE'],
            'fetched_at': '2026-01-01', 'reviewed_at': '2026-01-01',
            'tracked_patterns': ['skill/*.md', 'LICENSE'],
            'baseline_blobs': {'skill/SKILL.md': BLOB, 'LICENSE': self.license_blob},
            'mappings': [{'local': 'SKILL.md', 'sources': ['skill/SKILL.md']},
                         {'local': 'LICENSE', 'sources': ['LICENSE']}],
        }
        self.manifest = {'schema_version': 1, 'hash_algorithm': 'git-blob-sha1',
                         'upstreams': [self.upstream]}

    def tree(self, blobs, truncated=False):
        return {'truncated': truncated, 'tree': [
            {'path': path, 'type': 'blob', 'sha': sha} for path, sha in blobs.items()]}

    def fetcher(self, candidate_tree=None, baseline_tree=None):
        baseline = self.tree(self.upstream['baseline_blobs'])
        responses = {
            f'https://api.github.com/repos/owner/skills/commits/main': {'sha': CANDIDATE},
            f'https://api.github.com/repos/owner/skills/git/trees/{BASE}?recursive=1':
                baseline if baseline_tree is None else baseline_tree,
            f'https://api.github.com/repos/owner/skills/git/trees/{CANDIDATE}?recursive=1':
                baseline if candidate_tree is None else candidate_tree,
        }
        self.calls = []

        def fetch(url):
            self.calls.append(url)
            return responses[url]
        return fetch

    def test_offline_never_fetches(self):
        def forbidden(_url):
            self.fail('offline validation contacted a source')
        report, code = sources.run(self.root, self.manifest, fetch=forbidden)
        self.assertEqual((report['status'], code), ('baseline-valid', 0))

    def test_candidate_frozen_once_and_unchanged(self):
        report, code = sources.run(self.root, self.manifest, True, self.fetcher())
        self.assertEqual((report['status'], code), ('unchanged', 0))
        self.assertEqual(sum('/commits/' in call for call in self.calls), 1)
        self.assertIn(CANDIDATE, report['upstreams'][0]['compare_url'])

    def test_changes_additions_and_removals_map_to_local(self):
        blobs = {'skill/SKILL.md': CHANGED, 'skill/extra.md': BLOB}
        report, code = sources.run(self.root, self.manifest, True, self.fetcher(self.tree(blobs)))
        self.assertEqual(code, 3)
        changes = {item['source']: item for item in report['upstreams'][0]['changes']}
        self.assertEqual(changes['skill/SKILL.md']['kind'], 'modified')
        self.assertEqual(changes['skill/SKILL.md']['affected_local'], ['SKILL.md'])
        self.assertEqual(changes['skill/extra.md']['kind'], 'added-unmapped')
        self.assertEqual(changes['LICENSE']['kind'], 'removed')
        self.assertIsNone(changes['LICENSE']['candidate_url'])

    def test_source_move_reports_removed_and_added(self):
        blobs = {'skill/renamed.md': BLOB, 'LICENSE': self.license_blob}
        report, code = sources.run(self.root, self.manifest, True, self.fetcher(self.tree(blobs)))
        self.assertEqual(code, 3)
        kinds = {change['kind'] for change in report['upstreams'][0]['changes']}
        self.assertEqual(kinds, {'removed', 'added-unmapped'})

    def test_http_and_network_failures_are_unknown(self):
        failures = [HTTPError('public', code, 'failure', {}, None) for code in (403, 404, 429)]
        failures += [URLError('private detail must stay out of report'), TimeoutError()]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                def fetch(_url):
                    raise failure
                report, code = sources.run(self.root, self.manifest, True, fetch)
                self.assertEqual((report['status'], code), ('unknown', 2))
                self.assertEqual(report['upstreams'][0]['changes'], [])
                self.assertNotIn('private detail', json.dumps(report))

    def test_truncated_tree_invalid_baseline_and_candidate_are_unknown(self):
        variants = [
            self.fetcher(baseline_tree=self.tree({}, truncated=True)),
            self.fetcher(baseline_tree=self.tree({'LICENSE': BLOB})),
            self.fetcher(candidate_tree=self.tree({}, truncated=True)),
        ]
        for fetch in variants:
            with self.subTest(fetch=fetch):
                report, code = sources.run(self.root, self.manifest, True, fetch)
                self.assertEqual((report['status'], code), ('unknown', 2))

    def test_missing_local_mapping_and_license_are_invalid(self):
        for file in ('SKILL.md', 'LICENSE'):
            with self.subTest(file=file):
                path = self.root / file
                content = path.read_bytes()
                path.unlink()
                report, code = sources.run(self.root, self.manifest)
                self.assertEqual((report['status'], code), ('invalid', 1))
                path.write_bytes(content)

    def test_invalid_paths_dates_and_source_mappings(self):
        for key, value in [('revision', 'main'), ('reviewed_at', '2999-01-01'),
                           ('tracked_patterns', ['../escape/**']),
                           ('license_files', ['../LICENSE']),
                           ('baseline_blobs', {'untracked.md': BLOB})]:
            with self.subTest(key=key):
                manifest = copy.deepcopy(self.manifest)
                manifest['upstreams'][0][key] = value
                self.assertEqual(sources.run(self.root, manifest)[1], 1)
        self.upstream['mappings'][0]['sources'] = ['missing.md']
        self.assertEqual(sources.run(self.root, self.manifest)[1], 1)

    def test_retained_license_drift_is_invalid(self):
        (self.root / 'LICENSE').write_text('')
        self.assertEqual(sources.run(self.root, self.manifest)[1], 1)

    def test_direct_fork_preserves_selected_upstream_evidence(self):
        self.upstream.update(relationship='direct-derivation', metadata='metadata.json')
        selected = {'revision': BASE, 'comparison_base': CANDIDATE,
                    'reviewed_at': '2026-01-01',
                    'included': [{'local': 'SKILL.md', 'upstream': 'skill/SKILL.md'}]}
        path = self.root / 'metadata.json'
        path.write_text(json.dumps({'selected_upstream': selected}))
        self.assertEqual(sources.run(self.root, self.manifest)[1], 0)
        for field, value in [('revision', CANDIDATE), ('comparison_base', 'main'),
                             ('reviewed_at', None),
                             ('included', [{'local': 'SKILL.md', 'upstream': 'absent.md'}])]:
            with self.subTest(field=field):
                changed = {**selected, field: value}
                path.write_text(json.dumps({'selected_upstream': changed}))
                self.assertEqual(sources.run(self.root, self.manifest)[1], 1)
        path.unlink()
        self.assertEqual(sources.run(self.root, self.manifest)[1], 1)

    def test_workflow_schedule_and_failure_report_retention(self):
        import yaml
        path = sources.ROOT / '.github/workflows/skill-source-review.yaml'
        workflow = yaml.load(path.read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
        self.assertIn('workflow_dispatch', workflow['on'])
        self.assertEqual(workflow['on']['schedule'], [{'cron': '0 1 * * 1'}])
        steps = workflow['jobs']['source-review']['steps']
        reporting = next(step for step in steps if 'run' in step)
        self.assertIn('|| status=$?', reporting['run'])
        self.assertIn('exit "$status"', reporting['run'])
        artifact = steps[-1]
        self.assertEqual(artifact['if'], 'always()')
        self.assertEqual(artifact['with']['path'], 'skill-source-report.json')

    def test_narrow_star_and_recursive_patterns(self):
        self.assertTrue(sources.covered('skill/new.md', self.upstream))
        self.assertFalse(sources.covered('skill/tests/new.md', self.upstream))
        self.upstream['tracked_patterns'] = ['skill/**']
        self.assertTrue(sources.covered('skill/tests/new.md', self.upstream))

    def test_report_preserves_manifest_and_local_bytes(self):
        before = copy.deepcopy(self.manifest)
        files = {path: path.read_bytes() for path in self.root.iterdir()}
        for candidate in (self.tree({'LICENSE': CHANGED}), self.tree({}, truncated=True)):
            sources.run(self.root, self.manifest, True, self.fetcher(candidate))
        self.assertEqual(self.manifest, before)
        self.assertEqual(files, {path: path.read_bytes() for path in self.root.iterdir()})

    def test_real_manifest_validates_without_a_product_checkout(self):
        manifest = json.loads((sources.ROOT / sources.MANIFEST).read_text(encoding='utf-8'))
        report, code = sources.run(sources.ROOT, manifest)
        self.assertEqual(code, 0, report)


if __name__ == '__main__':
    unittest.main()
