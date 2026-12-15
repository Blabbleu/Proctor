"""Offline ingestion tests: provider headers are synthetic, not account evidence."""
import sqlite3
import unittest
import datetime
import json
from types import SimpleNamespace
from unittest.mock import patch, Mock
import io

from proctor import broker, common, db

T = 1800000000.0
A = 'anthropic-ratelimit-unified-'
C = 'x-codex-'
STRICT = {'quota': {'enabled': True, 'require_fresh': True}}

class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        clock = patch.object(broker, 'now', return_value=T)
        clock.start()
        self.addCleanup(clock.stop)

    def record(self, provider, headers, source='gateway'):
        return broker.record_quota(self.conn, headers, source=source, provider=provider)

    def document(self, provider, labels, timestamp=T):
        return {'provider': provider, 'fetched_at': datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).isoformat(),
                'windows': [{'label': label, 'used_percent': 0.02} for label in labels]}

    def refresh(self, provider, doc):
        with patch.object(broker.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(doc))):
            return broker.handle_quota(self.conn, None, {'provider': provider})

    def test_identity_freshness_actual_labels_and_no_rejuvenation(self):
        for provider, labels in [('openai-codex', ['Session', 'Weekly']),
                                 ('anthropic', ['Current session', 'Current week', 'Opus week'])]:
            doc = self.document(provider, labels, T - 599)
            self.refresh(provider, doc)
            row = self.conn.execute('SELECT * FROM quota WHERE id=?', (broker.QUOTA_ROW[provider],)).fetchone()
            self.assertEqual(row['ts'], T - 599)
            self.assertAlmostEqual(row['util_5h'], 0.0002)
            self.assertIsNone(broker.quota_block_reason(self.conn, STRICT, provider))
            self.refresh(provider, self.document(provider, labels, T - 600))
            self.assertIsNone(broker.quota_block_reason(self.conn, STRICT, provider))
            with patch.object(broker, 'now', return_value=T+2):
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, provider))
            for change in ({'provider': 'other'}, {'fetched_at': '2020-01-01T00:00:00+00:00'},
                           {'provider': None}, {'fetched_at': 'not a timestamp'},
                           {'fetched_at': '2030-01-01T00:00:00'}, {'fetched_at': None},
                           {'fetched_at': datetime.datetime.fromtimestamp(T+1, datetime.timezone.utc).isoformat()}):
                with self.subTest(provider=provider, change=change):
                    self.refresh(provider, self.document(provider, labels))
                    with self.assertRaises((ValueError, RuntimeError)):
                        self.refresh(provider, {**doc, **change})
                    self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, provider))

    def test_supplied_reset_expiration_and_selection(self):
        iso = lambda n: datetime.datetime.fromtimestamp(n, datetime.timezone.utc).isoformat()
        for provider, labels in [('openai-codex', ['Session', 'Weekly']),
                                 ('anthropic', ['Current session', 'Current week'])]:
            for deadline in [iso(T-1), iso(T), None, '', 'invalid', '2030-01-01T00:00:00', 12]:
                doc = self.document(provider, labels)
                doc['windows'][1]['resets_at'] = deadline
                self.refresh(provider, self.document(provider, labels))
                with self.subTest(provider=provider, deadline=deadline):
                    with self.assertRaises(RuntimeError):
                        self.refresh(provider, doc)
                    self.assertIsNotNone(broker.quota_selection_reason(self.conn, STRICT, provider))
            doc = self.document(provider, labels)
            doc['windows'][1]['resets_at'] = iso(T+10)
            with self.assertRaises(RuntimeError):
                self.refresh(provider, doc)
            self.assertIsNotNone(broker.quota_selection_reason(self.conn, STRICT, provider))
            doc['windows'][1]['resets_at'] = iso(T+601)
            self.refresh(provider, doc)
            self.assertIsNone(broker.quota_selection_reason(self.conn, STRICT, provider))
            with patch.object(broker, 'now', return_value=T+601):
                self.assertIsNotNone(broker.quota_selection_reason(self.conn, STRICT, provider))
                with patch.object(broker, 'handle_quota', side_effect=RuntimeError('offline')) as refresh:
                    self.assertFalse(broker.refresh_quota_if_stale(self.conn, provider))
                    refresh.assert_called_once()

    def test_reset_expiry_holds_role_and_reviewer_without_fallback(self):
        iso = lambda n: datetime.datetime.fromtimestamp(n, datetime.timezone.utc).isoformat()
        cases = [('openai-codex', ['Session', 'Weekly'], 'gpt-test', 'claude-test', 'for_anthropic', 'claude-test'),
                 ('anthropic', ['Current session', 'Current week'], 'claude-test', 'gpt-test', 'for_openai-codex', 'gpt-test')]
        for provider, labels, primary, fallback, review_key, author in cases:
            with self.subTest(provider=provider):
                doc = self.document(provider, labels)
                doc['windows'][0]['resets_at'] = iso(T+601)
                self.refresh(provider, doc)
                project = {'id': 'offline', 'roles': {'dev': {'model': primary, 'fallback_model': fallback}}}
                settings = {'quota': STRICT['quota'], 'review': {review_key: [primary, fallback]}}
                route = lambda p: broker.quota_selection_reason(self.conn, settings, p)
                job = {'harness': 'test', 'model': author}
                with patch.object(broker, 'model_allowed', return_value=True), \
                     patch.object(broker, 'handle_quota', side_effect=RuntimeError('offline')):
                    self.assertEqual(common.role_model(project, 'dev', route), primary)
                    self.assertEqual(broker.pick_reviewer(self.conn, settings, project, job)[0], primary)
                    with patch.object(broker, 'now', return_value=T+601):
                        with self.assertRaises(common.ProjectError):
                            common.role_model(project, 'dev', route)
                        selected, skipped = broker.pick_reviewer(self.conn, settings, project, job)
                        self.assertIsNone(selected)
                        self.assertEqual(len(skipped), 1)

    def test_quota_schema_upgrade_preserves_existing_rows(self):
        from proctor.ledger_contract import _normalize
        reference = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(reference.close)
        db.init(reference)
        fresh_schema = _normalize(reference.execute("SELECT sql FROM sqlite_schema WHERE name='quota'").fetchone()[0])
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                conn = sqlite3.connect(':memory:', isolation_level=None)
                self.addCleanup(conn.close)
                conn.row_factory = sqlite3.Row
                constraint = ' CHECK (id = 1)' if legacy else ''
                conn.execute('CREATE TABLE quota (id INTEGER PRIMARY KEY' + constraint + ', ts REAL NOT NULL, '
                             'util_5h REAL, util_7d REAL, status TEXT, overage_status TEXT, source TEXT)')
                conn.execute('INSERT INTO quota VALUES (1, ?, .1, .2, NULL, NULL, ?)', (T, 'gateway'))
                db.init(conn)
                db.init(conn)
                self.assertEqual(_normalize(conn.execute("SELECT sql FROM sqlite_schema WHERE name='quota'").fetchone()[0]), fresh_schema)
                row = conn.execute('SELECT * FROM quota').fetchone()
                self.assertEqual((row['ts'], row['util_5h'], row['util_7d']), (T, .1, .2))
                self.assertIsNotNone(broker.quota_selection_reason(conn, STRICT, 'anthropic'))
                broker.record_quota(conn, [(A+'5h-utilization', '.1'), (A+'7d-utilization', '.2')])
                self.assertIsNone(broker.quota_selection_reason(conn, STRICT, 'anthropic'))

    def test_strict_labels_bounds_duplicates_and_weekly_only(self):
        provider = 'openai-codex'
        self.refresh(provider, self.document(provider, ['Weekly']))
        row = self.conn.execute('SELECT * FROM quota WHERE id=2').fetchone()
        self.assertIsNone(row['util_5h'])
        self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, provider))
        self.assertIsInstance(broker.quota_block_reason(self.conn, {'quota': {'enabled': True}}, provider), broker.QuotaUnknown)
        for labels in (['Session', 'Weekly', 'Session'], ['5h', 'Weekly'], ['Current session', 'Weekly']):
            with self.subTest(labels=labels), self.assertRaises((ValueError, RuntimeError)):
                self.refresh(provider, self.document(provider, labels))
        with self.assertRaises(RuntimeError):
            self.refresh('anthropic', self.document('anthropic', ['Current session', 'Current week', 'Opus week', 'Opus week']))
        for value in (-1, 100.01, True, '2', None, float('nan')):
            doc = self.document(provider, ['Session', 'Weekly'])
            doc['windows'][0]['used_percent'] = value
            with self.subTest(value=value), self.assertRaises((ValueError, RuntimeError)):
                self.refresh(provider, doc)
            self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, provider))

    def test_count_tokens_checks_cached_gate_before_forward(self):
        handler = object.__new__(broker.Gateway)
        raw = b'{"model":"claude-test"}'
        handler.headers = {'content-length': str(len(raw)), 'authorization': 'Bearer worker'}
        handler.rfile = io.BytesIO(raw)
        handler.path = '/v1/messages/count_tokens'
        handler._block = Mock(return_value='blocked')
        handler._forward = Mock(return_value='forwarded')
        token = {'job_id': 'j', 'attempt_id': 'a', 'revoked': False}
        job = {'id': 'j', 'project': 'p', 'current_attempt': 'a', 'state': next(iter(broker.WORKER_STATES)),
               'cancel_requested': False, 'model': 'claude-test'}
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = token
        with patch.object(broker.db, 'job', return_value=job), patch.object(broker, 'load_settings', return_value=STRICT), \
             patch.object(broker, 'load_project', return_value={'id': 'p'}), patch.object(broker, 'model_allowed', return_value=True), \
             patch.object(broker, 'provider_for', return_value='anthropic'), patch.object(broker, 'price_for', return_value={}), \
             patch.object(broker, 'quota_block_reason', return_value='quota blocked') as gate:
            self.assertEqual(handler._post(conn), 'blocked')
        gate.assert_called_once_with(conn, STRICT, 'anthropic')
        handler._forward.assert_not_called()
        handler.rfile = io.BytesIO(raw)
        with patch.object(broker.db, 'job', return_value=job), patch.object(broker, 'load_settings', return_value=STRICT), \
             patch.object(broker, 'load_project', return_value={'id': 'p'}), patch.object(broker, 'model_allowed', return_value=True), \
             patch.object(broker, 'provider_for', return_value='anthropic'), patch.object(broker, 'price_for', return_value={}), \
             patch.object(broker, 'quota_block_reason', return_value=None):
            self.assertEqual(handler._post(conn), 'forwarded')
        handler._forward.assert_called_once_with(conn, job, token, raw, 'claude-test', {}, 0.0, None, counted=False)

    def test_conflicting_duplicate_invalidates_prior_approval(self):
        valid = [(A+'5h-utilization', '0.1'), (A+'7d-utilization', '0.1')]
        self.record('anthropic', valid)
        self.assertIsNone(broker.quota_block_reason(self.conn, STRICT))
        self.record('anthropic', [(A.upper()+'5H-UTILIZATION', '0.99')] + valid)
        self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT))

    def test_codex_swapped_durations_are_bound_not_positional(self):
        self.record('openai-codex', [(C+'primary-used-percent','95'), (C+'primary-window-minutes','10080'),
                                     (C+'secondary-used-percent','10'), (C+'secondary-window-minutes','300')])
        q = self.conn.execute('SELECT * FROM quota WHERE id=2').fetchone()
        self.assertAlmostEqual(q['util_5h'], .1)
        self.assertAlmostEqual(q['util_7d'], .95)
        self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, 'openai-codex'))

    def test_ambiguous_codex_headers_cannot_be_strict_authorization(self):
        for durations in ([], [(C+'primary-window-minutes','300')],
                          [(C+'primary-window-minutes','300'), (C+'secondary-window-minutes','300')],
                          [(C+'primary-window-minutes','999'), (C+'secondary-window-minutes','10080')]):
            with self.subTest(durations=durations):
                self.record('openai-codex', [(C+'primary-used-percent','10'), (C+'secondary-used-percent','10')] + durations)
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, 'openai-codex'))

    def test_invalid_readings_replace_old_approval(self):
        good = [(A+'5h-utilization', '.1'), (A+'7d-utilization', '.1')]
        for bad in ([], [(A+'5h-utilization', 'nan'), good[1]],
                    [(A+'5h-utilization', 'inf'), good[1]],
                    [(A+'5h-utilization', '-0.1'), good[1]],
                    [(A+'5h-utilization', '1.1'), good[1]], [good[0]],
                    [(A+'5h-utilization', 'garbage'), good[1]]):
            with self.subTest(bad=bad):
                self.record('anthropic', good)
                self.assertIsNone(broker.quota_block_reason(self.conn, STRICT))
                self.record('anthropic', bad)
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT))

    def test_valid_codex_and_ambiguous_enabled(self):
        good = [(C+'primary-used-percent', '0'), (C+'secondary-used-percent', '10')]
        self.record('openai-codex', good + [(C+'primary-window-minutes', '300'), (C+'secondary-window-minutes', '10080')])
        self.assertIsNone(broker.quota_block_reason(self.conn, STRICT, 'openai-codex'))
        self.record('openai-codex', good)
        self.assertIsInstance(broker.quota_block_reason(self.conn, {'quota': {'enabled': True}}, 'openai-codex'), broker.QuotaUnknown)
        self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, 'openai-codex'))

    def test_hermes_usage_partial_and_complete(self):
        for provider in ('anthropic', 'openai-codex'):
            labels = ['Current session', 'Current week'] if provider == 'anthropic' else ['Session', 'Weekly']
            for chosen, allowed in [(labels, True), (labels[:1], False)]:
                with self.subTest(provider=provider, labels=chosen):
                    self.refresh(provider, self.document(provider, chosen))
                    self.assertEqual(broker.quota_block_reason(self.conn, STRICT, provider) is None, allowed)

    def test_hermes_bad_response_invalidates_fresh_row(self):
        from types import SimpleNamespace
        good = [(A+'5h-utilization', '.1'), (A+'7d-utilization', '.1')]
        for text in ('not json', '{"windows": []}', '{"windows":[{"label":"session","used_percent":0},{"label":"session","used_percent":99}]}'):
            with self.subTest(text=text):
                self.record('anthropic', good)
                with patch.object(broker.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=text)):
                    with self.assertRaises((ValueError, RuntimeError)):
                        broker.handle_quota(self.conn, None, {'provider': 'anthropic'})
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT))

    def test_hermes_refuses_untrusted_responses(self):
        complete = self.document('anthropic', ['Current session', 'Current week'])
        encoded = json.dumps(complete)
        cases = [(1, encoded), (0, json.dumps({**complete, 'unavailable_reason': 'unavailable'})),
                 (0, encoded.replace('"windows":', '"windows": [], "windows":')),
                 (0, encoded.replace('"used_percent": 0.02', '"used_percent": 99, "used_percent": 0.02', 1)),
                 (0, json.dumps(self.document('anthropic', ['15 days', 'Current week']))),
                 (0, json.dumps(self.document('anthropic', ['7 sessions', 'Current week'])))]
        good = [(A+'5h-utilization', '.1'), (A+'7d-utilization', '.1')]
        for rc, text in cases:
            with self.subTest(text=text, rc=rc):
                self.record('anthropic', good)
                with patch.object(broker.subprocess, 'run', return_value=SimpleNamespace(returncode=rc, stdout=text)):
                    with self.assertRaises((ValueError, RuntimeError)):
                        broker.handle_quota(self.conn, None, {'provider':'anthropic'})
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT))

    def test_supported_explicit_hermes_labels(self):
        for provider, labels in [('anthropic', ['Current session', 'Current week']),
                                 ('openai-codex', ['Session', 'Weekly'])]:
            with self.subTest(provider=provider):
                self.refresh(provider, self.document(provider, labels))
                self.assertIsNone(broker.quota_block_reason(self.conn, STRICT, provider))

    def test_hermes_valid_write_once_and_subprocess_failure_invalidates(self):
        import json
        from types import SimpleNamespace
        complete = self.document('anthropic', ['Current session', 'Current week'])
        statements = []
        self.conn.set_trace_callback(statements.append)
        with patch.object(broker.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(complete))):
            broker.handle_quota(self.conn, None, {'provider':'anthropic'})
        writes = [s for s in statements if s.startswith('INSERT INTO quota(')]
        self.assertEqual(len(writes), 1)
        self.assertIsNone(broker.quota_block_reason(self.conn, STRICT))
        with patch.object(broker.subprocess, 'run', side_effect=TimeoutError('unavailable')):
            with self.assertRaises(TimeoutError):
                broker.handle_quota(self.conn, None, {'provider':'anthropic'})
        self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT))

    def test_partial_quota_usage_display_is_safe(self):
        import argparse
        import io
        from contextlib import redirect_stdout
        from proctor import commands
        settings = {'budget': {'per_day_usd': 10, 'per_month_usd': 20, 'per_task_usd': 1}, 'quota': STRICT['quota']}
        for partial, expected in [([(A+'5h-utilization', '.1')], '5h 10%, 7d ?'),
                                  ([(A+'7d-utilization', '.2')], '5h ?, 7d 20%')]:
            with self.subTest(partial=partial):
                self.record('anthropic', partial)
                output = io.StringIO()
                with patch.object(commands, 'load_settings', return_value=settings), redirect_stdout(output):
                    commands.cmd_usage(argparse.Namespace(json=False), self.conn)
                self.assertIn(expected, output.getvalue())
                self.assertIn('invalid', output.getvalue())

    def test_codex_duplicate_low_last_and_bad_percentage_block(self):
        base = [(C+'primary-used-percent','10'), (C+'secondary-used-percent','10'),
                (C+'primary-window-minutes','300'), (C+'secondary-window-minutes','10080')]
        for headers in ([(C+'PRIMARY-USED-PERCENT','99')] + base,
                        base + [(C+'SECONDARY-WINDOW-MINUTES','10080')],
                        [(C+'primary-used-percent','nan')] + base[1:],
                        [(C+'primary-used-percent','101')] + base[1:]):
            with self.subTest(headers=headers):
                self.record('openai-codex', headers)
                self.assertIsNotNone(broker.quota_block_reason(self.conn, STRICT, 'openai-codex'))
