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

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        verb, target = args[0], args[-1]
        completed = lambda rc, stdout='': subprocess.CompletedProcess(args, rc, stdout, '')
        if verb == 'inspect':
            if self.missing or target not in (NAME, CONTAINER):
                return completed(1)
            st = {'Running': self.running, 'Restarting': False, 'Paused': False, 'Dead': False,
                  'Status': 'running' if self.running else 'exited',
                  'Pid': 117 if self.running or self.unverified_exit else 0, 'ExitCode': 137}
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
        return completed(0)


class CancelLifecycle(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        self.s.conn = self.conn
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
