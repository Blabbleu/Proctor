"""Focused historical pair controls; no full Git history required."""
import importlib.util
import shutil
from pathlib import Path
import tomllib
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
    def test_fixture_settings_include_runner_overrides_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.toml'
            shutil.copyfile(ROOT / 'config/settings.toml', path)
            expected = tomllib.loads(path.read_text())
            expected['runner'] = {'uid': 12345, 'min_free_disk_gb': 0.001}
            expected['harness'] = {'claude_binary': '/nonexistent/claude'}
            rehearsal.prepare_fixture_settings(path, 12345)
            self.assertEqual(tomllib.loads(path.read_text()), expected)

    def test_installed_policy_is_single_project_and_tracks_settings(self):
        from proctor import project_update
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            etc, state = base / 'etc', base / 'state'
            shutil.copytree(ROOT / 'config', etc)
            state.mkdir()
            projects, settings = project_update.effective(ROOT / 'proctor', etc, state)
            expected = project_update.fingerprint([projects['example'], settings])
            read = rehearsal.installed_policy
            self.assertEqual(read(project_update, ROOT / 'proctor', etc, state), expected)
            with (etc / 'settings.toml').open('a') as f:
                f.write('\n[runner]\nuid = 12345\n')
            self.assertNotEqual(read(project_update, ROOT / 'proctor', etc, state), expected)
            (etc / 'projects/unregistered').mkdir()
            with self.assertRaisesRegex(RuntimeError, 'policy'):
                read(project_update, ROOT / 'proctor', etc, state)

    def test_final_check_rechecks_both_jobs_against_pinned_policy(self):
        import json
        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.executescript('CREATE TABLE attempts (id TEXT, job_id TEXT);'
                           'CREATE TABLE events (job_id TEXT, kind TEXT, data TEXT);')
        for job, attempt, release in [('first', 'a1', 'new'), ('second', 'a2', 'old')]:
            conn.execute('INSERT INTO attempts VALUES (?,?)', (attempt, job))
            conn.execute('INSERT INTO events VALUES (?,?,?)',
                         (job, 'runtime', json.dumps({'attempt': attempt, 'release_sha256': release,
                                                       'policy_sha256': 'pinned'})))
        check = rehearsal.verify_final_attempts
        jobs = [('first', 'new'), ('second', 'old')]
        self.assertEqual(check(conn, jobs, 'pinned'), {'first': ['a1'], 'second': ['a2']})
        conn.execute('UPDATE events SET data=? WHERE job_id=?',
                     (json.dumps({'attempt': 'a1', 'release_sha256': 'new',
                                  'policy_sha256': 'drift'}), 'first'))
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            check(conn, jobs, 'pinned')
        conn.execute('UPDATE events SET data=? WHERE job_id=?',
                     (json.dumps({'attempt': 'a1', 'release_sha256': 'new',
                                  'policy_sha256': 'pinned'}), 'first'))
        conn.execute('UPDATE events SET data=? WHERE job_id=?',
                     (json.dumps({'attempt': 'a2', 'release_sha256': 'old',
                                  'policy_sha256': 'drift'}), 'second'))
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            check(conn, jobs, 'pinned')

    def test_each_attempt_requires_the_pinned_policy(self):
        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.executescript('CREATE TABLE attempts (id TEXT, job_id TEXT);'
                           'CREATE TABLE events (job_id TEXT, kind TEXT, data TEXT);')
        conn.executemany('INSERT INTO attempts VALUES (?,?)', [(x, 'job') for x in ('a1', 'a2', 'a3')])
        import json
        def event(attempt, policy):
            return ('job', 'runtime', json.dumps({'attempt': attempt, 'release_sha256': 'release',
                                                   'policy_sha256': policy}))
        conn.executemany('INSERT INTO events VALUES (?,?,?)',
                         [event('a1', 'policy'), event('a2', 'drift'), event('a3', 'policy')])
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy')
        conn.execute('DELETE FROM events WHERE data LIKE ?', ('%"attempt": "a2"%',))
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy')
        conn.execute('INSERT INTO events VALUES (?,?,?)', event('a2', 'policy'))
        self.assertEqual(rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy'), ['a1', 'a2', 'a3'])
        conn.execute('UPDATE events SET data=? WHERE data LIKE ?',
                     ('{"attempt":"a2","release_sha256":"release"}', '%"attempt": "a2"%'))
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy')
        conn.execute('UPDATE events SET data=? WHERE data LIKE ?',
                     (event('a2', 'policy')[2], '%"attempt":"a2"%'))
        self.assertEqual(rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy'), ['a1', 'a2', 'a3'])
        conn.execute('INSERT INTO events VALUES (?,?,?)', event('a2', 'policy'))
        with self.assertRaisesRegex(RuntimeError, 'attempt.*policy'):
            rehearsal.verify_attempt_releases(conn, 'job', 'release', 'policy')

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
        conn.execute("UPDATE events SET data='{\"attempt\":\"a2\",\"release_sha256\":\"wrong\"}' WHERE data LIKE '%\"attempt\":\"a2\"%'")
        with self.assertRaisesRegex(RuntimeError, 'attempt release'):
            rehearsal.verify_attempt_releases(conn, 'job', 'expected')
        conn.execute("DELETE FROM events WHERE data LIKE '%\"attempt\":\"a2\"%'")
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
