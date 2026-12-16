"""Focused historical pair controls; no full Git history required."""
import importlib.util
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('upgrade_rehearsal', ROOT / 'examples/upgrade_rehearsal.py')
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)


class HistoricalPairTest(unittest.TestCase):
    def test_all_attempts_require_one_matching_release_event(self):
        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.executescript('CREATE TABLE attempts (id TEXT, job_id TEXT);'
                           'CREATE TABLE events (job_id TEXT, kind TEXT, data TEXT);')
        conn.executemany('INSERT INTO attempts VALUES (?,?)', [('a1', 'job'), ('a2', 'job')])
        conn.executemany('INSERT INTO events VALUES (?,?,?)', [
            ('job', 'runtime', '{"attempt":"a1","release_sha256":"expected"}'),
            ('job', 'runtime', '{"attempt":"a2","release_sha256":"expected"}')])
        self.assertEqual(rehearsal.verify_attempt_releases(conn, 'job', 'expected'), ['a1', 'a2'])
        conn.execute("UPDATE events SET data='{\"attempt\":\"a2\",\"release_sha256\":\"wrong\"}' WHERE data LIKE '%a2%'")
        with self.assertRaisesRegex(RuntimeError, 'attempt release'):
            rehearsal.verify_attempt_releases(conn, 'job', 'expected')
        conn.execute("DELETE FROM events WHERE data LIKE '%a2%'")
        with self.assertRaisesRegex(RuntimeError, 'attempt release'):
            rehearsal.verify_attempt_releases(conn, 'job', 'expected')
        conn.execute("INSERT INTO events SELECT * FROM events")
        with self.assertRaisesRegex(RuntimeError, 'attempt release'):
            rehearsal.verify_attempt_releases(conn, 'job', 'expected')

    def test_historical_flag_rejects_missing_history_outside_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            repo.mkdir()
            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            code = ("import importlib.util,sys; "
                    "s=importlib.util.spec_from_file_location('rehearsal',sys.argv[1]); "
                    "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                    "m.ROOT=__import__('pathlib').Path(sys.argv[2]); "
                    "sys.path.insert(0,sys.argv[3]); "
                    "sys.argv=['rehearsal','--real-startup-checked','--historical-pair']; m.main()")
            result = subprocess.run([sys.executable, '-B', '-c', code,
                                     str(ROOT / 'examples/upgrade_rehearsal.py'), str(repo), str(ROOT)],
                                    cwd=tmp, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('historical Git objects missing or unavailable', result.stderr)
            self.assertEqual(result.stdout.strip(), '')

    def test_missing_history_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / 'repo'
            repo.mkdir()
            subprocess.run(['git', 'init', '-q', str(repo)], check=True)
            with self.assertRaisesRegex(RuntimeError, 'historical.*(missing|unavailable)'):
                rehearsal.load_historical_pair(repo, Path(tmp) / 'old', Path(tmp) / 'new')
            self.assertFalse((Path(tmp) / 'old').exists())
            self.assertFalse((Path(tmp) / 'new').exists())
