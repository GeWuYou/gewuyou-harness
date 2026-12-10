"""Vendor adapter projection, drift detection, local setup and session hook output."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

import agent_adapters

SKILL = '---\nname: {name}\ndescription: {description}\n---\n\n# Body stays canonical\n'


class AdapterFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.skill('gewuyou-explicit', 'Advanced protocol, use only when selected.', explicit=True)
        self.skill('gewuyou-daily', 'Prepare commits; preparation alone does not commit.')

    def skill(self, name, description, explicit=False):
        package = self.root / '.agents/skills' / name
        (package / 'agents').mkdir(parents=True, exist_ok=True)
        (package / 'SKILL.md').write_text(SKILL.format(name=name, description=description), encoding='utf-8')
        policy = '\npolicy:\n  allow_implicit_invocation: false\n' if explicit else ''
        (package / 'agents/openai.yaml').write_text('interface:\n  display_name: "Gewuyou · x"\n' + policy,
                                                   encoding='utf-8')

    def stub(self, name):
        return self.root / '.claude/skills' / name / 'SKILL.md'


class ProjectionTests(AdapterFixture):
    def test_claude_stub_keeps_discovery_metadata_and_points_to_canonical_body(self):
        agent_adapters.sync(self.root, ['claude'])
        raw = self.stub('gewuyou-daily').read_bytes()
        self.assertNotIn(b'\r\n', raw)
        text = raw.decode('utf-8')
        front = yaml.safe_load(text.split('---\n')[1])
        self.assertEqual(front, {'name': 'gewuyou-daily',
                                 'description': 'Prepare commits; preparation alone does not commit.'})
        self.assertIn('../../../.agents/skills/gewuyou-daily/SKILL.md', text)
        self.assertNotIn('Body stays canonical', text)
        target = (self.stub('gewuyou-daily').parent / '../../../.agents/skills/gewuyou-daily/SKILL.md').resolve()
        self.assertTrue(target.is_file())

    def test_explicit_only_policy_disables_model_invocation(self):
        agent_adapters.sync(self.root, ['claude'])
        explicit = yaml.safe_load(self.stub('gewuyou-explicit').read_text(encoding='utf-8').split('---\n')[1])
        daily = yaml.safe_load(self.stub('gewuyou-daily').read_text(encoding='utf-8').split('---\n')[1])
        self.assertIs(explicit['disable-model-invocation'], True)
        self.assertNotIn('disable-model-invocation', daily)

    def test_enabling_implicit_invocation_updates_an_existing_explicit_stub(self):
        agent_adapters.sync(self.root, ['claude'])
        ui = self.root / '.agents/skills/gewuyou-explicit/agents/openai.yaml'
        data = yaml.safe_load(ui.read_text(encoding='utf-8'))
        data['policy']['allow_implicit_invocation'] = True
        ui.write_text(yaml.safe_dump(data), encoding='utf-8')
        self.assertTrue(any('gewuyou-explicit/SKILL.md: stale' in finding
                            for finding in agent_adapters.check(self.root)))
        agent_adapters.sync(self.root, ['claude'])
        front = yaml.safe_load(self.stub('gewuyou-explicit').read_text(encoding='utf-8').split('---\n')[1])
        self.assertNotIn('disable-model-invocation', front)
        self.assertEqual(agent_adapters.check(self.root), [])

    def test_drift_is_reported_and_sync_repairs_only_generated_files(self):
        self.assertEqual(len(agent_adapters.check(self.root)), 2)
        agent_adapters.sync(self.root, ['claude'])
        self.assertEqual(agent_adapters.check(self.root), [])
        self.skill('gewuyou-daily', 'Changed trigger description.')
        user_owned = self.stub('personal-note')
        user_owned.parent.mkdir(parents=True)
        user_owned.write_text('---\nname: personal-note\ndescription: mine\n---\n', encoding='utf-8')
        orphan = self.stub('gewuyou-removed')
        orphan.parent.mkdir(parents=True)
        orphan.write_text(f'<!-- {agent_adapters.GENERATED} -->\n', encoding='utf-8')
        findings = agent_adapters.check(self.root)
        self.assertTrue(any('gewuyou-daily/SKILL.md: stale' in f for f in findings), findings)
        self.assertTrue(any('gewuyou-removed/SKILL.md: orphan' in f for f in findings), findings)
        self.assertFalse(any('personal-note' in f for f in findings), findings)
        agent_adapters.sync(self.root, ['claude'])
        self.assertEqual(agent_adapters.check(self.root), [])
        self.assertFalse(orphan.parent.exists())
        self.assertTrue(user_owned.is_file())

    def test_repository_adapter_output_is_current(self):
        self.assertEqual(agent_adapters.check(agent_adapters.ROOT), [])

    def test_claude_roles_wrap_canonical_briefs_with_client_limits(self):
        agent_adapters.sync(self.root, ['claude'])
        self.assertFalse((self.root / '.claude/agents').exists())
        references = self.root / '.agents/skills/gewuyou-team-lead/references'
        references.mkdir(parents=True)
        for brief in ('worker-brief.md', 'reviewer-brief.md'):
            (references / brief).write_text('# Brief\n', encoding='utf-8')
        agent_adapters.sync(self.root, ['claude'])
        worker = (self.root / '.claude/agents/gewuyou-worker.md').read_text(encoding='utf-8')
        reviewer = (self.root / '.claude/agents/gewuyou-reviewer.md').read_text(encoding='utf-8')
        self.assertEqual(yaml.safe_load(worker.split('---\n')[1])['disallowedTools'], 'Agent')
        self.assertIn('Edit', yaml.safe_load(reviewer.split('---\n')[1])['disallowedTools'])
        self.assertIn('.agents/skills/gewuyou-team-lead/references/worker-brief.md', worker)
        self.assertIn('absolute `brief:` path in the dispatch', worker)
        (references / 'reviewer-brief.md').unlink()
        self.assertIn('.claude/agents/gewuyou-reviewer.md: orphan claude adapter output; run '
                      '`python3 scripts/agent_adapters.py sync`', agent_adapters.check(self.root))


class SetupTests(AdapterFixture):
    def test_setup_merges_managed_keys_and_is_idempotent(self):
        settings = self.root / '.claude/settings.local.json'
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({'model': 'keep', 'permissions': {'allow': ['Bash(ls)'],
                                        'additionalDirectories': ['/kept']},
                                        'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'mine'}]}]}}),
                            encoding='utf-8')
        with patch.object(agent_adapters, 'local_directories', return_value=['/member']):
            agent_adapters.setup(self.root, 'claude')
            agent_adapters.setup(self.root, 'claude')
        data = json.loads(settings.read_text(encoding='utf-8'))
        self.assertEqual(data['model'], 'keep')
        self.assertEqual(data['permissions']['allow'], ['Bash(ls)'])
        self.assertEqual(data['permissions']['additionalDirectories'], ['/kept', '/member'])
        commands = [hook['command'] for entry in data['hooks']['SessionStart'] for hook in entry['hooks']]
        self.assertEqual(commands[0], 'mine')
        self.assertEqual(sum('agent_adapters.py' in c and 'hook session-start' in c for c in commands), 1)
        managed = data['hooks']['SessionStart'][-1]
        self.assertIn('fork', managed['matcher'].split('|'))
        self.assertEqual(managed['hooks'][0]['timeout'], agent_adapters.hook_timeout())
        self.assertRegex(data['statusLine']['command'], r'board\.py"? statusline$')

    def test_hook_timeout_covers_refresh_and_context_budgets(self):
        from session_start import REFRESH_TIMEOUT
        self.assertGreater(agent_adapters.hook_timeout(), REFRESH_TIMEOUT + agent_adapters.CONTEXT_TIMEOUT)

    def test_local_drift_reports_stale_missing_and_current_setup(self):
        settings = self.root / '.claude/settings.local.json'
        self.assertIn('missing', agent_adapters.local_drift(self.root)[0])
        with patch.object(agent_adapters, 'local_directories', return_value=[]):
            agent_adapters.setup(self.root, 'claude')
            self.assertEqual(agent_adapters.local_drift(self.root), [])
            data = json.loads(settings.read_text(encoding='utf-8'))
            hook = data['hooks']['SessionStart'][-1]
            hook['matcher'], hook['hooks'][0]['timeout'] = 'startup|resume|clear|compact', 30
            settings.write_text(json.dumps(data), encoding='utf-8')
            self.assertIn('SessionStart hook differs', ' '.join(agent_adapters.local_drift(self.root)))
            agent_adapters.setup(self.root, 'claude')
            self.assertEqual(agent_adapters.local_drift(self.root), [])

    def test_local_drift_keeps_the_configured_interpreter_but_requires_it(self):
        settings = self.root / '.claude/settings.local.json'
        settings.parent.mkdir(parents=True)
        for python, expected in ((Path(sys.executable), []), (self.root / 'gone/python.exe', ['does not exist'])):
            with self.subTest(python=python), \
                    patch.object(agent_adapters, 'local_directories', return_value=[]):
                data = agent_adapters.claude_settings(self.root, {}, python)
                settings.write_text(json.dumps(data), encoding='utf-8')
                found = agent_adapters.local_drift(self.root)
                self.assertEqual(len(found), len(expected), found)
                for text in expected:
                    self.assertIn(text, found[0])

    def test_commands_parse_in_bash_powershell_and_cmd(self):
        plain = agent_adapters.shell_command(Path('D:/Py/python.exe'), '-X', 'utf8', Path('E:/h/scripts/x.py'), 'hook')
        self.assertEqual(plain, 'D:/Py/python.exe -X utf8 E:/h/scripts/x.py hook')
        spaced = [Path('C:/Program Files/Py/python.exe'), '-X', 'utf8', Path('E:/h/x.py')]
        self.assertEqual(agent_adapters.shell_command(*spaced, windows=True),
                         '& "C:/Program Files/Py/python.exe" -X utf8 E:/h/x.py')
        self.assertEqual(agent_adapters.shell_command(*spaced, windows=False),
                         '"C:/Program Files/Py/python.exe" -X utf8 E:/h/x.py')

    def test_generated_command_runs_in_the_platform_shell(self):
        script = self.root / 'scripts' / 'answer.py'
        script.parent.mkdir()
        script.write_text('print(42)\n', encoding='utf-8')
        command = agent_adapters.shell_command(Path(sys.executable), '-X', 'utf8', script, 'hook')
        shells = [['powershell', '-NoProfile', '-Command', command], ['cmd', '/c', command]] if os.name == 'nt' \
            else [['sh', '-c', command]]
        for argv in shells:
            with self.subTest(shell=argv[0]):
                result = subprocess.run(argv, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.stdout.strip(), '42', result.stderr)

    def test_existing_status_line_is_preserved(self):
        custom = {'type': 'command', 'command': 'my-status'}
        merged = agent_adapters.claude_settings(self.root, {'statusLine': custom})
        self.assertEqual(merged['statusLine'], custom)

    def test_dry_run_writes_nothing(self):
        agent_adapters.setup(self.root, 'claude', dry_run=True)
        self.assertFalse((self.root / '.claude/settings.local.json').exists())

    def test_local_directories_are_existing_mapped_checkouts(self):
        member = self.root / 'member'
        member.mkdir()
        config = self.root / 'targets.toml'
        config.write_text('[workspaces.one]\nadapter = "missing-adapter"\n[workspaces.one.members.app]\npath = "member"\n',
                          encoding='utf-8')
        with patch.dict(os.environ, {'GEWUYOU_TARGETS_FILE': str(config)}):
            self.assertEqual(agent_adapters.local_directories(), [member.resolve().as_posix()])


class HookTests(unittest.TestCase):
    def setUp(self):
        self.refresh = self.enterContext(patch('session_start.start', return_value={
            'schema': 1, 'status': 'synchronized', 'updated': False, 'reused': True,
            'client': 'claude', 'session': 'fixture', 'after': {'head': 'abc123'},
        }))

    def test_resume_hook_reuses_refresh_before_querying_context(self):
        completed = subprocess.CompletedProcess([], 0, '{}', '')
        with patch.object(agent_adapters, 'python3_usable', return_value=True), \
                patch('board.bound', return_value=None), \
                patch.object(agent_adapters.subprocess, 'run', return_value=completed) as run:
            text = agent_adapters.session_context({'session_id': 'resume-test', 'source': 'resume'})
        self.refresh.assert_called_once_with(agent_adapters.ROOT, 'claude', 'resume-test')
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-3:], ['workspace', 'context', '--compact'])
        self.assertIn('"reused": true', text)
        self.assertIn('workspace start', text)

    def test_session_start_hook_returns_bounded_context_json(self):
        result = subprocess.run([sys.executable, str(agent_adapters.ROOT / 'scripts/agent_adapters.py'),
                                 'hook', 'session-start'], input=json.dumps({'session_id': 's-1', 'source': 'compact',
                                                        'permission_mode': 'plan'}),
                                capture_output=True, encoding='utf-8', timeout=120,
                                env={**os.environ, 'GEWUYOU_TARGETS_FILE': str(Path(tempfile.gettempdir()) / 'absent.toml')})
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], 'SessionStart')
        self.assertIs(output['reloadSkills'], True)
        self.assertIn('session_id: s-1 (source: compact)', output['additionalContext'])
        self.assertIn('workspace context unavailable', output['additionalContext'])
        self.assertLess(len(output['additionalContext']), 8000)

    def test_refresh_precedes_fresh_context_process(self):
        order = []
        root = Path('/fixture/harness')
        self.refresh.side_effect = lambda *args: order.append('refresh') or {
            'status': 'synchronized', 'updated': True, 'reused': False,
            'instructions': '/fixture/harness/AGENTS.md',
            'before': {'head': 'old-sha'}, 'after': {'head': 'new-sha'},
        }
        def query(*args, **kwargs):
            order.append('context')
            self.assertEqual(args[0][len(agent_adapters.PYTHON)], str(root / 'scripts/harness.py'))
            return subprocess.CompletedProcess([], 0, '{}', '')
        with patch.object(agent_adapters, 'python3_usable', return_value=True), \
                patch('board.bound', return_value=None), \
                patch.object(agent_adapters.subprocess, 'run', side_effect=query):
            text = agent_adapters.session_context({'session_id': 'new-chat', 'source': 'startup'}, root)
        self.assertEqual(order, ['refresh', 'context'])
        self.refresh.assert_called_once_with(root, 'claude', 'new-chat')
        for value in ('old-sha', 'new-sha', '/fixture/harness/AGENTS.md', 'SKILL.md'):
            self.assertIn(value, text)

    def test_refresh_failure_keeps_product_context_available(self):
        self.refresh.side_effect = OSError('fixture network unavailable')
        completed = subprocess.CompletedProcess([], 0, '{"workspace":"fixture"}', '')
        with patch.object(agent_adapters, 'python3_usable', return_value=True), \
                patch('board.bound', return_value=None), \
                patch.object(agent_adapters.subprocess, 'run', return_value=completed):
            text = agent_adapters.session_context({'session_id': 'failed-chat', 'source': 'startup'})
        self.assertIn('fixture network unavailable', text)
        self.assertIn('continue with the local version', text)
        self.assertIn('"workspace":"fixture"', text)

    def test_skipped_attempt_and_its_reason_remain_visible(self):
        self.refresh.return_value = {'status': 'skipped', 'reused': True, 'updated': False,
                                     'reason': 'primary has local changes', 'after': {'head': 'local-sha'}}
        text = agent_adapters.refresh_context({'session_id': 'dirty-chat'}, agent_adapters.ROOT)
        for value in ('skipped', 'primary has local changes', 'local-sha', '"reused": true'):
            self.assertIn(value, text)

    def test_missing_identity_does_not_create_shared_unknown_receipt(self):
        for session in (None, '', '  ', 123):
            with self.subTest(session=session):
                text = agent_adapters.refresh_context({'session_id': session}, agent_adapters.ROOT)
                self.assertIn('identity is unestablished', text)
        self.refresh.assert_not_called()

    def test_plan_and_delegated_contexts_inherit_or_defer_refresh(self):
        for payload in (
                {'permission_mode': 'plan'},
                {'agent_id': 'child-1'},
                {'agent_type': 'gewuyou-worker'},
                {'agent_type': 'gewuyou-reviewer'},
                {'agent_type': 'plugin:gewuyou-worker'}):
            with self.subTest(payload=payload):
                text = agent_adapters.refresh_context({'session_id': 's-1', **payload}, agent_adapters.ROOT)
                self.assertTrue('deferred' in text or 'inherited' in text)
        self.refresh.assert_not_called()

    def test_custom_root_agent_keeps_chat_refresh(self):
        agent_adapters.refresh_context({'session_id': 's-1', 'agent_type': 'custom-lead'},
                                       agent_adapters.ROOT)
        self.refresh.assert_called_once_with(agent_adapters.ROOT, 'claude', 's-1')

    def test_clipped_context_stays_valid_json_or_says_it_was_truncated(self):
        value = json.dumps({'items': ['x' * 10] * 20}, indent=2)
        compact = agent_adapters.clip(value, len(value) - 1, 'rerun')
        self.assertEqual(json.loads(compact), json.loads(value))
        cut = agent_adapters.clip(value, 20, 'rerun the query')
        self.assertTrue(cut.endswith('[truncated; rerun the query]'))

    def test_refresh_context_keeps_only_decision_fields(self):
        self.refresh.return_value = {'status': 'skipped', 'reused': True, 'client': 'claude', 'session': 'x',
                                     'selected_checkout': '/noise', 'after': {'head': 'abc'}}
        text = agent_adapters.refresh_context({'session_id': 'x'}, agent_adapters.ROOT)
        self.assertIn('"after": {"head": "abc"}', text)
        self.assertNotIn('/noise', text)

    def test_clear_without_binding_lists_boards_to_take_over(self):
        import board
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'GEWUYOU_BOARDS_DIR': temp}):
            lead = board.Board('ui-quality')
            board.init(lead, '前端体验优化')
            board.bind(lead, 'claude', 's-old')
            other = board.Board('codex-direction')
            board.init(other, 'codex work')
            board.bind(other, 'codex', 'thread-1')
            hint = agent_adapters.rebind_hint({'session_id': 's-new', 'source': 'clear'}, None)
            self.assertIn('`ui-quality` (lead claude:s-old)', hint)
            self.assertNotIn('codex-direction', hint)
            self.assertIn('--takeover', hint)
            self.assertIsNone(agent_adapters.rebind_hint({'session_id': 's-new', 'source': 'resume'}, None))
            self.assertIsNone(agent_adapters.rebind_hint({'session_id': 's-old', 'source': 'clear'},
                                                         board.bound('s-old')))

    def test_stale_local_setup_is_reported_in_session_context(self):
        completed = subprocess.CompletedProcess([], 0, '{}', '')
        with patch.object(agent_adapters, 'local_drift', return_value=['timeout differs']), \
                patch('board.bound', return_value=None), \
                patch.object(agent_adapters.subprocess, 'run', return_value=completed):
            text = agent_adapters.session_context({'session_id': 's-1', 'source': 'startup'})
        self.assertIn('local Claude setup is stale: timeout differs', text)
        self.assertIn(agent_adapters.SETUP_HINT, text)

    def test_bound_manager_board_is_appended_after_compaction(self):
        import board
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {'GEWUYOU_BOARDS_DIR': temp,
                                         'GEWUYOU_TARGETS_FILE': str(Path(temp) / 'absent.toml')}):
                lead = board.Board('ui-quality')
                board.init(lead, '前端体验优化')
                board.bind(lead, 'claude', 's-9')
                context = agent_adapters.session_context({'session_id': 's-9', 'source': 'compact'})
                other = agent_adapters.session_context({'session_id': 's-0', 'source': 'startup'})
        self.assertIn('manager board:', context)
        self.assertIn('board outranks conversation memory', context)
        self.assertNotIn('manager board:', other)

    def test_harness_self_maintenance_board_skips_product_context(self):
        import board
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {'GEWUYOU_BOARDS_DIR': temp}),                     patch.object(agent_adapters.subprocess, 'run') as run:
                lead = board.Board('harness-docs')
                board.init(lead, 'harness docs', board.HARNESS_TARGET)
                board.bind(lead, 'claude', 's-h')
                context = agent_adapters.session_context({'session_id': 's-h', 'source': 'compact'})
        self.assertFalse(any('workspace' in call.args[0] for call in run.call_args_list if call.args))
        self.assertIn('workspace context skipped: board `harness-docs` maintains the harness itself', context)
        self.assertIn('docs/maintainers/roadmap.md as non-normative', context)
        self.assertIn('Harness self-maintenance board', context)
        self.assertNotIn('--workspace harness', context)
        self.assertNotIn('workspace context unavailable', context)

    def test_each_lead_session_gets_its_boards_product_from_one_harness(self):
        import board
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            targets = ['default_workspace = "alpha"']
            for product in ('alpha', 'beta'):
                adapter, member = root / f'{product}-adapter', root / f'{product}-app'
                for path in (adapter, member):
                    path.mkdir()
                    subprocess.run(['git', 'init', '-q', str(path)], check=True)
                (member / 'AGENTS.md').write_text('rules', encoding='utf-8')
                (adapter / 'workspace.toml').write_text(
                    f'[workspace]\nid = "{product}"\nschema = 1\ndefault_member = "app"\n\n'
                    '[members.app]\nrole = "app"\nrequired_files = ["AGENTS.md"]\n', encoding='utf-8')
                targets += [f'[workspaces.{product}]', f'adapter = "{adapter.as_posix()}"',
                            f'[workspaces.{product}.members.app]', f'path = "{member.as_posix()}"']
            config = root / 'targets.toml'
            config.write_text('\n'.join(targets) + '\n', encoding='utf-8')
            boards_dir = root / 'boards'
            with patch.dict(os.environ, {'GEWUYOU_BOARDS_DIR': str(boards_dir), 'GEWUYOU_TARGETS_FILE': str(config)}):
                os.environ.pop('GEWUYOU_WORKSPACE', None)
                lead = board.Board('beta-direction')
                board.init(lead, 'beta work', 'beta')
                board.bind(lead, 'claude', 's-beta')
                beta = agent_adapters.session_context({'session_id': 's-beta', 'source': 'startup'})
                other = agent_adapters.session_context({'session_id': 's-plain', 'source': 'startup'})
        self.assertIn('from board `beta-direction` product `beta`', beta)
        self.assertIn('"workspace": "beta"', beta)
        self.assertIn('pass `--workspace beta` to every harness command', beta)
        self.assertIn('from local default selection', other)
        self.assertIn('"workspace": "alpha"', other)

    def test_prune_claude_directories_and_missing_dir_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent_adapters, 'local_directories', return_value=['/ws-a', '/ws-b']):
                agent_adapters.setup(root, 'claude')
            settings = root / '.claude/settings.local.json'
            data = json.loads(settings.read_text(encoding='utf-8'))
            data['permissions']['additionalDirectories'].append('/kept')
            settings.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')

            # Prune /ws-a while keeping /kept and shared /ws-b
            removed = agent_adapters.prune_claude_directories(root, ['/ws-a', '/ws-b'], keep_paths=['/ws-b'])
            self.assertEqual(removed, ['/ws-a'])
            updated = json.loads(settings.read_text(encoding='utf-8'))['permissions']['additionalDirectories']
            self.assertEqual(updated, ['/ws-b', '/kept'])

            # local_drift flags newly added active workspace dirs not yet in settings.local.json
            with patch.object(agent_adapters, 'local_directories', return_value=['/ws-b', '/ws-c']):
                findings = agent_adapters.local_drift(root)
            self.assertTrue(any('missing workspace directories' in item for item in findings), findings)

    def test_rebind_hint_skips_closed_boards_and_session_context_surfaces_space_warning(self):
        import board
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            boards_dir = root / 'boards'
            with patch.dict(os.environ, {'GEWUYOU_BOARDS_DIR': str(boards_dir)}):
                closed = board.Board('done-board')
                board.init(closed, '已完成')
                board.bind(closed, 'claude', 's-old')
                board.close(closed, reason='finished')
                self.assertIsNone(agent_adapters.rebind_hint({'session_id': 's-new', 'source': 'clear'}, None))

            junk = root / '.local/junk.bin'
            junk.parent.mkdir(parents=True)
            junk.write_bytes(b'x' * 4096)
            completed = subprocess.CompletedProcess([], 0, '{}', '')
            with patch.dict(os.environ, {'GEWUYOU_LOCAL_WARN_BYTES': '1024'}), \
                    patch('session_start.start', return_value={'status': 'synchronized', 'updated': False, 'reused': True}), \
                    patch('board.bound', return_value=None), \
                    patch.object(agent_adapters.subprocess, 'run', return_value=completed):
                ctx = agent_adapters.session_context({'session_id': 's-space', 'source': 'startup'}, root)
            self.assertIn('local space notice:', ctx)


if __name__ == '__main__':
    unittest.main()
