import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from proctor import common, orch


class ProjectFormatContinuity(unittest.TestCase):
    def test_explicit_v1_is_identical_to_unversioned_without_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(common, 'ETC', Path(tmp)):
            path = Path(tmp) / 'projects' / 'alpha' / 'project.toml'
            path.parent.mkdir(parents=True)
            legacy = 'id = "alpha"\n[source]\npath = "/synthetic/repo"\nowner = "fixture"\n'
            path.write_text(legacy)
            expected = common.load_project('alpha')
            self.assertNotIn('schema_version', expected)
            versioned = 'schema_version = 1\n' + legacy
            path.write_text(versioned)
            self.assertEqual(expected, common.load_project('alpha'))
            self.assertEqual(versioned, path.read_text())

    def test_unsupported_versions_are_rejected_without_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(common, 'ETC', Path(tmp)):
            path = Path(tmp) / 'projects' / 'alpha' / 'project.toml'
            path.parent.mkdir(parents=True)
            for version in ('2', '0', 'true', '1.0', '"1"'):
                text = f'schema_version = {version}\nid = "alpha"\n[source]\npath = "/synthetic"\nowner = "fixture"\n'
                path.write_text(text)
                with self.subTest(version=version), self.assertRaisesRegex(common.ProjectError, 'unsupported schema_version'):
                    common.load_project('alpha')
                self.assertEqual(text, path.read_text())

    def test_nested_schema_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(common, 'ETC', Path(tmp)):
            path = Path(tmp) / 'projects' / 'alpha' / 'project.toml'
            path.parent.mkdir(parents=True)
            for table in ('source', 'orchestrator', 'runner.env', 'roles_common', 'roles.dev'):
                if table == 'source':
                    text = 'id = "alpha"\n[source]\npath = "/synthetic"\nowner = "fixture"\nschema_version = 1\n'
                else:
                    text = f'id = "alpha"\n[source]\npath = "/synthetic"\nowner = "fixture"\n[{table}]\nschema_version = 1\n'
                path.write_text(text)
                with self.subTest(table=table), self.assertRaisesRegex(common.ProjectError, 'schema_version.*inside'):
                    common.load_project('alpha')
                self.assertEqual(text, path.read_text())


class LegacyHoldContinuity(unittest.TestCase):
    def test_opt_in_legacy_mode_wakes_full_held_slots_after_24_hours(self):
        p = {'orchestrator': {'research_role': 'research', 'research_tasks_per_night': 0}, 'roles': {}}
        st = {'last_wake': 100, 'enabled_at': 1, 'decisions_sha': None}
        cap = {'active': 0, 'open_reviews': 3, 'max_open': 3, 'ok': False}
        with patch.dict('os.environ', {'PROCTOR_LEGACY_HOLD_RECHECK': '1'}), \
             patch.object(orch, 'BranchView'), patch.object(orch, 'Store') as store, \
             patch.object(orch, 'resolve_model', return_value=''), \
             patch.object(orch, 'capacity', return_value=cap), \
             patch.object(orch, 'needs_review', return_value=[]), \
             patch.object(orch, 'clock', return_value=100 + 24 * 3600 + 1):
            store.return_value.read.return_value = ''
            self.assertIn('holds', orch.analyze(None, {}, 'alpha', p, st)['needs'])

    def test_hold_boundaries_and_disabled_public_default(self):
        p = {'orchestrator': {'research_role': 'research', 'research_tasks_per_night': 0}, 'roles': {}}
        st = {'last_wake': 100, 'enabled_at': 1, 'decisions_sha': None}
        cap = {'active': None, 'open_reviews': 3, 'max_open': 3, 'ok': False}
        with patch.dict('os.environ', {}, clear=True), patch.object(orch, 'BranchView'), \
             patch.object(orch, 'Store') as store, patch.object(orch, 'resolve_model', return_value=''), \
             patch.object(orch, 'capacity', return_value=cap), patch.object(orch, 'needs_review', return_value=[]) as review, \
             patch.object(orch, 'clock', return_value=86501) as clock:
            store.return_value.read.return_value = ''
            run = lambda: orch.analyze(None, {}, 'alpha', p, st)['needs']
            self.assertNotIn('holds', run())
            with patch.dict('os.environ', {'PROCTOR_LEGACY_HOLD_RECHECK': '1'}):
                self.assertIn('holds', run())
                clock.return_value = 86500
                self.assertNotIn('holds', run())
                clock.return_value = 86501
                for key, value in (('active', 'j1'), ('open_reviews', 2)):
                    original = cap[key]
                    cap[key] = value
                    self.assertNotIn('holds', run())
                    cap[key] = original
                review.return_value = ['pending']
                self.assertNotIn('holds', run())
                review.return_value = []
                p['orchestrator']['hold_recheck_hours'] = 0
                self.assertNotIn('holds', run())
                p['orchestrator']['hold_recheck_hours'] = 48
                self.assertNotIn('holds', run())
                clock.return_value = 100 + 48 * 3600 + 1
                self.assertIn('holds', run())

    def test_gate_wakes_only_due_project_without_reregistering_either(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc, state = root / 'etc', root / 'state'
            for pid in ('alpha', 'beta'):
                f = etc / 'projects' / pid / 'project.toml'
                f.parent.mkdir(parents=True)
                f.write_text(f'id = "{pid}"\n[source]\npath = "/synthetic/{pid}"\nowner = "fixture"\n[orchestrator]\nenabled = true\n')
            before = {p: p.read_bytes() for p in etc.rglob('project.toml')}
            with patch.object(common, 'ETC', etc), patch.object(common, 'STATE', state), \
                 patch.dict('os.environ', {'PROCTOR_LEGACY_HOLD_RECHECK': '1'}), \
                 patch.object(orch, 'clock', return_value=100000), \
                 patch.object(orch, 'load_settings', return_value={}), \
                 patch.object(orch, 'resolve_model', return_value=''), \
                 patch.object(orch, 'needs_review', return_value=[]), \
                 patch.object(orch, 'build_context', side_effect=lambda c, s, a, h: f"project {a['pid']} holds"), \
                 patch.object(orch, 'capacity', return_value={'active': None, 'open_reviews': 3, 'max_open': 3, 'ok': False, 'reasons': ['full']}):
                for pid, last in (('alpha', 100), ('beta', 99999)):
                    with orch.Store(pid).locked() as st:
                        st['last_wake'] = last
                beta_before = (state / 'orch/beta/state.json').read_bytes()
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    orch.cmd_gate(SimpleNamespace(), None)
                self.assertIn('project alpha holds', output.getvalue())
                self.assertIn('"wakeAgent": true', output.getvalue())
                self.assertEqual(100000, orch.Store('alpha').snapshot()['last_wake'])
                self.assertEqual(beta_before, (state / 'orch/beta/state.json').read_bytes())
                self.assertEqual(before, {p: p.read_bytes() for p in etc.rglob('project.toml')})
