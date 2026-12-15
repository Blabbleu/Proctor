import sqlite3
import unittest
from unittest.mock import patch
from typing import Any

from proctor import orch


class ResearchQuotaIsolation(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('CREATE TABLE quota (id INTEGER, ts REAL, util_5h REAL, util_7d REAL, status TEXT, source TEXT)')
        self.settings = {'quota': {'enabled': True}, 'budget': {}}
        self.p: dict[str, Any] = {'enabled': True, 'roles': {'research': {'model': 'gpt-6.1-terra', 'fallback_model': 'claude-sonnet'}},
                  'orchestrator': {'research_role': 'research', 'research_tasks_per_night': 0,
                                   'max_tasks_per_day': 4, 'max_open_reviews': 4,
                                   'day_gap_hours': 0, 'night': '23:00-05:00'}}
        self.st = {'submitted': [], 'decisions_sha': None, 'last_wake': 0, 'enabled_at': 0}
        self.store = type('Store', (), {'read': lambda self, _: ''})()
        self.patches = [patch.object(orch, 'BranchView', return_value=None),
                        patch.object(orch, 'Store', return_value=self.store),
                        patch.object(orch, 'resolve_model', side_effect=lambda p, model=None: model or 'mock'),
                        patch.object(orch, 'active_job', return_value=None),
                        patch.object(orch, 'open_reviews', return_value=[]),
                        patch.object(orch, 'needs_review', return_value=['review-1']),
                        patch.object(orch, 'research_capacity', return_value=(True, '', None))]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.conn.close)

    def analyze(self):
        return orch.analyze(self.conn, self.settings, 'test', self.p, self.st)

    def test_disabled_research_does_not_hide_main_or_review(self):
        result = self.analyze()
        self.assertIsNone(result['rcap'])
        self.assertTrue(result['cap']['ok'])
        self.assertEqual(result['review'], ['review-1'])
        self.assertIn('review', result['needs'])
        self.assertIn('plan', result['needs'])

    def test_enabled_unknown_quota_holds_only_research_with_full_capacity(self):
        self.p['orchestrator']['research_tasks_per_night'] = 1
        result = self.analyze()
        self.assertTrue(result['cap']['ok'])
        self.assertEqual(result['review'], ['review-1'])
        self.assertIn('review', result['needs'])
        self.assertIn('plan', result['needs'])
        self.assertNotIn('research', result['needs'])
        cap = result['rcap']
        self.assertEqual(set(cap), set(result['cap']))
        self.assertEqual(cap['lane'], 'research')
        self.assertEqual(cap['model'], 'gpt-6.1-terra')
        self.assertFalse(cap['ok'])
        self.assertTrue(any('quota' in reason.lower() for reason in cap['reasons']))

    def test_healthy_network_main_stays_eligible_with_unknown_research(self):
        self.p['orchestrator']['research_tasks_per_night'] = 1
        from proctor.common import now
        self.conn.execute('INSERT INTO quota VALUES (?, ?, ?, ?, ?, ?)',
                          (1, now(), 0.1, 0.1, 'allowed', 'synthetic'))
        with patch.object(orch, 'resolve_model', side_effect=lambda p, model=None: model or 'claude-sonnet'):
            with patch.object(orch, 'remaining_allowance', return_value=(1, {'day': 1, 'month': 1})):
                result = self.analyze()
        self.assertTrue(result['cap']['ok'], result['cap']['reasons'])
        self.assertFalse(result['rcap']['ok'])
        self.assertEqual(result['rcap']['model'], 'gpt-6.1-terra')
        self.assertIn('plan', result['needs'])
        self.assertIn('review', result['needs'])

    def test_high_unbound_primary_never_selects_healthy_fallback(self):
        self.p['orchestrator']['research_tasks_per_night'] = 1
        from proctor.common import now
        for row in ((1, now(), 0.1, 0.1, 'allowed', 'synthetic'),
                    (2, now(), 0.95, 0.1, 'allowed', 'synthetic')):
            self.conn.execute('INSERT INTO quota VALUES (?, ?, ?, ?, ?, ?)', row)
        with patch.object(orch, 'remaining_allowance', return_value=(1, {'day': 1, 'month': 1})):
            result = self.analyze()
        self.assertFalse(result['rcap']['ok'])
        self.assertEqual(result['rcap']['model'], 'gpt-6.1-terra')
        self.assertIn('refusing fallback', ' '.join(result['rcap']['reasons']))
        self.assertIn('review', result['needs'])

    def test_unrelated_project_error_propagates(self):
        self.p['orchestrator']['research_tasks_per_night'] = 1
        with patch.object(orch.common, 'role_model', side_effect=orch.ProjectError('bad config')):
            with self.assertRaisesRegex(orch.ProjectError, 'bad config'):
                self.analyze()

    def test_enabled_healthy_research_keeps_primary(self):
        self.p['orchestrator']['research_tasks_per_night'] = 1
        with patch.object(orch, 'quota_selection_reason', return_value=None), patch.object(orch, 'quota_block_reason', return_value=None):
            with patch.object(orch, 'remaining_allowance', return_value=(1, {'day': 1, 'month': 1})):
                result = self.analyze()
        self.assertTrue(result['rcap']['ok'])
        self.assertEqual(result['rcap']['model'], 'gpt-6.1-terra')
        self.assertIn('research', result['needs'])


if __name__ == '__main__':
    unittest.main()
