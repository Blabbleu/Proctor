"""Regression for a daemon observation timeout before a check is claimed."""
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from proctor import db, supervisor


class PrelaunchObservation(unittest.TestCase):
    def test_validation_observation_timeout_does_not_consume_retry(self):
        conn = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        db.init(conn)
        jid = 'j-test'
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,step,attempt_seq,current_attempt,infra_retries,deadline,base_commit,candidate_commit,image) VALUES (?, 'p','t','g','[]','mock','validating',1,0,'worker',1,?,1,9999999999,?,?, 'image')", (jid, jid + '-a1', 'a'*40, 'b'*40))
        conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,ended_at,status) VALUES (?,?,1,0,'worker',1,2,'ok')", (jid+'-a1', jid))
        s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        s.conn, s.settings = conn, {}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s.jdir = lambda job_id: Path(tmp.name) / job_id
        s.job_mirror = lambda job: Path(tmp.name) / 'mirror'
        s.drop_snapshot = lambda jid: None
        s.write_summary = lambda job: None
        project = {'checks': [], 'prepare': [], 'data': {'copy': [], 'mount_ro': []}, 'limits': {'infra_retries': 1}}
        def timed_out(*args, **kwargs):
            raise subprocess.TimeoutExpired('docker info', 5)
        with patch.object(supervisor, 'run_args', return_value=['run']), patch.object(supervisor, 'docker', side_effect=timed_out) as docker:
            s.guard(db.job(conn, jid), lambda job: s.launch_checks(job, project, 'validate-r0', job['candidate_commit']))
            row = db.job(conn, jid)
            self.assertEqual((row['step'], row['attempt_seq'], row['phase_container']), ('await_validate', 1, None))
            self.assertEqual(conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 1)
            s.guard(row, lambda job: s.step_container(job, project))
            row = db.job(conn, jid)
            self.assertEqual(row['state'], 'validating')
            self.assertEqual(row['infra_retries'], 1)
            self.assertTrue(docker.called)

class PendingLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dbpath = Path(self.tmp.name) / 'ledger.sqlite'
        self.conn = sqlite3.connect(self.dbpath, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(lambda: self.conn.close())
        self.jid = 'job-x'
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,notify,step,attempt_seq,current_attempt,infra_retries,deadline,base_commit,candidate_commit,image) VALUES (?, 'p','t','g','[]','mock','validating',1,0,'worker',1,?,1,9999999999,?,?, 'image')", (self.jid, self.jid+'-a1', 'a'*40, 'b'*40))
        self.conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,ended_at,status) VALUES (?,?,1,0,'worker',1,2,'ok')", (self.jid+'-a1', self.jid))
        self.project = {'checks': [], 'prepare': [], 'data': {'copy': [], 'mount_ro': []}, 'limits': {'infra_retries': 1}}
        self.s = self.supervisor()
        self.patches = [patch.object(supervisor, 'run_args', return_value=['run']),
                        patch.object(supervisor, 'load_settings', return_value={}),
                        patch.object(supervisor, 'load_project', side_effect=lambda _: self.project)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def supervisor(self):
        s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        s.conn, s.settings = self.conn, {}
        s.jdir = lambda jid: Path(self.tmp.name) / jid
        s.job_mirror = lambda job: Path(self.tmp.name) / 'mirror'
        s.drop_snapshot = lambda jid: None
        s.write_summary = lambda job: None
        return s

    def row(self):
        return db.job(self.conn, self.jid)

    def launch(self):
        j = self.row()
        return self.s.launch_checks(j, self.project, 'validate-r0', j['candidate_commit'])

    def hold(self):
        with patch.object(supervisor, 'docker', side_effect=subprocess.TimeoutExpired('docker info', 10)):
            self.launch()
        self.assertEqual(self.row()['step'], 'await_validate')

    def test_restart_transient_then_success_claims_once(self):
        self.hold()
        before = dict(self.row())
        self.conn.close()
        self.conn = sqlite3.connect(self.dbpath, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.assertEqual(dict(self.row()), before)
        self.s = self.supervisor()
        calls = []
        cid = 'd'*64
        def docker(*args, **kw):
            calls.append(args[0])
            if args[0] == 'ps':
                return subprocess.CompletedProcess(args, 0, '', '')
            if args[0] == 'info':
                return subprocess.CompletedProcess(args, 0, 'daemon\n', '')
            if args[0] == 'create':
                return subprocess.CompletedProcess(args, 0, cid+'\n', '')
            if args[0] == 'start':
                return subprocess.CompletedProcess(args, 0, '', '')
            if args[0] == 'inspect':
                state = {'Running': True, 'Status': 'running'}
                labels = {'proctor.job': self.jid, 'proctor.attempt': self.jid+'-a2', 'proctor.phase': 'validate-r0'}
                raw = '\t'.join((cid, '/proctor-'+self.jid+'-2-validate-r0', json.dumps(state), json.dumps(labels)))
                return subprocess.CompletedProcess(args, 0, raw, '')
            raise AssertionError(args)
        with patch.object(supervisor, 'docker', side_effect=docker):
            self.s.recover()
            self.s.tick()
            claimed = dict(self.row())
            self.conn.close()
            self.conn = sqlite3.connect(self.dbpath, isolation_level=None)
            self.conn.row_factory = sqlite3.Row
            self.assertEqual(dict(self.row()), claimed)
            self.s = self.supervisor()
            self.s.recover()
            self.s.tick()
            for key in ('step', 'attempt_seq', 'current_attempt', 'phase_container', 'infra_retries'):
                self.assertEqual(self.row()[key], claimed[key])
        self.assertEqual(calls, ['ps', 'info', 'create', 'info', 'start', 'ps', 'inspect'])
        row = self.row()
        self.assertEqual((row['step'], row['attempt_seq'], row['infra_retries']), ('validate', 2, 1))
        self.assertNotIn('prelaunch_check', db.meta(row))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM detached_launches').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT container_id FROM detached_launches').fetchone()[0], cid)

    def test_policy_drift_holds_without_docker(self):
        self.hold()
        self.project['prepare'].append('changed')
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.advance(self.row())
        self.assertEqual((self.row()['step'], self.row()['attempt_seq']), ('await_validate', 1))
        self.assertIn('policy changed', self.row()['reason'])

    def test_cancel_pending_never_launches(self):
        self.hold()
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.jid,))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.handle_cancel(self.row())
        self.assertEqual(self.row()['state'], 'cancelled')
        self.assertEqual(self.conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 1)

    def test_after_claim_timeout_is_not_preclaim_retried(self):
        calls = []
        def docker(*args, **kw):
            calls.append(args[0])
            if args[0] == 'info':
                return subprocess.CompletedProcess(args, 0, 'daemon\n', '')
            if args[0] == 'inspect':
                state = {'Running': True, 'Status': 'running'}
                labels = {'proctor.job': self.jid, 'proctor.attempt': self.jid+'-a2', 'proctor.phase': 'validate-r0'}
                raw = '\t'.join(('d'*64, '/proctor-'+self.jid+'-2-validate-r0', json.dumps(state), json.dumps(labels)))
                return subprocess.CompletedProcess(args, 0, raw, '')
            raise subprocess.TimeoutExpired('docker '+args[0], 10)
        with patch.object(supervisor, 'docker', side_effect=docker):
            with self.assertLogs('proctor-supervisor', level='ERROR') as logs:
                self.s.guard(self.row(), lambda j: self.launch())
            self.assertIn('TimeoutExpired', logs.output[0])
            row = self.row()
            self.assertEqual((row['step'], row['attempt_seq']), ('validate', 2))
            self.assertNotIn('prelaunch_check', db.meta(row))
            self.assertIsNotNone(row['phase_container'])
            self.s.advance(row)
        self.assertEqual(calls.count('create'), 1)
        self.assertEqual(self.row()['attempt_seq'], 2)
        self.assertIsNotNone(self.row()['phase_container'])

    def test_expired_pending_does_not_contact_docker(self):
        self.hold()
        with patch.object(supervisor, 'now', return_value=10000000000), patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.guard(self.row(), self.s.advance)
        self.assertEqual(self.row()['state'], 'interrupted')
        self.assertEqual(self.row()['infra_retries'], 1)

    def test_unresolved_previous_attempt_never_creates_intent(self):
        self.conn.execute("UPDATE attempts SET status='lost' WHERE id=?", (self.jid+'-a1',))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            with self.assertRaises(RuntimeError):
                self.launch()
        self.assertEqual(self.row()['step'], 'worker')
        self.assertNotIn('prelaunch_check', db.meta(self.row()))

    def test_baseline_absent_daemon_then_resume(self):
        self.conn.execute("DELETE FROM attempts")
        self.conn.execute("UPDATE jobs SET state='preparing',step='sync',attempt_seq=0,current_attempt=NULL,candidate_commit=NULL WHERE id=?", (self.jid,))
        with patch.object(supervisor, 'docker', return_value=subprocess.CompletedProcess(['info'], 1, '', 'offline')):
            self.s.launch_checks(self.row(), self.project, 'baseline', self.row()['base_commit'])
        self.assertEqual((self.row()['step'], self.row()['infra_retries']), ('await_baseline', 1))
        with patch.object(supervisor, 'docker', side_effect=subprocess.TimeoutExpired('docker', 10)):
            self.s = self.supervisor()
            self.s.advance(self.row())
        self.assertEqual(self.row()['step'], 'await_baseline')
        self.assertEqual(self.conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)

    def test_policy_changes_during_daemon_observation_before_claim(self):
        def docker(*args, **kwargs):
            self.project = dict(self.project, prepare=['changed'])
            return subprocess.CompletedProcess(args, 0, 'daemon', '')
        old = self.project
        with patch.object(supervisor, 'docker', side_effect=docker):
            row = self.row()
            self.s.launch_checks(row, old, 'validate-r0', row['candidate_commit'])
        self.assertEqual(self.row()['step'], 'await_validate')
        self.assertEqual(self.row()['attempt_seq'], 1)
        self.assertIn('policy', self.row()['reason'])

    def test_intent_job_drift_holds(self):
        self.hold()
        self.conn.execute("UPDATE jobs SET candidate_commit=? WHERE id=?", ('c'*40, self.jid))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.advance(self.row())
        self.assertEqual(self.row()['step'], 'await_validate')
        self.assertEqual(self.row()['attempt_seq'], 1)

    def test_unresolved_detached_claim_blocks_preclaim(self):
        self.conn.execute('INSERT INTO detached_launches(attempt_id,daemon_id) VALUES (?,?)', (self.jid+'-a1', 'daemon'))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            with self.assertRaises(RuntimeError):
                self.launch()
        self.assertEqual(self.row()['step'], 'worker')

    def test_existing_check_output_is_preserved_and_holds(self):
        out = Path(self.tmp.name) / self.jid / 'out' / 'validate-r0'
        out.mkdir(parents=True)
        evidence = out / 'evidence.log'
        evidence.write_text('do not erase')
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.launch()
        self.assertEqual(evidence.read_text(), 'do not erase')
        self.assertEqual(self.row()['step'], 'await_validate')
        self.assertIn('reconciliation', self.row()['reason'])


    def test_boolean_round_in_intent_does_not_equal_integer(self):
        self.hold()
        meta = db.meta(self.row())
        meta['prelaunch_check']['round'] = False
        self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), self.jid))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.advance(self.row())
        self.assertEqual(self.row()['attempt_seq'], 1)
        self.assertEqual(self.row()['step'], 'await_validate')

    def test_matching_changed_intent_and_job_during_info_cannot_authorize_old_command(self):
        def docker(*args, **kw):
            if args[0] != 'info':
                raise AssertionError('unexpected Docker '+args[0])
            row = self.row()
            meta = db.meta(row)
            meta['prelaunch_check']['candidate'] = 'c'*40
            self.conn.execute('UPDATE jobs SET candidate_commit=?,meta=? WHERE id=?', ('c'*40,json.dumps(meta),self.jid))
            return subprocess.CompletedProcess(args, 0, 'daemon', '')
        with patch.object(supervisor, 'docker', side_effect=docker) as d:
            self.launch()
        self.assertEqual(d.call_count, 1)
        self.assertEqual((self.row()['step'],self.row()['attempt_seq']), ('await_validate',1))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM detached_launches').fetchone()[0], 0)

    def test_policy_drift_after_deadline_finishes_only_when_preclaim_proven(self):
        self.hold()
        self.project['prepare'].append('changed')
        with patch.object(supervisor, 'now', return_value=10000000000), patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.guard(self.row(), self.s.advance)
        self.assertEqual(self.row()['state'], 'interrupted')
        self.assertEqual(self.row()['infra_retries'], 1)

    def test_expired_drift_with_unresolved_attempt_never_finishes(self):
        self.hold()
        self.project['prepare'].append('changed')
        self.conn.execute("UPDATE attempts SET status='lost' WHERE id=?", (self.jid+'-a1',))
        with patch.object(supervisor, 'now', return_value=10000000000), patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.guard(self.row(), self.s.advance)
        self.assertEqual(self.row()['state'], 'validating')

    def test_real_toml_project_and_settings_with_dates_launch_baseline(self):
        from proctor import common
        etc = Path(self.tmp.name) / 'etc'
        pdir = etc / 'projects' / 'p'
        pdir.mkdir(parents=True)
        (etc / 'settings.toml').write_text('stamp = 2026-01-01T00:00:00Z\n')
        (pdir / 'project.toml').write_text('id = "p"\n[source]\npath = "/synthetic"\nowner = "fixture"\nstamp = 2026-01-01\n')
        self.conn.execute('DELETE FROM attempts')
        self.conn.execute("UPDATE jobs SET state='preparing',step='sync',attempt_seq=0,current_attempt=NULL,candidate_commit=NULL WHERE id=?", (self.jid,))
        cid = 'e'*64
        def docker(*args, **kw):
            return subprocess.CompletedProcess(args, 0, {'info': 'daemon', 'create': cid, 'start': ''}[args[0]], '')
        with patch.object(common, 'ETC', etc), patch.object(supervisor, 'load_project', common.load_project), patch.object(supervisor, 'load_settings', common.load_settings), patch.object(supervisor, 'docker', side_effect=docker):
            project = common.load_project('p')
            self.s.settings = common.load_settings()
            self.s.launch_checks(self.row(), project, 'baseline', self.row()['base_commit'])
        self.assertEqual((self.row()['step'], self.row()['attempt_seq']), ('baseline', 1))


    def test_boolean_next_sequence_in_baseline_intent_is_rejected(self):
        self.conn.execute('DELETE FROM attempts')
        self.conn.execute("UPDATE jobs SET state='preparing',step='sync',attempt_seq=0,current_attempt=NULL,candidate_commit=NULL WHERE id=?", (self.jid,))
        with patch.object(supervisor, 'docker', side_effect=subprocess.TimeoutExpired('docker', 10)):
            self.s.launch_checks(self.row(), self.project, 'baseline', self.row()['base_commit'])
        meta = db.meta(self.row())
        meta['prelaunch_check']['next_seq'] = True
        self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), self.jid))
        with patch.object(supervisor, 'docker', side_effect=AssertionError('unexpected Docker')):
            self.s.advance(self.row())
        self.assertEqual((self.row()['step'],self.row()['attempt_seq']), ('await_baseline',0))
