"""Offline advisory freshness and legacy ledger compatibility regressions."""
import sqlite3
import unittest
from unittest.mock import patch

from proctor import broker, db

T = 1800000000.0
STRICT = {'quota': {'enabled': True, 'require_fresh': True}}
A = 'anthropic-ratelimit-unified-'
C = 'x-codex-'


class CompatibilityFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        clock = patch.object(broker, 'now', return_value=T)
        clock.start()
        self.addCleanup(clock.stop)

    def headers(self, provider):
        if provider == 'anthropic':
            return [(A+'5h-utilization', '.02'), (A+'7d-utilization', '.03'), (A+'status', 'allowed')]
        return [(C+'primary-used-percent', '2'), (C+'secondary-used-percent', '3'),
                (C+'primary-window-minutes', '300'), (C+'secondary-window-minutes', '10080')]

    def test_legacy_schema(self):
        self.assertEqual([r[1] for r in self.conn.execute('pragma table_info(quota)')],
                         ['id', 'ts', 'util_5h', 'util_7d', 'status', 'overage_status', 'source'])

    def test_age_and_observed_at_do_not_rejuvenate(self):
        for provider in ('anthropic', 'openai-codex'):
            for extra, observed, allowed, timestamp in [
                ([('Age', '0')], None, True, T),
                ([('Age', '599')], None, True, T-599),
                ([('Age', '900')], None, False, T-900),
                ([('Age', '0'), ('age', '900')], None, False, T),
                ([('Age', 'bad')], None, False, T),
                ([('Age', None)], None, False, T),
                ([], T-900, False, T-900),
                ([], T+1, False, T+1),
            ]:
                with self.subTest(provider=provider, extra=extra, observed=observed):
                    broker.record_quota(self.conn, self.headers(provider), provider=provider)
                    broker.record_quota(self.conn, self.headers(provider)+extra, provider=provider, observed_at=observed)
                    row = self.conn.execute('select * from quota where id=?', (broker.QUOTA_ROW[provider],)).fetchone()
                    self.assertEqual(row['ts'], timestamp)
                    self.assertEqual(broker.quota_selection_reason(self.conn, STRICT, provider) is None, allowed)
                    if not allowed:
                        self.assertIsNotNone(broker.quota_block_reason(self.conn, {'quota': {'enabled': True}}, provider))

    def test_header_reset_must_outlast_freshness(self):
        for provider, key in [('anthropic', A+'5h-reset'), ('openai-codex', C+'primary-reset-at')]:
            for deadline, allowed in [(T-1, False), (T+10, False), (T+600, False), (T+601, True)]:
                with self.subTest(provider=provider, deadline=deadline):
                    broker.record_quota(self.conn, self.headers(provider)+[(key, str(int(deadline)))], provider=provider)
                    self.assertEqual(broker.quota_selection_reason(self.conn, STRICT, provider) is None, allowed)

    def test_relative_codex_reset_uses_effective_observation_time(self):
        provider = 'openai-codex'
        key = C+'primary-reset-after-seconds'
        for value, allowed in [('599', False), ('600', False), ('601', True), ('-1', False), ('bad', False)]:
            with self.subTest(value=value):
                broker.record_quota(self.conn, self.headers(provider)+[('Age', '10'), (key, value)], provider=provider)
                self.assertEqual(broker.quota_selection_reason(self.conn, STRICT, provider) is None, allowed)

    def test_legacy_unverified_gateway_rows_do_not_authorize(self):
        self.conn.execute("INSERT INTO quota VALUES (1, ?, .02, .03, 'allowed', NULL, 'gateway')", (T,))
        self.assertIsNotNone(broker.quota_selection_reason(self.conn, STRICT, 'anthropic'))
        broker.record_quota(self.conn, self.headers('anthropic'))
        self.assertIsNone(broker.quota_selection_reason(self.conn, STRICT, 'anthropic'))


if __name__ == '__main__':
    unittest.main()
