"""Cancellation must not release the next launch slot on an unknown stop."""
import json
import sqlite3
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from proctor import db, supervisor


JOB = 'j1210-abc123'
SIBLING = 'j1210-abc124'
QUEUED = 'j1210-abc125'
ATTEMPT = JOB + '-a1'
NAME = f'proctor-{JOB}-1-worker-r0'
CONTAINER = 'd' * 64


class DockerReceipt:
    """Scripted Docker responses only; the scheduler and its SQLite rows are real."""

    def __init__(self):
        self.calls = []
        self.running = True
        self.stop = False
        self.missing = False
        self.mismatch = False
        self.timed_out = False
        self.bad_wait_output = False
        self.unverified_exit = False
        self.created = False
        self.remove_ok = True
        self.daemon = 'test-daemon'

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        verb, target = args[0], args[-1]
        completed = lambda rc, stdout='': subprocess.CompletedProcess(args, rc, stdout, '')
        if verb == 'info':
            return completed(0, self.daemon + '\n')
        if verb == 'inspect':
            if self.missing or target not in (NAME, CONTAINER):
                return completed(1)
            st = {'Running': self.running, 'Restarting': False, 'Paused': False, 'Dead': False,
                  'Status': 'running' if self.running else 'exited',
                  'Pid': 117 if self.running or self.unverified_exit else 0, 'ExitCode': 137}
            if self.created:
                st.update(Running=False, Status='created', Pid=0, StartedAt='0001-01-01T00:00:00Z')
            labels = {'proctor.job': SIBLING if self.mismatch else JOB, 'proctor.attempt': ATTEMPT,
                      'proctor.phase': 'worker-r0'}
            return completed(0, '\t'.join((CONTAINER, '/' + NAME, json.dumps(st), json.dumps(labels))) + '\n')
        if verb == 'kill':
            if target == CONTAINER and self.stop:
                self.running = False
                return completed(0)
            return completed(1)
        if verb == 'wait':
            if self.timed_out:
                raise subprocess.TimeoutExpired(args, 5)
            if target == CONTAINER and not self.running:
                return completed(0, '137\n' if not self.bad_wait_output else '0\n')
            return completed(1)
        if verb == 'rm' and self.created:
            if args == ('rm', CONTAINER) and self.remove_ok:
                self.missing = True
                return completed(0, CONTAINER + '\n')
            return completed(1)
        return completed(0)


class CancelLifecycle(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        self.s.conn = self.conn
        self.s.settings = {}
        self.s.drop_snapshot = lambda job_id: None
        self.s.write_summary = lambda job: None
        self.s.jdir = lambda job_id: Path('/nonexistent-proctor-test-root')
        self.advanced = []
        self.launched = []
        self.s.advance = lambda job: self.advanced.append(job['id'])
        self.s.start_job = lambda job: self.launched.append(job['id'])
        self.docker = DockerReceipt()
        for name, replacement in [('load_settings', lambda: {}), ('docker', self.docker)]:
            item = patch.object(supervisor, name, replacement)
            item.start()
            self.addCleanup(item.stop)
        self.insert(JOB, 'implementing', 1)
        self.conn.execute("UPDATE jobs SET step='worker', phase_container=?, attempt_seq=1, current_attempt=? WHERE id=?", (NAME, ATTEMPT, JOB))
        self.conn.execute('INSERT INTO attempts(id,job_id,seq,round,kind,container,started_at) VALUES (?,?,1,0,?,?,2)',
                          (ATTEMPT, JOB, 'initial', NAME))
        self.conn.execute('INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES (?,?,?,2)', ('dummy', JOB, ATTEMPT))
        self.insert(QUEUED, 'queued', 0)

    def insert(self, jid, state, cancel):
        self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,cancel_requested) '
                          "VALUES (?,'jobfill','t','g','[]','mock',?,1,0,?)", (jid, state, cancel))

    def assert_holds(self):
        row = db.job(self.conn, JOB)
        self.assertEqual((row['state'], row['phase_container'], row['current_attempt']), ('implementing', NAME, ATTEMPT))
        self.assertEqual(self.advanced, [])
        self.assertEqual(self.launched, [])
        self.assertEqual(self.conn.execute('SELECT revoked FROM tokens').fetchone()[0], 1)
        self.assertIsNone(self.conn.execute('SELECT ended_at FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()[0])

    def test_real_tick_retains_capacity_if_kill_cannot_confirm_exit(self):
        for _ in range(4):
            self.s.tick()
        self.assert_holds()
        self.assertFalse(any(args[0] == 'rm' for args in self.docker.calls))

    def test_mismatched_attempt_owner_or_missing_inspection_never_mutates_container(self):
        for flag in ('mismatch', 'missing'):
            with self.subTest(flag=flag):
                setattr(self.docker, flag, True)
                self.s.tick()
                self.assert_holds()
                setattr(self.docker, flag, False)
        self.assertTrue(self.docker.calls)
        self.assertTrue(all(args[0] == 'inspect' for args in self.docker.calls))

    def test_wait_timeout_holds_and_later_tick_recovers_same_attempt(self):
        self.docker.stop = True
        self.docker.timed_out = True
        self.s.tick()
        self.assert_holds()
        self.docker.timed_out = False
        self.s.tick()
        row = db.job(self.conn, JOB)
        self.assertEqual((row['state'], row['phase_container'], row['current_attempt']), ('cancelled', None, None))
        self.assertEqual(self.launched, [QUEUED])
        self.assertEqual([args[-1] for args in self.docker.calls if args[0] in ('kill','wait','rm')], [CONTAINER] * 4)
        self.assertEqual(self.conn.execute('SELECT status FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()[0], 'aborted')

    def test_wait_exit_code_mismatch_or_nonzero_pid_keeps_slot(self):
        self.docker.stop = True
        self.docker.bad_wait_output = True
        self.s.tick()
        self.assert_holds()
        self.docker.bad_wait_output = False
        self.docker.unverified_exit = True
        self.s.tick()
        self.assert_holds()

    def test_uncertain_cancel_does_not_starve_another_active_job(self):
        self.insert(SIBLING, 'implementing', 0)
        self.s.tick()
        self.assertEqual(self.advanced, [SIBLING])
        self.assertEqual(db.job(self.conn, JOB)['state'], 'implementing')
        self.assertFalse(self.launched)

    def test_unrecorded_container_with_open_attempt_is_not_cancelled_blindly(self):
        self.conn.execute('UPDATE jobs SET phase_container=NULL WHERE id=?', (JOB,))
        self.s.tick()
        row = db.job(self.conn, JOB)
        self.assertEqual((row['state'], row['current_attempt']), ('implementing', ATTEMPT))
        self.assertFalse(self.docker.calls or self.launched or self.advanced)

    def test_cancel_during_failed_phase_inspection_keeps_claim_across_recover(self):
        self.conn.execute('UPDATE jobs SET cancel_requested=0 WHERE id=?', (JOB,))
        self.s.upd(JOB, deadline=supervisor.now() + 600)

        def cancel_during_inspection(name):
            self.assertEqual(name, NAME)
            self.s.upd(JOB, cancel_requested=1)
            return None

        with patch.object(supervisor, 'inspect', cancel_during_inspection):
            self.s.step_container(db.job(self.conn, JOB), {'limits': {'infra_retries': 0}})
        self.assertEqual(db.job(self.conn, JOB)['phase_container'], NAME)

        def restart_docker(*args, **kwargs):
            if args[0] == 'ps':
                return subprocess.CompletedProcess(args, 0, NAME + '\n', '')
            return self.docker(*args, **kwargs)

        with patch.object(supervisor, 'docker', restart_docker), patch.object(supervisor, 'inspect', return_value=None):
            self.s.recover()
            self.s.tick()
        self.assert_holds()
        self.assertTrue(self.docker.running)
        self.assertFalse(any(args[0] == 'rm' for args in self.docker.calls))

    def test_preexisting_lost_attempt_is_preserved_and_does_not_release_capacity(self):
        self.s.end_attempt(ATTEMPT, 'lost', note='prior controller could not find runner')
        self.s.upd(JOB, phase_container=None)
        calls = []

        def restart_docker(*args, **kwargs):
            calls.append(args)
            if args[0] == 'ps':
                return subprocess.CompletedProcess(args, 0, NAME + '\n', '')
            return self.docker(*args, **kwargs)

        with patch.object(supervisor, 'docker', restart_docker):
            self.s.recover()
            self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'implementing')
        self.assertEqual(self.conn.execute('SELECT status FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()[0], 'lost')
        self.assertFalse(self.launched or self.advanced)
        self.assertTrue(all(args[0] == 'ps' for args in calls), calls)

    def test_non_cancelled_transient_inspect_failure_does_not_restart_runner(self):
        self.s.upd(JOB, cancel_requested=0)
        with patch.object(supervisor, 'inspect', return_value=None):
            self.s.step_container(db.job(self.conn, JOB), {'limits': {'infra_retries': 0}})
        self.assertEqual(db.job(self.conn, JOB)['phase_container'], NAME)
        self.assertEqual(db.job(self.conn, JOB)['infra_retries'], 0)
        st = {'Running': True, 'Status': 'running', 'Pid': 117}
        labels = {'proctor.job': JOB, 'proctor.attempt': ATTEMPT}
        with patch.object(supervisor, 'inspect', return_value={'state': st, 'labels': labels}):
            self.s.step_container(db.job(self.conn, JOB), {})
        self.assertEqual(db.job(self.conn, JOB)['reason'], '')
        self.assertFalse(self.docker.calls)

    def test_normal_completion_persists_exit_before_discarding_container(self):
        self.s.upd(JOB, cancel_requested=0)
        self.docker.running = False
        st = {'Running': False, 'Restarting': False, 'Paused': False, 'Dead': False,
              'Status': 'exited', 'Pid': 0, 'ExitCode': 0}
        labels = {'proctor.job': JOB, 'proctor.attempt': ATTEMPT}

        def cancel_during_remove(*args, **kwargs):
            self.assertEqual(args, ('rm', NAME))
            row = self.conn.execute('SELECT status, exit_code FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()
            self.assertEqual(tuple(row), ('ok', 0))
            self.assertIsNone(db.job(self.conn, JOB)['phase_container'])
            self.s.upd(JOB, cancel_requested=1)
            return self.docker(*args, **kwargs)

        with patch.object(supervisor, 'inspect', return_value={'state': st, 'labels': labels}), \
                patch.object(supervisor, 'docker', cancel_during_remove):
            self.s.step_container(db.job(self.conn, JOB), {})
        self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'cancelled')
        self.assertEqual(self.launched, [QUEUED])

    def test_cancel_racing_registry_error_never_releases_unverified_runner(self):
        self.s.upd(JOB, cancel_requested=0)
        self.s.advance = supervisor.Supervisor.advance.__get__(self.s)

        def cancel_then_fail(_project):
            self.s.upd(JOB, cancel_requested=1)
            raise supervisor.ProjectError('registry temporarily unreadable')

        with patch.object(supervisor, 'load_project', cancel_then_fail):
            self.s.tick()
            self.s.tick()
        self.assert_holds()
        self.assertTrue(self.docker.running)
        self.assertFalse(any(args[0] == 'rm' for args in self.docker.calls))

    def test_terminal_error_keeps_stop_intent_until_exit_not_after_advancing(self):
        self.s.upd(JOB, cancel_requested=0)
        self.s.advance = supervisor.Supervisor.advance.__get__(self.s)
        with patch.object(supervisor, 'load_project', side_effect=supervisor.ProjectError('registry temporarily unreadable')):
            self.s.tick()
        self.assert_holds()
        self.docker.stop = True
        self.s.advance = lambda job: self.advanced.append(job['id'])
        self.s.tick()
        self.assertFalse(self.advanced or self.launched)
        self.assertEqual(db.job(self.conn, JOB)['state'], 'blocked_environment')
        self.assertFalse(self.docker.running)
        self.s.tick()
        self.assertEqual(self.launched, [QUEUED])

    def test_cancel_flag_wins_if_set_just_before_terminal_write(self):
        self.s.upd(JOB, cancel_requested=0)
        self.docker.stop = True

        def late_cancel(job_id):
            self.s.upd(JOB, cancel_requested=1)
            return Path('/nonexistent-proctor-test-root')

        with patch.object(self.s, 'jdir', late_cancel):
            self.s.finish(JOB, 'failed', 'generic phase error')
        row = db.job(self.conn, JOB)
        self.assertEqual((row['state'], row['cancel_requested'], row['phase_container']), ('implementing', 1, None))
        self.assertFalse(self.docker.running)
        self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'cancelled')
        self.assertEqual(self.launched, [QUEUED])

    def test_restart_after_failure_before_docker_call_releases_serial_queue(self):
        self.conn.execute('DELETE FROM attempts')
        self.s.upd(JOB, cancel_requested=0, attempt_seq=0, current_attempt=None, phase_container=None,
                   deadline=supervisor.now() + 600)
        with patch.object(supervisor, 'run_args', side_effect=OSError('argument preparation failed')):
            with self.assertRaises(OSError):
                self.s.launch(db.job(self.conn, JOB), {}, 'worker-r0', 'worker', [], {})
        self.assertEqual(self.docker.calls, [])

        # A fresh controller only gets the durable ledger, not the launch exception.
        s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        s.conn = self.conn
        s.jdir, s.write_summary, s.drop_snapshot = self.s.jdir, self.s.write_summary, self.s.drop_snapshot
        s.start_job = self.s.start_job
        s.recover()
        with patch.object(supervisor, 'load_project', return_value={'limits': {'infra_retries': 0}}):
            s.tick()
            s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'interrupted')
        self.assertEqual(self.launched, [QUEUED])
        self.assertFalse(any(args[0] == 'run' for args in self.docker.calls))

    def test_interrupted_claim_write_leaves_no_open_attempt(self):
        self.conn.execute('DELETE FROM attempts')
        self.s.upd(JOB, cancel_requested=0, attempt_seq=0, current_attempt=None, phase_container=None,
                   deadline=supervisor.now() + 600)
        update = self.s.upd

        def interrupt(jid, **cols):
            if cols.get('phase_container'):
                raise KeyboardInterrupt
            return update(jid, **cols)

        with patch.object(supervisor, 'run_args', return_value=['run']), patch.object(self.s, 'upd', interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.s.launch(db.job(self.conn, JOB), {}, 'worker-r0', 'worker', [], {})
        row = db.job(self.conn, JOB)
        self.assertEqual((row['attempt_seq'], row['current_attempt'], row['phase_container']), (0, None, None))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual([args[0] for args in self.docker.calls], ['info'])

    def test_launch_timeout_reattaches_without_retrying_or_releasing_the_slot(self):
        self.conn.execute('DELETE FROM attempts')
        self.s.upd(JOB, cancel_requested=0, attempt_seq=0, current_attempt=None, phase_container=None,
                   deadline=supervisor.now() + 600)
        launches = []

        def docker(*args, **kwargs):
            if args[0] == 'create':
                return subprocess.CompletedProcess(args, 0, CONTAINER + '\n', '')
            if args[0] == 'info':
                return subprocess.CompletedProcess(args, 0, 'test-daemon\n', '')
            if args[0] == 'start':
                launches.append(args)
                row = db.job(self.conn, JOB)
                self.assertEqual((row['phase_container'], row['current_attempt']), (NAME, ATTEMPT))
                self.assertFalse(self.conn.in_transaction)
                rows = self.conn.execute("SELECT data FROM events WHERE job_id=? AND kind='runtime'", (JOB,)).fetchall()
                self.assertEqual(len(rows), 1)
                record = json.loads(rows[0][0])
                self.assertEqual(record['attempt'], ATTEMPT)
                self.assertRegex(record['release_sha256'], '^[0-9a-f]{64}$')
                self.assertRegex(record['policy_sha256'], '^[0-9a-f]{64}$')
                raise subprocess.TimeoutExpired(args, kwargs['timeout'])
            if args[0] == 'ps':
                return subprocess.CompletedProcess(args, 0, NAME + '\n', '')
            if args[0] == 'inspect' and '--type' not in args:
                r = self.docker(*args, **kwargs)
                r.stdout = '\t'.join(r.stdout.split('\t')[2:])
                return r
            return self.docker(*args, **kwargs)

        with patch.object(supervisor, 'run_args', return_value=['run', '--name', NAME]), \
                patch.object(supervisor, 'docker', docker), patch.object(supervisor, 'load_project', return_value={}):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.s.launch(db.job(self.conn, JOB), {}, 'worker-r0', 'worker', [], {})
            s = supervisor.Supervisor.__new__(supervisor.Supervisor)
            s.conn, s.start_job = self.conn, self.s.start_job
            s.jdir, s.write_summary, s.drop_snapshot = self.s.jdir, self.s.write_summary, self.s.drop_snapshot
            s.recover()
            s.tick()
            self.assertEqual(db.job(self.conn, JOB)['phase_container'], NAME)
            self.assertFalse(self.launched)
            self.assertFalse(any(args[0] == 'rm' for args in self.docker.calls))
            self.s.upd(JOB, cancel_requested=1)
            self.docker.stop = True
            s.tick()
        self.assertEqual(len(launches), 1)
        self.assertEqual(db.job(self.conn, JOB)['state'], 'cancelled')
        self.assertEqual(self.launched, [QUEUED])

    def test_crash_before_create_cannot_strand_the_serial_queue(self):
        self.conn.execute('DELETE FROM attempts')
        self.s.upd(JOB, cancel_requested=0, attempt_seq=0, current_attempt=None, phase_container=None,
                   deadline=supervisor.now() + 600)
        commands = []

        def die_before_request(*args, **kwargs):
            commands.append(args[0])
            if args[0] == 'info':
                return subprocess.CompletedProcess(args, 0, 'test-daemon\n', '')
            raise KeyboardInterrupt('controller died at the client boundary')

        with patch.object(supervisor, 'run_args', return_value=['run', '--name', NAME]), \
                patch.object(supervisor, 'docker', die_before_request):
            with self.assertRaises(KeyboardInterrupt):
                self.s.launch(db.job(self.conn, JOB), {}, 'worker-r0', 'worker', [], {})
        self.docker.missing = True
        self.s.advance = supervisor.Supervisor.advance.__get__(self.s)
        with patch.object(supervisor, 'load_project', return_value={'limits': {'infra_retries': 0}}):
            self.s.recover()
            self.s.tick()
            self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'interrupted')
        self.assertEqual(self.launched, [QUEUED])
        self.assertNotIn('start', commands)

    def pin_created_launch(self):
        self.docker.created = True
        self.s.upd(JOB, cancel_requested=0, deadline=supervisor.now()+600)
        self.conn.execute('INSERT INTO detached_launches VALUES (?,?,?,0)', (ATTEMPT, self.docker.daemon, CONTAINER))
        self.s.advance = supervisor.Supervisor.advance.__get__(self.s)

    def test_restart_retires_exact_created_id_without_starting_it(self):
        self.pin_created_launch()
        with patch.object(supervisor, 'load_project', return_value={'limits': {'infra_retries': 0}}):
            self.s.tick()
            self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['state'], 'interrupted')
        self.assertEqual(self.launched, [QUEUED])
        self.assertEqual([args for args in self.docker.calls if args[0] in ('start','kill','wait','rm')], [('rm', CONTAINER)])
        self.assertEqual(self.conn.execute('SELECT status FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()[0], 'launch_discarded')

    def test_failed_retirement_holds_until_same_daemon_proves_exact_id_absent(self):
        self.pin_created_launch()
        self.docker.remove_ok = False
        self.s.upd(JOB, cancel_requested=1)
        self.s.tick()
        self.assert_holds()
        self.docker.missing = True  # model that removal finished after controller interruption
        self.docker.daemon = 'different-daemon'
        self.s.tick()
        self.assert_holds()
        self.assertFalse(any(args[0] == 'ps' for args in self.docker.calls))
        self.docker.daemon = 'test-daemon'
        self.s.tick()
        self.assertIn(('ps', '-aq', '--no-trunc', '--filter', f'id={CONTAINER}'), self.docker.calls)
        self.assertEqual(db.job(self.conn, JOB)['state'], 'cancelled')
        self.assertEqual(self.launched, [QUEUED])

    def test_failed_created_removal_does_not_release_a_runner_that_started(self):
        self.pin_created_launch()
        self.docker.remove_ok = False
        with patch.object(supervisor, 'load_project', return_value={'limits': {'infra_retries': 0}}):
            self.s.tick()
            self.assertEqual(db.job(self.conn, JOB)['phase_container'], NAME)
            self.docker.created = False  # competing start won; Docker did not remove it
            self.s.tick()
        self.assertEqual(db.job(self.conn, JOB)['phase_container'], NAME)
        self.assertIsNone(self.conn.execute('SELECT ended_at FROM attempts WHERE id=?', (ATTEMPT,)).fetchone()[0])
        self.assertFalse(self.launched)
        self.assertEqual([args for args in self.docker.calls if args[0] == 'rm'], [('rm', CONTAINER)])

    def test_startup_inventory_failure_does_not_admit_work_until_inventory_recovers(self):
        self.s.upd(JOB, state='cancelled', current_attempt=None, phase_container=None)
        available = False

        def inventory(*args, **kwargs):
            self.assertEqual(args[0], 'ps')
            return subprocess.CompletedProcess(args, 0 if available else 1, '', '')

        with patch.object(supervisor, 'docker', inventory):
            self.s.recover()
            self.s.tick()
            self.assertFalse(self.launched)
            available = True
            self.s.tick()
        self.assertEqual(self.launched, [QUEUED])

    def test_startup_orphan_hold_requires_inventory_to_confirm_removal(self):
        self.s.upd(JOB, state='cancelled', current_attempt=None, phase_container=None)
        present = True
        removals = []

        def docker(*args, **kwargs):
            if args[0] == 'ps':
                return subprocess.CompletedProcess(args, 0, NAME + '\n' if present else '', '')
            self.assertEqual(args, ('rm', NAME))  # running orphan must not be forcibly stopped
            removals.append(args)
            return subprocess.CompletedProcess(args, 1 if len(removals) == 1 else 0, '', '')

        with patch.object(supervisor, 'docker', docker):
            self.s.recover()
            self.s.tick()
            self.assertFalse(self.launched)
            present = False
            self.s.tick()
        self.assertTrue(removals)
        self.assertEqual(self.launched, [QUEUED])
