"""Operator rehearsal integration; it never targets an existing installation."""
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UpgradeRehearsalTest(unittest.TestCase):
    def test_real_startup_checked_handoff_cleanup_failure_prevents_success(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        code = '''
import contextlib, runpy, sys
sys.path.insert(0, sys.argv[1])
import upgrade_probe
original = upgrade_probe.checked_context
@contextlib.contextmanager
def failing_cleanup(*args):
    with original(*args) as hooks:
        yield hooks
    raise RuntimeError("injected cleanup failure")
upgrade_probe.checked_context = failing_cleanup
script = sys.argv[2]
sys.argv = [script, "--real-startup-checked"]
runpy.run_path(script, run_name="__main__")
'''
        result = subprocess.run(
            [sys.executable, '-B', '-c', code, str(ROOT / 'examples'),
             str(ROOT / 'examples/upgrade_rehearsal.py')], text=True, capture_output=True,
            timeout=180, env=dict(os.environ, TMPDIR=tmp))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('injected cleanup failure', result.stderr)
        self.assertEqual(result.stdout.strip(), '')
        roots = list(Path(tmp).glob('proctor-upgrade-rehearsal-*'))
        self.assertEqual(len(roots), 1)
        self.assertFalse((roots[0] / 'summary.json').exists())
        self.assertEqual(len(list((roots[0] / 'backups').glob('update-*/receipt.json'))), 2)

    def test_real_startup_checked_pending_notification_holds_reversal(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'),
             '--real-startup-checked', '--notify-first'],
            text=True, capture_output=True, timeout=180, env=dict(os.environ, TMPDIR=tmp))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), '')
        roots = list(Path(tmp).glob('proctor-upgrade-rehearsal-*'))
        self.assertEqual(len(roots), 1, result.stderr)
        root = roots[0]
        self.assertFalse((root / 'summary.json').exists())
        plan = json.loads((root / 'reverse-preflight.json').read_text())
        self.assertEqual(plan['status'], 'busy')
        self.assertGreater(plan['busy']['pending_outbox'], 0)
        self.assertEqual(len(list((root / 'backups').glob('update-*/receipt.json'))), 1)
        with closing(sqlite3.connect((root / 'state/db/proctor.db').as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertGreater(conn.execute("select count(*) from outbox where status='pending'").fetchone()[0], 0)
            self.assertEqual(conn.execute('select stage,status from checks order by stage').fetchall(),
                             [('baseline', 'pass'), ('validate-r0', 'pass')])

    def test_real_startup_checked_failed_candidate_holds_without_reverse(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'),
             '--real-startup-checked', '--fail-candidate-check'],
            text=True, capture_output=True, timeout=180, env=dict(os.environ, TMPDIR=tmp))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), '')
        roots = list(Path(tmp).glob('proctor-upgrade-rehearsal-*'))
        self.assertEqual(len(roots), 1, result.stderr)
        root = roots[0]
        self.assertFalse((root / 'summary.json').exists())
        self.assertEqual(len(list((root / 'backups').glob('update-*/receipt.json'))), 1)
        with closing(sqlite3.connect((root / 'state/db/proctor.db').as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('select state from jobs').fetchall(), [('failed',)])
            self.assertEqual(conn.execute('select stage,status from checks order by stage').fetchall(),
                             [('baseline', 'pass'), ('validate-r0', 'fail')])
            self.assertEqual(conn.execute('pragma integrity_check').fetchone()[0], 'ok')

    def test_real_startup_checked_handoff_and_jobs_on_same_ledger(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'), '--real-startup-checked'],
            text=True, capture_output=True, timeout=180, env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report['forward'], report['repeat'], report['reverse']),
                         ('updated', 'current', 'updated'))
        self.assertTrue(report['same_ledger'])
        self.assertTrue(report['first_job_history_retained'])
        self.assertTrue(report['planner_retained'])
        self.assertTrue(report['cap_refused'])
        self.assertEqual(len(report['handoffs']), 2)
        for handoff in report['handoffs']:
            self.assertEqual(set(handoff['children']), {'supervisor', 'broker'})
            self.assertTrue(all(child['exited'] and isinstance(child['exit_code'], int)
                                for child in handoff['children'].values()))
            self.assertEqual(handoff['ledger'], report['ledger'])
        self.assertTrue(report['pre_reverse_recovery_healthy'])
        self.assertEqual(len(report['generations']), 4)
        old_hash = report['old_commands_sha256']
        new_hash = report['new_commands_sha256']
        self.assertNotEqual(old_hash, new_hash)
        for generation, expected, expected_release in zip(
                report['generations'], (old_hash, new_hash, new_hash, old_hash),
                (report['old_release'], report['new_release'], report['new_release'], report['old_release'])):
            self.assertEqual(set(generation), {'supervisor', 'broker'})
            for child in generation.values():
                self.assertEqual(child['package_identity'], expected_release)
                self.assertEqual(child['cli_fenced'], generation in report['generations'][1:2] + report['generations'][3:4])
                self.assertEqual(child['commands_sha256'], expected)
                self.assertEqual(child['ledger'], report['ledger'])
                self.assertTrue(child['exited'])
                self.assertIsInstance(child['exit_code'], int)
        self.assertTrue(report['probe_cleanup_complete'])
        for key in ('first_checks', 'post_reverse_checks'):
            checks = report[key]
            self.assertEqual(checks['baseline']['commit_sha'], checks['base_commit'])
            self.assertEqual(checks['candidate']['commit_sha'], checks['candidate_commit'])
            self.assertEqual(checks['baseline']['status'], 'pass')
            self.assertEqual(checks['candidate']['status'], 'pass')
            self.assertNotEqual(checks['base_commit'], checks['candidate_commit'])
        root = Path(report['artifact_root'])
        self.assertEqual(json.loads((root / 'summary.json').read_text()), report)
        self.assertNotIn('package_provenance', report)
        self.assertIn('policy_sha256', report)
        self.assertIn('attempt_releases', report)
        from proctor import project_update
        projects, settings = project_update.effective(root / 'live/proctor', root / 'etc', root / 'state')
        self.assertEqual(set(projects), {'example'})
        policy = project_update.fingerprint([projects['example'], settings])
        self.assertEqual(report['policy_sha256'], policy)
        with closing(sqlite3.connect((root / 'state/db/proctor.db').as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 2)
            self.assertEqual(conn.execute("select count(*) from events where kind='error'").fetchone()[0], 0)
            self.assertEqual(conn.execute('pragma integrity_check').fetchone()[0], 'ok')
            for job, release in ((report['first_job'], report['new_release']),
                                 (report['post_reverse_job'], report['old_release'])):
                attempts = [row[0] for row in conn.execute(
                    'SELECT id FROM attempts WHERE job_id=? ORDER BY id', (job,))]
                events = [json.loads(row[0]) for row in conn.execute(
                    "SELECT data FROM events WHERE job_id=? AND kind='runtime'", (job,))]
                self.assertTrue(attempts)
                self.assertEqual(len(events), len(attempts))
                self.assertEqual(sorted(event['attempt'] for event in events), attempts)
                for event in events:
                    self.assertEqual(event['policy_sha256'], policy)
                    self.assertEqual(event['release_sha256'], release)
                self.assertEqual(report['attempt_releases'][job],
                                 {'release_sha256': release, 'policy_sha256': policy, 'attempts': attempts})

    def test_real_healthy_process_upgrade_repeat_and_reversal(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'), '--real-startup-healthy'],
            text=True, capture_output=True, timeout=120, env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report['forward'], report['repeat'], report['reverse']),
                         ('updated', 'current', 'updated'))
        self.assertEqual(report['cli_versions'], [report['old_release'], report['new_release'], report['old_release']])
        self.assertEqual(report['cli_during_start'], [75, 75])
        self.assertEqual(report['admission_during_start'], [75, 75])
        self.assertEqual(report['admission_before_children'], [75, 75])
        self.assertEqual(report['partial_admissions'], [75, 75])
        self.assertEqual(report['fence_counts_during_start'], [9, 9])
        self.assertEqual(report['fence_count_after'], 0)
        self.assertEqual(report['ledger_before'], report['ledger_after'])
        self.assertTrue(report['ledger_unchanged'])
        root = Path(report['artifact_root'])
        self.assertEqual(root.parent, Path(tmp).resolve())
        receipts = list((root / 'backups').glob('update-*/receipt.json'))
        self.assertEqual(len(receipts), 2)
        self.assertEqual([json.loads(p.read_text())['status'] for p in receipts], ['updated', 'updated'])
        with closing(sqlite3.connect((root / 'state/db/proctor.db').as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(len(report['generations']), 3)
        for i, generation in enumerate(report['generations']):
            self.assertEqual(set(generation), {'supervisor', 'broker'})
            self.assertFalse(generation['supervisor']['startup_hold'])
            self.assertGreater(generation['supervisor']['inventory_lookups'], 0)
            for role, child in generation.items():
                self.assertEqual(child['ledger'], report['ledger'])
                self.assertEqual(child['transport_blocked'], ['socket', 'subprocess'])
                self.assertTrue(child['module'].startswith(report['live_package'] + '/'))
                self.assertTrue(child['exited'])
                self.assertIsInstance(child['exit_code'], int)
                self.assertEqual(child['commands_sha256'], report['new_commands_sha256'] if i == 1 else report['old_commands_sha256'])
        for role in ('supervisor', 'broker'):
            self.assertEqual(len({generation[role]['pid'] for generation in report['generations']}), 3)

    def test_real_fenced_startup_holds_when_docker_inventory_is_unavailable(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'), '--real-startup-probe'],
            text=True, capture_output=True, timeout=120, env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['outcome'], 'hold')
        self.assertIn('new runtime not healthy', report['error'])
        self.assertEqual(report['receipt_status'], 'hold')
        self.assertEqual(report['cli_during_start'], 75)
        self.assertEqual(report['cli_after_hold'], 75)
        self.assertEqual(report['fence_count'], 9)
        self.assertEqual(report['repeat'], 'current')
        self.assertTrue(report['early_refusal'])
        self.assertEqual(report['health_reason'], 'supervisor inventory hold')
        self.assertEqual(report['generations'][0]['supervisor']['commands_sha256'], report['old_commands_sha256'])
        self.assertEqual(report['generations'][1]['supervisor']['commands_sha256'], report['new_commands_sha256'])
        self.assertNotEqual(report['old_commands_sha256'], report['new_commands_sha256'])
        self.assertEqual(len(report['generations']), 2)
        for generation in report['generations']:
            self.assertEqual(set(generation), {'supervisor', 'broker'})
            for child in generation.values():
                self.assertEqual(child['ledger'], report['ledger'])
                self.assertEqual(child['transport_blocked'], ['socket', 'subprocess'])
                self.assertTrue(child['module'].startswith(report['live_package'] + '/'))
                self.assertTrue(child['exited'])
            self.assertTrue(generation['supervisor']['startup_hold'])
        self.assertNotEqual(report['generations'][0]['supervisor']['pid'],
                            report['generations'][1]['supervisor']['pid'])
        self.assertNotEqual(report['generations'][0]['broker']['pid'],
                            report['generations'][1]['broker']['pid'])

    def test_real_fenced_startup_holds_when_broker_dies(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'), '--real-startup-kill-broker'],
            text=True, capture_output=True, timeout=120, env=dict(os.environ, TMPDIR=tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['health_reason'], 'broker exited')
        self.assertEqual(report['receipt_status'], 'hold')
        self.assertEqual(report['cli_after_hold'], 75)
        self.assertEqual(report['fence_count'], 9)
        self.assertTrue(all(child['exited'] for generation in report['generations']
                            for child in generation.values()))

    def test_service_probe_rejects_symlinked_ledger_before_import(self):
        parent = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = parent / 'proctor-upgrade-rehearsal-negative'
        root.mkdir(mode=0o700)
        for name in ('home', 'tmp', 'etc', 'state', 'live'):
            (root / name).mkdir()
        (root / 'state/db').symlink_to('/etc')
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'), 'TMPDIR': str(root / 'tmp'),
               'PROCTOR_ETC': str(root / 'etc'), 'PROCTOR_STATE': str(root / 'state'),
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'LANG': 'C.UTF-8'}
        result = subprocess.run([sys.executable, '-IB', str(ROOT / 'examples/upgrade_service_probe.py'),
                                 str(root), 'supervisor', str(root / 'marker')],
                                env=env, text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unsafe rehearsal invocation', result.stderr)
        self.assertFalse((root / 'marker').exists())

    def test_checked_baseline_rejects_direct_non_fixture_invocation(self):
        result = subprocess.run(
            [sys.executable, '-IB', str(ROOT / 'examples/upgrade_checked_baseline.py'),
             '/etc', '/etc', 'invalid', str(ROOT / 'examples')],
            text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unsafe rehearsal invocation', result.stderr)

    def test_checked_helper_rejects_symlinked_database_before_imports(self):
        parent = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = parent / 'proctor-upgrade-rehearsal-negative'
        root.mkdir(mode=0o700)
        for name in ('home', 'tmp', 'etc', 'state', 'live', 'source'):
            (root / name).mkdir()
        (root / 'state/db').symlink_to('/etc')
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'),
               'TMPDIR': str(root / 'tmp'), 'PROCTOR_ETC': str(root / 'etc'),
               'PROCTOR_STATE': str(root / 'state'), 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_TERMINAL_PROMPT': '0', 'LANG': 'C.UTF-8'}
        result = subprocess.run([sys.executable, '-IB', str(ROOT / 'examples/upgrade_checked_baseline.py'),
                                 str(root), str(root / 'live'), 'fixture-job', str(ROOT / 'examples')],
                                env=env, text=True, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unsafe rehearsal invocation', result.stderr)
        self.assertFalse((root / 'transport-fixture-job').exists())

    def test_failed_registered_candidate_has_no_success_summary(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'examples/upgrade_rehearsal.py'),
             '--fail-candidate-check'], text=True, capture_output=True, timeout=180,
            env=dict(os.environ, TMPDIR=tmp))
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), '')
        roots = list(Path(tmp).glob('proctor-upgrade-rehearsal-*'))
        self.assertEqual(len(roots), 1)
        root = roots[0]
        self.assertFalse((root / 'summary.json').exists())
        registration = tomllib.loads((root / 'etc/projects/example/project.toml').read_text())['checks']
        self.assertEqual(len(registration), 1)
        self.assertEqual(registration[0]['name'], 'registered')
        self.assertIs(registration[0]['required'], True)
        ledger = root / 'state/db/proctor.db'
        with closing(sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True)) as conn:
            job = conn.execute('select id,state,base_commit,candidate_commit from jobs').fetchone()
            self.assertIsNotNone(job)
            self.assertEqual(job[1], 'failed')
            self.assertNotEqual(job[2], job[3])
            rows = conn.execute('select stage,name,command,required,status,exit_code,commit_sha from checks where job_id=? order by id', (job[0],)).fetchall()
            self.assertEqual(rows, [('baseline', 'registered', registration[0]['command'], 1, 'pass', 0, job[2]),
                                    ('validate-r0', 'registered', registration[0]['command'], 1, 'fail', 1, job[3])])
            self.assertTrue(conn.execute("select 1 from events where job_id=? and kind='validate' and msg like 'validation failed:%'", (job[0],)).fetchone())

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
        self.assertTrue(report['first_job_history_retained'])
        space = report['low_space_reversal']
        self.assertEqual(space['measured_plan']['status'], 'compatible')
        self.assertEqual(space['injected_plan']['status'], 'deferred')
        self.assertTrue(space['measured_plan']['storage']['sufficient'])
        self.assertFalse(space['injected_plan']['storage']['sufficient'])
        for fs in space['injected_plan']['storage']['filesystems']:
            self.assertEqual(fs['available'], 0)
            self.assertGreater(fs['needed'] + fs['reserve'], 0)
            self.assertGreaterEqual(fs['available_inodes'], fs['inodes'] + fs['inode_reserve'])
        self.assertIn('storage preflight deferred', space['activation_error'])
        self.assertTrue(space['unchanged'])
        self.assertEqual(space['injection'], 'f_bavail=0; other statvfs fields measured')
        self.assertEqual(space['before'], space['after'])
        self.assertEqual(space['before']['active_release'], report['new_release'])
        self.assertEqual(space['before']['previous_release'], report['old_release'])
        self.assertEqual(space['before']['ledger_identity'], space['before']['current_ledger_identity'])
        self.assertTrue(space['before']['backups'])
        self.assertTrue(any(name.endswith('ledger.sqlite') for name in space['before']['backups']))
        self.assertTrue(space['before']['first_history']['checks'])
        self.assertTrue(space['before']['ledger_schema'])

        self.assertEqual(report['repeat'], 'current')
        self.assertTrue(report['cap_refused'])
        self.assertEqual(report['post_reverse_state'], 'ready_for_review')
        for key in ('first_checks', 'post_reverse_checks'):
            checks = report[key]
            self.assertEqual(checks['baseline']['name'], 'registered')
            self.assertEqual(checks['baseline']['status'], 'pass')
            self.assertEqual(checks['baseline']['exit_code'], 0)
            self.assertEqual(checks['baseline']['commit_sha'], checks['base_commit'])
            self.assertEqual(checks['candidate']['name'], 'registered')
            self.assertEqual(checks['candidate']['status'], 'pass')
            self.assertEqual(checks['candidate']['exit_code'], 0)
            self.assertEqual(checks['candidate']['commit_sha'], checks['candidate_commit'])
            self.assertNotEqual(checks['candidate_commit'], checks['base_commit'])
        root = Path(report['artifact_root'])
        self.assertEqual(space, json.loads((root / 'low-space-reversal.json').read_text()))
        registration = tomllib.loads((root / 'etc/projects/example/project.toml').read_text())['checks']
        self.assertEqual(len(registration), 1)
        self.assertEqual(registration[0]['name'], 'registered')
        self.assertIs(registration[0]['required'], True)
        before = json.loads((root / 'first-history-before-reverse.json').read_text())
        after = json.loads((root / 'first-history-after-reverse.json').read_text())
        self.assertEqual(before, after)
        self.assertEqual(len(before['jobs']), 1)
        self.assertEqual(len(before['checks']), 2)
        self.assertTrue(before['events'])
        self.assertTrue(before['attempts'])
        self.assertEqual(root.parent, Path(tmp).resolve())
        self.assertTrue((root / 'summary.json').is_file())
        self.assertEqual(json.loads((root / 'preflight.json').read_text())['status'], 'compatible')
        self.assertEqual(json.loads((root / 'busy-preflight.json').read_text())['status'], 'busy')
        self.assertNotEqual(json.loads((root / 'cap-refusal.json').read_text())['returncode'], 0)
        planner = json.loads((root / 'state/orch/example/state.json').read_text())
        self.assertEqual(planner['handled'][report['first_job']]['outcome'], 'rejected')
        ledger = root / 'state/db/proctor.db'
        with closing(sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True)) as conn:
            self.assertEqual(conn.execute('pragma journal_mode').fetchone()[0], 'wal')
            self.assertEqual(dict(conn.execute('select id,state from jobs')), {
                report['first_job']: 'ready_for_review', report['post_reverse_job']: 'ready_for_review'})
            for table in ('events', 'checks', 'attempts', 'tokens', 'usage', 'gateway_blocks', 'outbox', 'requests'):
                actual = conn.execute('select * from ' + table + ' where job_id=? order by rowid', (report['first_job'],)).fetchall()
                self.assertEqual(before[table], [list(row) for row in actual], table)
            actual_job = conn.execute('select * from jobs where id=?', (report['first_job'],)).fetchall()
            self.assertEqual(before['jobs'], [list(row) for row in actual_job])
            detached = conn.execute('select * from detached_launches where attempt_id in (select id from attempts where job_id=?) order by rowid', (report['first_job'],)).fetchall()
            self.assertEqual(before['detached_launches'], [list(row) for row in detached])
            for jid, key in ((report['first_job'], 'first_checks'), (report['post_reverse_job'], 'post_reverse_checks')):
                rows = conn.execute('select stage,name,command,required,status,exit_code,commit_sha from checks where job_id=? order by stage', (jid,)).fetchall()
                self.assertEqual(rows, [('baseline', 'registered', registration[0]['command'], 1, 'pass', 0, report[key]['base_commit']),
                                        ('validate-r0', 'registered', registration[0]['command'], 1, 'pass', 0, report[key]['candidate_commit'])])
                self.assertEqual(conn.execute('select base_commit,candidate_commit from jobs where id=?', (jid,)).fetchone(),
                                 (report[key]['base_commit'], report[key]['candidate_commit']))
                publication = json.loads(conn.execute('select publication from jobs where id=?', (jid,)).fetchone()[0])
                self.assertTrue(publication['done'])
                self.assertIsNone(publication['branch'])
            self.assertEqual(conn.execute('pragma integrity_check').fetchone()[0], 'ok')


if __name__ == '__main__':
    unittest.main()
