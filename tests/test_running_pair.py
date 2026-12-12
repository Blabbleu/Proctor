"""Offline paired lifecycle using real workflow admission and local Git sync."""
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import test_pair_proof
from proctor import common, db, lab_sync
from proctor.pair_proof import PairProof
from proctor.running_pair import RunningPairSupervisor


class RunningPairTests(unittest.TestCase):
    def setUp(self):
        test_pair_proof.PairProofTests.setUp(self)
        self.identities = {k: dict(v) for k, v in self.sup.identities.items()}
        self.root = self.sup.root
        self.xfer = Path(self.tmp.name) / 'xfer'
        self.xfer.mkdir(mode=0o700)
        s = self.source.stat()
        gitdir = self.source / '.git'
        g = gitdir.stat()
        self.source_identity = {'path': str(self.source), 'dev': s.st_dev, 'ino': s.st_ino,
                                'common_dir': str(gitdir), 'common_dev': g.st_dev,
                                'common_ino': g.st_ino, 'xfer': str(self.xfer)}
        self.runner = self.make_runner(self.proof)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at) VALUES ('j-third','example','third','goal','[]','mock','mock','queued',0)")

    def make_runner(self, proof):
        runner = RunningPairSupervisor(self.conn, self.side, self.root, self.identities,
                                       common.load_project, self.ids, proof)
        runner.startup_inventory = lambda known: set()
        self.assertTrue(runner.startup_reconcile())
        return runner

    def dispatch(self):
        for jid in self.ids:
            lab_sync.dispatch_sync(self.conn, jid, identities=self.identities,
                                   source_identity=self.source_identity, project_loader=common.load_project)

    def test_durable_binding_and_sync_claims_are_immutable(self):
        self.runner.tick()
        for sql in ('UPDATE running_pair_binding SET binding=\'{}\'', 'DELETE FROM running_pair_binding'):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(sql)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT OR REPLACE INTO running_pair_binding SELECT * FROM running_pair_binding")
        self.dispatch()
        with mock.patch.object(self.runner, 'ensure_project_image', side_effect=RuntimeError('boundary')), self.assertLogs('proctor-supervisor', level='ERROR'):
            self.runner.tick()
        for sql in ('UPDATE running_pair_consumed SET request=100', 'DELETE FROM running_pair_consumed', 'INSERT OR REPLACE INTO running_pair_consumed SELECT * FROM running_pair_consumed'):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(sql)

    def test_start_rollback_does_not_persist_binding_or_request(self):
        from proctor.supervisor import Supervisor
        start = Supervisor.start_job
        def fail_second(instance, job):
            if job['id'] == self.ids[1]:
                return False
            return start(instance, job)
        with mock.patch.object(Supervisor, 'start_job', fail_second):
            self.runner.tick()
        self.assertEqual([db.job(self.conn, jid)['state'] for jid in self.ids], ['queued', 'queued'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)
        self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='running_pair_binding'").fetchone())
        self.runner.tick()
        self.assertEqual([db.job(self.conn, jid)['state'] for jid in self.ids], ['preparing', 'preparing'])

    def test_settings_drift_after_start_holds_both(self):
        self.runner.tick()
        self.dispatch()
        self.settings['runner']['min_free_disk_gb'] = 1
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)

    def test_restart_consumes_previously_completed_sync_once(self):
        self.runner.tick()
        self.dispatch()
        restarted = self.make_runner(PairProof(self.definition, common.load_project('example'), self.base, self.ids))
        with mock.patch.object(restarted, 'ensure_project_image', side_effect=RuntimeError('boundary')) as images, self.assertLogs('proctor-supervisor', level='ERROR'):
            restarted.tick()
        self.assertEqual(images.call_count, 2)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 2)
        with mock.patch.object(restarted, 'ensure_project_image') as images:
            restarted.tick()
            images.assert_not_called()

    def test_startup_hold_prevents_progress_until_inventory_succeeds(self):
        self.runner.tick()
        self.dispatch()
        self.runner.startup_ready = False
        self.runner.startup_inventory = lambda known: None
        with self.assertLogs('proctor-supervisor', level='WARNING'):
            self.assertFalse(self.runner.startup_reconcile())
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)

    def test_reconstructed_different_definition_and_project_are_held(self):
        import copy
        self.runner.tick()
        self.dispatch()
        different = copy.deepcopy(self.definition)
        different['nodes'][0]['goal'] = 'A different valid scoped change'
        other = self.make_runner(PairProof(different, common.load_project('example'), self.base, self.ids))
        with mock.patch.object(other, 'ensure_project_image') as images:
            other.tick()
            images.assert_not_called()
        self.project_file.write_text(self.project_file.read_text().replace('max_tasks_per_day = 2', 'max_tasks_per_day = 3'))
        other = self.make_runner(PairProof(self.definition, common.load_project('example'), self.base, self.ids))
        with mock.patch.object(other, 'ensure_project_image') as images:
            other.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)

    def test_restart_rejects_replaced_source_even_with_new_proof(self):
        import shutil
        self.runner.tick()
        self.dispatch()
        replacement = self.source.with_name('replacement')
        shutil.copytree(self.source, replacement, symlinks=True)
        self.source.rename(self.source.with_name('old-repo'))
        replacement.rename(self.source)
        new_proof = PairProof(self.definition, common.load_project('example'), self.base, self.ids)
        restarted = self.make_runner(new_proof)
        with mock.patch.object(restarted, 'ensure_project_image') as images:
            restarted.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (self.ids[0],))
        restarted.tick()
        self.assertEqual(db.job(self.conn, self.ids[0])['state'], 'cancelled')

    def test_foreign_pending_request_and_missing_receipt_hold_progress(self):
        self.runner.tick()
        self.dispatch()
        self.conn.execute("INSERT INTO requests(kind,job_id,payload,status,created_at) VALUES ('publish','j-third','{}','pending',0)")
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.conn.execute("DELETE FROM requests WHERE job_id='j-third'")
        self.conn.execute('DELETE FROM workflow_accounting_receipts WHERE job=?', (self.ids[0],))
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)

    def test_unbound_preexisting_and_foreign_work_never_advances(self):
        self.conn.execute("UPDATE jobs SET state='preparing',step='sync' WHERE id=?", (self.ids[0],))
        self.conn.execute("UPDATE jobs SET state='preparing',step='sync' WHERE id='j-third'")
        with mock.patch.object(self.runner, 'advance') as advance:
            self.runner.tick()
            advance.assert_not_called()
        self.assertFalse(self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='running_pair_binding'").fetchone())
        before = self.conn.execute("SELECT count(*) FROM events WHERE job_id='j-third'").fetchone()[0]
        self.runner.recover()
        after = self.conn.execute("SELECT count(*) FROM events WHERE job_id='j-third'").fetchone()[0]
        self.assertEqual(before, after)

    def test_foreign_queued_live_claim_blocks_pair(self):
        self.runner.tick()
        self.dispatch()
        self.conn.execute("UPDATE jobs SET current_attempt='other-claim' WHERE id='j-third'")
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)

    def test_cancellation_proof_drift_respects_real_retirement(self):
        self.runner.tick()
        jid = self.ids[0]
        container = 'proctor-' + jid + '-1-worker'
        aid = jid + '-a1'
        self.conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,container,started_at,status) VALUES (?,?,1,0,'initial',?,1,'running')", (aid, jid, container))
        self.conn.execute('UPDATE jobs SET cancel_requested=1,phase_container=?,current_attempt=?,attempt_seq=1 WHERE id=?', (container, aid, jid))
        self.project_file.write_text(self.project_file.read_text().replace('max_tasks_per_day = 2', 'max_tasks_per_day = 3'))
        with mock.patch.object(self.runner, 'cancel_observation', return_value=None):
            self.runner.tick()
        self.assertEqual(db.job(self.conn, jid)['state'], 'preparing')
        self.assertIn('pending', db.job(self.conn, jid)['reason'])
        with mock.patch.object(self.runner, 'cancel_observation', return_value=('x' * 64, {})), mock.patch.object(self.runner, 'cancel_exit', return_value=('x' * 64, 0)), mock.patch.object(self.runner, 'remove_stopped_phase') as removal:
            self.runner.tick()
            removal.assert_called_once()
        self.assertEqual(db.job(self.conn, jid)['state'], 'cancelled')
        self.assertEqual(self.conn.execute('SELECT status FROM attempts WHERE id=?', (aid,)).fetchone()[0], 'aborted')

    def test_real_pair_sync_restart_and_cancellation(self):
        self.runner.tick()
        self.assertEqual([db.job(self.conn, j)['state'] for j in self.ids], ['preparing', 'preparing'])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM requests WHERE kind='sync'").fetchone()[0], 2)
        with mock.patch.object(self.runner, 'ensure_project_image') as images:
            self.runner.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0], 0)
        self.dispatch()
        with mock.patch.object(self.runner, 'ensure_project_image', side_effect=RuntimeError('offline image boundary')) as images, self.assertLogs('proctor-supervisor', level='ERROR'):
            self.runner.tick()
        self.assertEqual({c.args[0]['id'] for c in images.call_args_list}, set(self.ids))
        for jid in self.ids:
            self.assertEqual(db.job(self.conn, jid)['base_commit'], self.base)
            self.assertTrue(self.runner.job_mirror(db.job(self.conn, jid)).is_dir())
        self.conn.close()
        self.side.close()
        self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.side.close)
        proof = PairProof(self.definition, common.load_project('example'), self.base, self.ids)
        restarted = self.make_runner(proof)
        with mock.patch.object(restarted, 'ensure_project_image') as images:
            restarted.tick()
            images.assert_not_called()
        self.assertEqual(self.conn.execute("SELECT count(*) FROM requests WHERE kind='sync'").fetchone()[0], 2)
        self.assertEqual(db.job(self.conn, 'j-third')['state'], 'queued')
        # A policy drift must not suppress explicit cancellation.
        self.project_file.write_text(self.project_file.read_text().replace('max_tasks_per_day = 2', 'max_tasks_per_day = 3'))
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id IN (?,?)', self.ids)
        restarted.tick()
        self.assertEqual([db.job(self.conn, j)['state'] for j in self.ids], ['cancelled', 'cancelled'])
