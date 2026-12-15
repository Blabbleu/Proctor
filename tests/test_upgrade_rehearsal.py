"""Operator rehearsal integration; it never targets an existing installation."""
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UpgradeRehearsalTest(unittest.TestCase):
    def test_rehearsal_retains_same_ledger_and_admissions(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py')],
                                text=True, capture_output=True, timeout=180, env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['forward'], 'updated')
        self.assertEqual(report['reverse'], 'updated')
        self.assertNotEqual(report['old_release'], report['new_release'])
        self.assertNotEqual(report['first_job'], report['post_reverse_job'])
        self.assertTrue(report['same_ledger'])
        self.assertTrue(report['planner_retained'])
        self.assertEqual(report['post_reverse_state'], 'queued')
        root = Path(report['artifact_root'])
        self.assertEqual(root.parent, Path(tmp).resolve())
        self.assertTrue((root / 'summary.json').is_file())
        self.assertEqual(json.loads((root / 'preflight.json').read_text())['status'], 'compatible')
        self.assertEqual(json.loads((root / 'busy-preflight.json').read_text())['status'], 'busy')
        planner = json.loads((root / 'state/orch/example/state.json').read_text())
        self.assertEqual(planner['handled'][report['first_job']]['outcome'], 'cancelled')
        ledger = root / 'state/db/proctor.db'
        with closing(sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('pragma journal_mode').fetchone()[0], 'wal')
            self.assertEqual(dict(conn.execute('select id,state from jobs')), {
                report['first_job']: 'cancelled', report['post_reverse_job']: 'queued'})
            self.assertEqual(conn.execute('pragma integrity_check').fetchone()[0], 'ok')


if __name__ == '__main__':
    unittest.main()
