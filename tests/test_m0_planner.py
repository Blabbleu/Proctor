import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from proctor import common, orch


class PlannerIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patch = mock.patch.object(common, 'STATE', Path(self.tmp.name))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.store = orch.Store('example')
        self.store.ensure()
        self.path = self.store.path('state.json')

    def test_corrupt_state_refused_without_rewrite_on_all_paths(self):
        cases = [
            b'{"submitted":[{"job":"prior","ts":1}],"submitted":[]}',
            b'{"handled":{},"submitted":[],"nested":{"x":1,"x":2}}',
            b'{"handled":{},"submitted":[],"x":"\xff"}', b'', b'  ', b'[]', b'null',
            b'{"handled":[],"submitted":[]}', b'{"handled":{},"submitted":{}}',
            b'{"handled":{},"submitted":[null]}',
            b'{"handled":{},"submitted":[{"ts":1}]}',
            b'{"handled":{},"submitted":[{"job":"j","ts":"1"}]}',
            b'{"handled":{"j":{"outcome":"kept","ts":false}},"submitted":[]}',
            b'{"handled":{},"submitted":[],"enabled_at":"1"}',
            b'{"handled":{},"submitted":[],"next_approval":true}',
            b'{"handled":{},"submitted":[],"x":NaN}',
            b'{"handled":{},"submitted":[],"x":1e999}',
        ]
        for raw in cases:
            for path in ('locked', 'readonly', 'snapshot', 'snapshot_init'):
                with self.subTest(raw=raw, path=path):
                    self.path.write_bytes(raw)
                    with self.assertRaises(orch.OrchError):
                        if path in ('locked', 'readonly'):
                            with self.store.locked(readonly=path == 'readonly'):
                                self.fail('corrupt state entered mutation')
                        else:
                            self.store.snapshot(init=path == 'snapshot_init')
                    self.assertEqual(self.path.read_bytes(), raw)

    def test_absent_bootstrap_and_legacy_optional_fields(self):
        self.assertIsNone(self.store.snapshot(init=False)['enabled_at'])
        self.assertFalse(self.path.exists())
        with self.store.locked() as state:
            self.assertIsNotNone(state['enabled_at'])
        self.path.write_text(json.dumps({'handled': {}, 'submitted': [{'job': 'old', 'ts': 1}],
                                         'workflow_pending': {'version': 1, 'key': 'hold', 'lane': 'main', 'ts': 1, 'payload': 'a' * 64, 'nonce': 'b' * 64},
                                         'custom': {'history': [1, 2]}}))
        with self.store.locked() as state:
            self.assertEqual(state['submitted'][0]['job'], 'old')
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved['workflow_pending']['key'], 'hold')
        self.assertEqual(saved['custom']['history'], [1, 2])
        self.assertEqual(saved['submitted'][0]['job'], 'old')

    def test_ambiguous_hold_and_legacy_handled_are_inspectable(self):
        saved = {'enabled_at': 1, 'handled': {'old': {'outcome': 'merged'}},
                 'submitted': [], 'workflow_pending': {}}
        raw = json.dumps(saved).encode()
        self.path.write_bytes(raw)
        self.assertEqual(self.store.snapshot(init=False)['workflow_pending'], {})
        with self.store.locked(readonly=True) as state:
            self.assertEqual(state['handled']['old'], {'outcome': 'merged'})
        self.assertEqual(self.path.read_bytes(), raw)

    def test_snapshot_initializes_missing_state(self):
        self.path.unlink(missing_ok=True)
        state = self.store.snapshot(init=True)
        self.assertIsNotNone(state['enabled_at'])
        self.assertEqual(json.loads(self.path.read_text())['enabled_at'], state['enabled_at'])

    def test_readonly_uses_locked_descriptor_state(self):
        self.path.write_text(json.dumps({'enabled_at': 1, 'handled': {}, 'submitted': []}))
        with mock.patch.object(self.store, 'load_state', side_effect=AssertionError('reopened')):
            with self.store.locked(readonly=True) as state:
                self.assertEqual(state['enabled_at'], 1)

    def test_real_reservation_versions_remain_readable(self):
        from proctor import workflow_recovery
        for policy in (None, '{"floor_gib":10,"start_gib":25}'):
            with self.subTest(policy=policy):
                pending = workflow_recovery.reservation('key', 'main', 1, 'title', 'goal', ['accept'], None, policy)
                saved = {'enabled_at': 1, 'handled': {}, 'submitted': [], 'workflow_pending': pending}
                self.path.write_text(json.dumps(saved))
                self.assertEqual(self.store.snapshot(init=False)['workflow_pending'], pending)
                with self.store.locked() as state:
                    self.assertEqual(state['workflow_pending'], pending)
                self.assertEqual(json.loads(self.path.read_text())['workflow_pending'], pending)

    def test_snapshot_initializes_never_seen_project(self):
        store = orch.Store('new-project')
        self.assertFalse(store.dir.exists())
        self.assertIsNotNone(store.snapshot()['enabled_at'])
        self.assertTrue(store.path('state.json').is_file())

    def test_ambiguous_capacity_waits_never_prune_history(self):
        saved = {'enabled_at': 1, 'handled': {}, 'workflow_capacity_waits': [],
                 'submitted': [{'job': 'old', 'ts': 1}, {'job': 'later', 'ts': 2}]}
        self.path.write_text(json.dumps(saved))
        with self.store.locked() as state:
            self.assertEqual(state['workflow_capacity_waits'], [])
        self.assertEqual(json.loads(self.path.read_text())['submitted'], saved['submitted'])

    def test_utf16_is_refused_by_every_state_path_without_rewrite(self):
        saved = {'enabled_at': 1, 'handled': {}, 'submitted': []}
        for encoding in ('utf-16', 'utf-16-le', 'utf-16-be'):
            raw = json.dumps(saved).encode(encoding)
            for path in ('snapshot', 'locked', 'readonly'):
                with self.subTest(encoding=encoding, path=path):
                    self.path.write_bytes(raw)
                    with self.assertRaises(orch.OrchError):
                        if path == 'snapshot':
                            self.store.snapshot(init=False)
                        else:
                            with self.store.locked(readonly=path == 'readonly'):
                                self.fail('invalid encoding accepted')
                    self.assertEqual(self.path.read_bytes(), raw)

    def test_utf8_non_ascii_is_accepted_by_every_state_path(self):
        saved = {'enabled_at': 1, 'handled': {}, 'submitted': [], 'note': 'café'}
        raw = json.dumps(saved, ensure_ascii=False).encode('utf-8')
        for path in ('snapshot', 'locked', 'readonly'):
            with self.subTest(path=path):
                self.path.write_bytes(raw)
                if path == 'snapshot':
                    state = self.store.snapshot(init=False)
                else:
                    with self.store.locked(readonly=path == 'readonly') as state:
                        self.assertEqual(state['note'], 'café')
                self.assertEqual(state['note'], 'café')
                if path != 'locked':
                    self.assertEqual(self.path.read_bytes(), raw)
