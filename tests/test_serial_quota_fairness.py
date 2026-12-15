"""Serial admission only skips a quota hold observed during this tick."""
import datetime
import json
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from proctor import broker, db, supervisor


class SerialQuotaFairness(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        self.s.conn = self.conn
        self.s.startup_ready = True
        self.settings = {'quota': {'enabled': True, 'require_fresh': True},
                         'runner': {'min_free_disk_gb': 0}}
        self.project = {'id': 'fixture', 'base_branch': 'main', 'limits': {'task_minutes': 60}}
        state = self.enterContext(tempfile.TemporaryDirectory())
        for name, value in [('STATE', Path(state)),
                            ('load_settings', lambda: self.settings),
                            ('load_project', lambda _: self.project),
                            ('docker', mock.Mock(side_effect=AssertionError('docker forbidden'))),
                            ('remaining_allowance', lambda *args: (1, {}))]:
            p = mock.patch.object(supervisor, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.s.drop_snapshot = lambda job_id: None
        self.s.write_summary = lambda job: None

    def add(self, jid, harness='mock', model=None, state='queued', created=1, meta=None, cancel=0):
        self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at,notify,meta,cancel_requested) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                          (jid, 'fixture', 'title', 'goal', '[]', harness, model, state, created, 0, json.dumps(meta or {}), cancel))

    def weekly_only(self):
        doc = {'provider': 'openai-codex', 'source': 'usage_api',
               'fetched_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'windows': [{'label': 'Weekly', 'used_percent': 10}]}
        with mock.patch.object(broker.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(doc))):
            broker.handle_quota(self.conn, None, {'provider': 'openai-codex'})
        row = self.conn.execute('SELECT util_5h,util_7d FROM quota WHERE id=2').fetchone()
        self.assertEqual(tuple(row), (None, .1))
        self.assertTrue(broker.quota_block_reason(self.conn, self.settings, 'openai-codex'))

    def states(self, *ids):
        return [db.job(self.conn, jid)['state'] for jid in ids]

    def requests(self):
        return [tuple(r) for r in self.conn.execute('SELECT job_id,kind,status FROM requests ORDER BY id')]

    def test_weekly_only_oldest_does_not_starve_mock(self):
        self.add('codex', 'codex', 'gpt-offline')
        self.add('mock', created=2)
        self.weekly_only()
        self.s.tick()
        self.assertEqual(self.states('codex', 'mock'), ['queued', 'preparing'])
        self.assertEqual(self.requests(), [('mock', 'sync', 'pending')])
        self.assertTrue(db.meta(db.job(self.conn, 'codex')).get('quota_wait'))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM attempts').fetchone()[0], 0)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM usage').fetchone()[0], 0)
        self.s.tick()
        self.assertEqual(self.requests(), [('mock', 'sync', 'pending')])

    def test_stale_wait_metadata_never_skips_eligible_first(self):
        self.add('first', 'codex', 'gpt-offline', meta={'quota_wait': 'old hold'})
        self.add('second', created=2)
        self.settings['quota']['enabled'] = False
        self.s.tick()
        self.assertEqual(self.states('first', 'second'), ['preparing', 'queued'])
        self.assertEqual(self.requests(), [('first', 'sync', 'pending')])

    def test_exception_does_not_skip_first(self):
        self.add('first', 'codex', 'gpt-offline', meta={'quota_wait': 'old hold'})
        self.add('second', created=2)
        with mock.patch.object(supervisor, 'quota_block_reason', side_effect=RuntimeError('fixture error')):
            self.s.tick()
        self.assertEqual(self.states('first', 'second'), ['queued', 'queued'])
        self.assertEqual(self.requests(), [])
        self.assertEqual(db.meta(db.job(self.conn, 'first'))['internal_errors'], 1)

    def test_other_hold_does_not_skip_first(self):
        self.add('first')
        self.add('second', created=2)
        with mock.patch.object(supervisor, 'load_project', side_effect=supervisor.Blocked('blocked_environment', 'fixture')):
            self.s.tick()
        self.assertEqual(self.states('first', 'second'), ['blocked_environment', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_budget_hold_does_not_skip_first(self):
        self.add('first', 'codex', 'gpt-offline')
        self.add('second', created=2)
        self.settings['quota']['enabled'] = False
        with mock.patch.object(supervisor, 'remaining_allowance', return_value=(0, {})):
            self.s.tick()
        self.assertEqual(self.states('first', 'second'), ['blocked_budget', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_waiting_exception_is_not_a_quota_hold(self):
        self.add('paused', 'codex', 'gpt-offline', state='waiting_quota', meta={'pause_started': time.time()})
        self.add('second', created=2)
        with mock.patch.object(supervisor, 'quota_block_reason', side_effect=RuntimeError('fixture error')):
            self.s.tick()
        self.assertEqual(self.states('paused', 'second'), ['waiting_quota', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_waiting_quota_prioritizes_resume_and_scopes_provider(self):
        self.add('paused', 'codex', 'gpt-offline', state='waiting_quota', meta={'pause_started': time.time()})
        self.add('same', 'codex', 'gpt-offline', created=2)
        self.add('mock', created=3)
        self.weekly_only()
        self.s.tick()
        self.assertEqual(self.states('paused', 'same', 'mock'), ['waiting_quota', 'queued', 'preparing'])
        self.assertEqual(self.requests(), [('mock', 'sync', 'pending')])

    def test_paused_eligible_resumes_before_queue(self):
        self.add('paused', 'codex', 'gpt-offline', state='waiting_quota', meta={'pause_started': time.time(), 'paused_remaining': 900})
        self.add('mock', created=2)
        self.settings['quota']['enabled'] = False
        with mock.patch.object(self.s, 'jdir') as jd, mock.patch.object(self.s, 'launch_worker') as launch:
            jd.return_value.__truediv__.return_value.__truediv__.return_value.__truediv__.return_value.read_text.return_value = 'previous prompt'
            self.s.tick()
        launch.assert_called_once()
        self.assertTrue(launch.call_args.kwargs['resume'])
        self.assertEqual(self.states('paused', 'mock'), ['waiting_quota', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_active_and_unresolved_cancel_prevent_admission(self):
        self.add('active', state='preparing')
        self.add('queued', created=2)
        with mock.patch.object(self.s, 'advance'):
            self.s.tick()
        self.assertEqual(self.states('active', 'queued'), ['preparing', 'queued'])
        self.conn.execute("UPDATE jobs SET cancel_requested=1 WHERE id='active'")
        with mock.patch.object(self.s, 'handle_cancel', side_effect=RuntimeError('unconfirmed')):
            self.s.tick()
        self.assertEqual(self.states('active', 'queued'), ['preparing', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_provider_specific_hold_allows_another_provider(self):
        self.add('codex', 'codex', 'gpt-offline')
        self.add('claude', 'claude-code', 'claude-offline', created=2)
        self.weekly_only()
        with mock.patch.object(supervisor, 'quota_block_reason',
                               side_effect=lambda conn, settings, provider: 'held' if provider == 'openai-codex' else None) as quota:
            self.s.tick()
        self.assertEqual([call.args[2] for call in quota.call_args_list], ['openai-codex', 'anthropic'])
        self.assertEqual(self.states('codex', 'claude'), ['queued', 'preparing'])
        self.assertEqual(self.requests(), [('claude', 'sync', 'pending')])

    def test_same_provider_rows_must_each_prove_quota_hold(self):
        self.add('paused', 'codex', 'gpt-offline', state='waiting_quota', meta={'pause_started': time.time()})
        self.add('queued', 'codex', 'gpt-offline', created=2)
        self.add('mock', created=3)
        with mock.patch.object(supervisor, 'quota_block_reason', side_effect=['held', RuntimeError('fixture error')]):
            self.s.tick()
        self.assertEqual(self.states('paused', 'queued', 'mock'), ['waiting_quota', 'queued', 'queued'])
        self.assertEqual(db.meta(db.job(self.conn, 'queued'))['internal_errors'], 1)
        self.assertEqual(self.requests(), [])

    def test_expired_wait_on_same_provider_is_not_skipped(self):
        self.add('paused', 'codex', 'gpt-offline', state='waiting_quota', meta={'pause_started': time.time()})
        self.add('expired', 'codex', 'gpt-offline', state='waiting_quota', created=2,
                 meta={'pause_started': time.time() - 100000})
        self.add('mock', created=3)
        self.weekly_only()
        self.s.tick()
        self.assertEqual(self.states('paused', 'expired', 'mock'), ['waiting_quota', 'blocked_budget', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_cancellation_arriving_during_quota_check_stops_admission(self):
        self.add('first', 'codex', 'gpt-offline')
        self.add('second', created=2)
        def check(*args):
            self.conn.execute("UPDATE jobs SET cancel_requested=1 WHERE id='first'")
            return 'held'
        with mock.patch.object(supervisor, 'quota_block_reason', side_effect=check):
            self.s.tick()
        self.assertEqual(self.states('first', 'second'), ['queued', 'queued'])
        self.assertEqual(self.requests(), [])

    def test_multiple_held_then_one_eligible_only(self):
        self.add('one', 'codex', 'gpt-offline')
        self.add('two', 'codex', 'gpt-offline', created=2)
        self.add('three', created=3)
        self.add('four', created=4)
        self.weekly_only()
        self.s.tick()
        self.assertEqual(self.states('one', 'two', 'three', 'four'), ['queued', 'queued', 'preparing', 'queued'])
        self.assertEqual(self.requests(), [('three', 'sync', 'pending')])
