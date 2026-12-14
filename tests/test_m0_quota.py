import sqlite3
import unittest
from unittest.mock import patch

from proctor import broker, db

T = 1_800_000_000.0

class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.clock = patch.object(broker, 'now', return_value=T)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.addCleanup(self.conn.close)
        self.settings = {'quota': {'enabled': True, 'require_fresh': True}}

    def row(self, provider, ts=T, u5=0.0, u7=0.0, status=None):
        self.conn.execute('INSERT OR REPLACE INTO quota(id,ts,util_5h,util_7d,status,source) VALUES (?,?,?,?,?,?)', (broker.QUOTA_ROW[provider], ts, u5, u7, status, 'synthetic'))

    def test_freshness_completeness_and_boundaries(self):
        for p in ('anthropic', 'openai-codex'):
            with self.subTest(provider=p):
                self.assertTrue(broker.quota_block_reason(self.conn, self.settings, p))
                for ts, u5, u7 in [(T-601, .1, .1), (T+1, .1, .1), (T, None, .1), (T, .1, None), (T, -0.01, .1), (T, .1, 1.01), (T, float('inf'), .1), (T, .1, float('-inf'))]:
                    self.row(p, ts, u5, u7)
                    self.assertTrue(broker.quota_block_reason(self.conn, self.settings, p), (p, ts, u5, u7))
                for ts, u5, u7 in [(T, 0., 0.), (T-600, .1, .1)]:
                    self.row(p, ts, u5, u7)
                    self.assertIsNone(broker.quota_block_reason(self.conn, self.settings, p))
                for u5, u7 in [(.85, 0.), (0., .90)]:
                    self.row(p, T, u5, u7)
                    self.assertTrue(broker.quota_block_reason(self.conn, self.settings, p))
                self.row(p, status='rejected')
                self.assertTrue(broker.quota_block_reason(self.conn, self.settings, p))

    def test_bad_caps_block(self):
        self.row('anthropic')
        for key in ('max_5h', 'max_7d'):
            for cap in (-.1, 1.1, float('nan'), float('inf'), '0.9', True, None):
                self.settings['quota'][key] = cap
                self.assertTrue(broker.quota_block_reason(self.conn, self.settings), (key, cap))
            self.settings['quota'].pop(key)
        self.settings['quota']['max_5h'] = 0
        self.assertTrue(broker.quota_block_reason(self.conn, self.settings))

    def test_failed_reviewer_refresh_does_not_admit_stale_low(self):
        self.row('anthropic', T-601, .1, .1)
        self.settings['review'] = {'for_openai-codex': ['claude-sonnet-5-5']}
        with patch.object(broker, 'handle_quota', side_effect=RuntimeError('offline')) as refresh, patch.object(broker, 'model_allowed', return_value=True):
            model, skipped = broker.pick_reviewer(self.conn, self.settings, {'id': 'synthetic'}, {'harness': 'codex', 'model': 'gpt-6-luna'})
        self.assertIsNone(model)
        self.assertTrue(skipped)
        refresh.assert_called_once()

    def test_refresh_invalid_rows_and_admit_only_after_valid_update(self):
        for ts, u5, u7 in [(T+1, .1, .1), (T, None, .1), (T, .1, 2), (T-601, .1, .1)]:
            with self.subTest(ts=ts, u5=u5, u7=u7):
                self.row('anthropic', ts, u5, u7)
                def update(conn, req, payload):
                    self.row('anthropic', T, 0., 0.)
                with patch.object(broker, 'handle_quota', side_effect=update) as refresh:
                    self.assertTrue(broker.refresh_quota_if_stale(self.conn, 'anthropic', require_fresh=True))
                    refresh.assert_called_once()
                self.assertIsNone(broker.quota_block_reason(self.conn, self.settings))
        with patch.object(broker, 'handle_quota', side_effect=AssertionError('external call')):
            self.assertFalse(broker.refresh_quota_if_stale(self.conn, 'anthropic', require_fresh=True))

    def test_refresh_return_without_valid_row_still_blocks(self):
        self.row('anthropic', T-601, .1, .1)
        self.settings['review'] = {'for_openai-codex': ['claude-sonnet-5-5']}
        with patch.object(broker, 'handle_quota', return_value=None), patch.object(broker, 'model_allowed', return_value=True):
            model, _ = broker.pick_reviewer(self.conn, self.settings, {'id': 'synthetic'}, {'harness': 'codex', 'model': 'gpt-6-luna'})
        self.assertIsNone(model)

    def test_invalid_timestamp_and_numeric_types(self):
        for ts in (-1, float('inf'), 'invalid'):
            self.row('anthropic', ts)
            self.assertTrue(broker.quota_block_reason(self.conn, self.settings))
        for val in (float('nan'), 'invalid', 1.01, -0.01):
            self.row('anthropic', T, val, 0.)
            self.assertTrue(broker.quota_block_reason(self.conn, self.settings))
        self.row('anthropic')
        self.settings['quota']['max_7d'] = 10**1000
        self.assertTrue(broker.quota_block_reason(self.conn, self.settings))

    def test_disabled_preserves_offline_predicate(self):
        self.settings['quota']['enabled'] = False
        self.assertIsNone(broker.quota_block_reason(self.conn, self.settings))
