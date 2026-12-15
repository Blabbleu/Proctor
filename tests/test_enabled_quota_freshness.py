"""Enabled cached quota gates fail closed, including explicit-model lifecycle paths."""
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from proctor import broker, db, supervisor

T = 1_800_000_000.0


class EnabledQuotaFreshness(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        clock = patch.object(broker, 'now', return_value=T)
        clock.start()
        self.addCleanup(clock.stop)

    def row(self, provider, ts=T, u5=.1, u7=.1, source='synthetic', status=None):
        self.conn.execute('INSERT OR REPLACE INTO quota(id,ts,util_5h,util_7d,source,status) VALUES (?,?,?,?,?,?)',
                          (broker.QUOTA_ROW[provider], ts, u5, u7, source, status))

    def test_enabled_requires_complete_fresh_valid_readings_and_limits(self):
        settings = ({}, {'quota': {}}, {'quota': {'enabled': True}},
                    {'quota': {'enabled': True, 'require_fresh': False}},
                    {'quota': {'enabled': True, 'require_fresh': True}})
        for provider in ('anthropic', 'openai-codex'):
            for config in settings:
                with self.subTest(provider=provider, config=config):
                    self.conn.execute('DELETE FROM quota')
                    self.assertIsNone(broker.quota_block_reason(self.conn, {'quota': {'enabled': False}}, provider))
                    self.assertIsInstance(broker.quota_block_reason(self.conn, config, provider), broker.QuotaUnknown)
                    for values in (dict(ts=T-601), dict(ts=T+1), dict(u5=None), dict(u7=None),
                                   dict(u5=-.1), dict(u7=1.1), dict(u5='bad'),
                                   dict(source='ambiguous-codex-windows'), dict(source='gateway'),
                                   dict(status='invalid quota headers')):
                        self.row(provider, **values)
                        self.assertIsInstance(broker.quota_block_reason(self.conn, config, provider), broker.QuotaUnknown, values)
                    self.row(provider, ts=T-600, u5=0, u7=.1)
                    self.assertIsNone(broker.quota_block_reason(self.conn, config, provider))
                    self.row(provider, u5=.85)
                    self.assertTrue(broker.quota_block_reason(self.conn, config, provider))
                    self.row(provider, u7=.9)
                    self.assertTrue(broker.quota_block_reason(self.conn, config, provider))
                    self.row(provider)
                    for name in ('max_5h', 'max_7d'):
                        for value in (None, True, '0.8', -1, 1.1, float('nan'), float('inf')):
                            bad = {'quota': {**config.get('quota', {}), name: value}}
                            self.assertIsInstance(broker.quota_block_reason(self.conn, bad, provider), broker.QuotaUnknown)
                    self.assertIsNone(broker.quota_block_reason(self.conn, {'quota': {'enabled': False}}, provider))

    def test_ambiguous_header_and_strict_selection_refuse_fallback(self):
        headers = [('x-codex-primary-used-percent', '2'), ('x-codex-secondary-used-percent', '3')]
        broker.record_quota(self.conn, headers, provider='openai-codex')
        config = {'quota': {'enabled': True, 'require_fresh': False}}
        self.assertIsInstance(broker.quota_block_reason(self.conn, config, 'openai-codex'), broker.QuotaUnknown)
        self.assertIsInstance(broker.quota_selection_reason(self.conn, config, 'openai-codex'), broker.QuotaUnknown)
        broker.record_quota(self.conn, headers + [('x-codex-primary-window-minutes', '300'),
                                                  ('x-codex-secondary-window-minutes', '10080')], provider='openai-codex')
        self.assertIsNone(broker.quota_block_reason(self.conn, config, 'openai-codex'))
        self.assertIsNone(broker.quota_selection_reason(self.conn, config, 'openai-codex'))

    def test_explicit_model_start_and_resume_hold_then_admit_fresh(self):
        config = {'quota': {'enabled': True, 'require_fresh': False}, 'runner': {'min_free_disk_gb': 0}}
        project = {'id': 'fixture', 'limits': {'task_minutes': 10}, 'base_branch': 'main'}
        job = {'id': 'fixture', 'project': 'fixture', 'harness': 'codex', 'model': 'gpt-offline',
               'round': 0, 'meta': '{"paused_remaining": 600}'}
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / 'in-worker' / 'r0' / 'prompt.md'
            prompt.parent.mkdir(parents=True)
            prompt.write_text('synthetic prompt')
            ctrl = SimpleNamespace(conn=self.conn, settings=config, upd=Mock(), request=Mock(return_value=1),
                                   set_meta=Mock(), ev=Mock(), launch_worker=Mock(), jdir=Mock(return_value=Path(tmp)))
            with patch.object(supervisor, 'load_project', return_value=project), \
                 patch.object(supervisor.shutil, 'disk_usage', return_value=SimpleNamespace(free=2**30)), \
                 patch.object(supervisor, 'remaining_allowance', return_value=(1, {})), \
                 patch.object(supervisor.db, 'job', return_value=job), \
                 patch.object(supervisor, 'now', return_value=T):
                for bad in (None, dict(ts=T-601), dict(u5=None), dict(source='ambiguous-codex-windows')):
                    self.conn.execute('DELETE FROM quota')
                    if bad is not None:
                        self.row('openai-codex', **bad)
                    self.assertFalse(supervisor.Supervisor.start_job(ctrl, job))
                    self.assertFalse(supervisor.Supervisor.step_waiting(ctrl, job))
                    ctrl.upd.assert_not_called()
                    ctrl.request.assert_not_called()
                    ctrl.launch_worker.assert_not_called()
                self.row('openai-codex')
                self.assertTrue(supervisor.Supervisor.start_job(ctrl, job))
                ctrl.request.assert_called_once()
                self.assertTrue(supervisor.Supervisor.step_waiting(ctrl, job))
                ctrl.launch_worker.assert_called_once()

    def test_mock_start_does_not_require_quota(self):
        ctrl = SimpleNamespace(conn=self.conn, settings={'quota': {'enabled': True}, 'runner': {'min_free_disk_gb': 0}},
                               upd=Mock(), request=Mock(return_value=1), set_meta=Mock(), ev=Mock())
        job = {'id': 'mock', 'project': 'fixture', 'harness': 'mock', 'model': 'gpt-offline', 'meta': '{}'}
        project = {'id': 'fixture', 'limits': {'task_minutes': 10}, 'base_branch': 'main'}
        with patch.object(supervisor, 'load_project', return_value=project), \
             patch.object(supervisor.shutil, 'disk_usage', return_value=SimpleNamespace(free=2**30)), \
             patch.object(supervisor.db, 'job', return_value=job):
            self.assertTrue(supervisor.Supervisor.start_job(ctrl, job))
        ctrl.request.assert_called_once()

    def test_real_ledger_explicit_model_start_and_resume(self):
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,step,created_at,meta) "
                          "VALUES ('j','fixture','t','g','[]','codex','gpt-offline','queued','queued',?, '{}')", (T,))
        ctrl = supervisor.Supervisor.__new__(supervisor.Supervisor)
        ctrl.conn = self.conn
        ctrl.settings = {'quota': {'enabled': True}, 'runner': {'min_free_disk_gb': 0}}
        project = {'id': 'fixture', 'limits': {'task_minutes': 10}, 'base_branch': 'main'}
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / 'in-worker' / 'r0' / 'prompt.md'
            prompt.parent.mkdir(parents=True)
            prompt.write_text('synthetic prompt')
            with patch.object(supervisor, 'load_project', return_value=project), \
                 patch.object(supervisor.shutil, 'disk_usage', return_value=SimpleNamespace(free=2**30)), \
                 patch.object(supervisor, 'remaining_allowance', return_value=(1, {})), \
                 patch.object(supervisor, 'now', return_value=T), \
                 patch.object(ctrl, 'jdir', return_value=Path(tmp)), \
                 patch.object(ctrl, 'launch_worker') as launch:
                for row in (None, {'ts': T-601}, {'u7': None}, {'source': 'ambiguous-codex-windows'}):
                    self.conn.execute('DELETE FROM quota')
                    if row is not None:
                        self.row('openai-codex', **row)
                    self.assertFalse(ctrl.start_job(db.job(self.conn, 'j')))
                    self.assertEqual(db.job(self.conn, 'j')['state'], 'queued')
                    self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)
                self.row('openai-codex')
                self.assertTrue(ctrl.start_job(db.job(self.conn, 'j')))
                self.assertEqual(db.job(self.conn, 'j')['state'], 'preparing')
                self.assertEqual(self.conn.execute('SELECT kind,status FROM requests').fetchone()[:], ('sync', 'pending'))
                self.conn.execute("UPDATE jobs SET state='waiting_quota', meta=? WHERE id='j'",
                                  (json.dumps({'pause_started': T, 'paused_remaining': 600}),))
                self.row('openai-codex', ts=T-601)
                self.assertFalse(ctrl.step_waiting(db.job(self.conn, 'j')))
                self.assertEqual(db.job(self.conn, 'j')['state'], 'waiting_quota')
                launch.assert_not_called()
                self.row('openai-codex')
                self.assertTrue(ctrl.step_waiting(db.job(self.conn, 'j')))
                launch.assert_called_once()
                self.assertEqual(self.conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM usage').fetchone()[0], 0)

    def test_count_tokens_uses_real_cached_gate(self):
        token = 'synthetic-worker-token'
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,step,created_at,current_attempt) "
                          "VALUES ('j','fixture','t','g','[]','claude','claude-offline','working','worker',?,'a')", (T,))
        self.conn.execute('INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES (?,?,?,?)',
                          (hashlib.sha256(token.encode()).hexdigest(), 'j', 'a', T))
        handler = object.__new__(broker.Gateway)
        body = b'{"model":"claude-offline"}'
        handler.headers = {'content-length': str(len(body)), 'authorization': 'Bearer ' + token}
        handler.path = '/v1/messages/count_tokens'
        handler._block = Mock(return_value='blocked')
        handler._forward = Mock(return_value='forwarded')
        config = {'quota': {'enabled': True, 'require_fresh': False}}
        with patch.object(broker, 'WORKER_STATES', {'working'}), \
             patch.object(broker, 'load_settings', return_value=config), \
             patch.object(broker, 'load_project', return_value={'id': 'fixture'}), \
             patch.object(broker, 'model_allowed', return_value=True), \
             patch.object(broker, 'price_for', return_value={}):
            for row in (None, {'ts': T-601}, {'u5': None}):
                self.conn.execute('DELETE FROM quota')
                if row is not None:
                    self.row('anthropic', **row)
                handler.rfile = io.BytesIO(body)
                self.assertEqual(handler._post(self.conn), 'blocked')
                handler._forward.assert_not_called()
            self.row('anthropic')
            handler.rfile = io.BytesIO(body)
            self.assertEqual(handler._post(self.conn), 'forwarded')
            handler._forward.assert_called_once()
