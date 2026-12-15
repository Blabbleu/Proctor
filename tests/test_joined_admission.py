"""Controller-owned joined validation admission and interruption tests."""
import sqlite3
import types
import unittest
from unittest import mock

from proctor import common, db
from proctor.lab_supervisor import LabSupervisor
from proctor.supervisor import Blocked


class JoinedAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.side = sqlite3.connect(':memory:', isolation_level=None)
        self.controller = LabSupervisor.__new__(LabSupervisor)
        self.controller.conn, self.controller.side_ledger = self.conn, self.side
        self.project = {'id': 'p', 'base_branch': 'main', 'source': {'path': '/fixture'}, 'checks': [{'name': 'test', 'command': 'true'}]}
        self.controller.project_loader = lambda _: self.project
        self.gate = types.SimpleNamespace(_join_evidence_jobs=('left', 'right'), verify_pair=types.SimpleNamespace(base='a'*40, project=self.project))
        self.join = {'jobs': ['left', 'right'], 'result': {'base': 'a'*40, 'parents': ['b'*40, 'c'*40], 'commit': 'd'*40, 'tree': 'e'*40, 'landing_allowed': False}, 'siblings': {'launches': [['left', 'run1'], ['right', 'run2']]}}
        for jid in ('left', 'right'):
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,deadline,base_branch,base_commit,image) VALUES(?, 'p','x','x','[]','mock','publishing',1,100,'main',?,'image')", (jid, 'a'*40))
        self.patchers = [mock.patch.object(self.controller, '_verified_join', side_effect=lambda gate, commit: self.join), mock.patch.object(self.controller, '_joined_object'), mock.patch.object(self.controller, '_identity'), mock.patch('proctor.private_git_lab.resolve', return_value='/fixture/mirror')]
        for patch in self.patchers: patch.start()
        self.controller.root = '/fixture'
        jid = self.controller.joined_validation_id(self.gate, 'd'*40)
        self.controller.identities = {jid: {'job': jid, 'project': 'p', 'source': '/fixture', 'base': 'a'*40, 'branch': 'main'}}
        self.addCleanup(lambda: [patch.stop() for patch in self.patchers])
        self.addCleanup(self.conn.close); self.addCleanup(self.side.close)

    def admit(self):
        return self.controller.admit_joined_validation(self.gate, 'd'*40)

    def test_replay_and_partial_reservation_fail_closed(self):
        jid = self.admit()
        self.assertIsNotNone(common.JOB_ID_RE.fullmatch(jid))
        self.assertEqual(self.admit(), jid)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM jobs WHERE id=?", (jid,)).fetchone()[0], 1)
        self.conn.execute('DELETE FROM jobs WHERE id=?', (jid,))
        with self.assertRaises(Blocked): self.admit()
        self.assertIsNone(db.job(self.conn, jid))

    def test_existing_or_drifted_job_or_cancelled_pair_refuses(self):
        jid = self.controller.joined_validation_id(self.gate, 'd'*40)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES (?,'p','x','x','[]','mock','queued',1)", (jid,))
        with self.assertRaises(Blocked): self.admit()
        self.conn.execute('DELETE FROM jobs WHERE id=?', (jid,))
        jid = self.admit()
        self.conn.execute('UPDATE jobs SET base_commit=? WHERE id=?', ('f'*40, jid))
        with self.assertRaises(Blocked): self.admit()
        self.conn.execute('UPDATE jobs SET base_commit=? WHERE id=?', ('a'*40, jid))
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (jid,))
        with self.assertRaises(Blocked): self.admit()

    def test_replay_requires_same_private_identity_and_object(self):
        jid = self.admit()
        changed = dict(self.controller.identities[jid], base='f'*40)
        with mock.patch.object(self.controller, 'identities', {jid: changed}):
            with self.assertRaises(Blocked): self.admit()
        with mock.patch.object(self.controller, '_joined_object', side_effect=ValueError('changed mirror')):
            with self.assertRaises(Blocked): self.admit()

    def test_changed_join_policy_and_pair_are_refused(self):
        self.admit()
        self.project['checks'][0]['command'] = 'false'
        with self.assertRaises(Blocked): self.admit()
        self.project['checks'][0]['command'] = 'true'
        self.join['result']['parents'].reverse()
        with self.assertRaises(Blocked): self.admit()

    def test_interrupted_insert_and_orphan_activity_stay_held(self):
        jid = self.controller.joined_validation_id(self.gate, 'd'*40)
        self.conn.execute("CREATE TRIGGER fail_join BEFORE INSERT ON jobs WHEN NEW.idem_key LIKE 'joined:%' BEGIN SELECT RAISE(ABORT,'interrupt'); END")
        with self.assertRaises(Blocked): self.admit()
        self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_admissions').fetchone()[0], 1)
        self.assertIsNone(db.job(self.conn, jid))
        self.conn.execute('DROP TRIGGER fail_join')
        with self.assertRaises(Blocked): self.admit()
        self.assertIsNone(db.job(self.conn, jid))

    def test_orphan_attempt_and_validation_only_hold(self):
        jid = self.controller.joined_validation_id(self.gate, 'd'*40)
        self.conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at) VALUES (?, ?, 1, 0, 'validate-r0', 1)", (jid+'-a1', jid))
        with self.assertRaises(Blocked): self.admit()
        self.assertIsNone(db.job(self.conn, jid))
        self.conn.execute('DELETE FROM attempts WHERE job_id=?', (jid,))
        self.admit()
        job = db.job(self.conn, jid)
        self.assertTrue(self.controller._hold_evidence_publication(job))
        with self.assertRaises(Blocked): self.controller.launch_worker(job, self.project, '', False)
        self.conn.execute("UPDATE jobs SET step='worker' WHERE id=?", (jid,))
        with self.assertRaises(Blocked): self.admit()

    def test_revalidation_failure_does_not_reserve(self):
        self.controller._verified_join.side_effect = Blocked('blocked_environment', 'pair cancelled')
        with self.assertRaises(Blocked): self.admit()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)
        self.assertEqual(self.side.execute('SELECT count(*) FROM lab_joined_admissions').fetchone()[0], 0)
