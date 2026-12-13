"""Atomic start through real workflow admission, PairProof and supervisor tick."""
import unittest
from unittest.mock import patch

import test_pair_proof
from proctor.pair_proof import PairProof
from proctor.paired_lab import PairedLabSupervisor
from proctor.supervisor import Supervisor


class PairedLabTests(unittest.TestCase):
    def setUp(self):
        test_pair_proof.PairProofTests.setUp(self)
        self.sup.startup_ready = False
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at) VALUES ('third','example','third','goal','[]','mock','mock','queued',0)")

    def states(self):
        return tuple(self.conn.execute('SELECT state FROM jobs WHERE id=?', (jid,)).fetchone()[0] for jid in (*self.ids, 'third'))

    def test_real_tick_starts_only_pair_once(self):
        self.sup.startup_reconcile()
        calls = []
        original = PairProof.__call__
        def observed(proof, conn, settings, rows):
            calls.append((proof.store._held, conn.in_transaction, tuple(r['id'] for r in rows)))
            return original(proof, conn, settings, rows)
        with patch.object(PairProof, '__call__', observed):
            self.sup.tick()
        self.assertEqual(self.states(), ('preparing', 'preparing', 'queued'))
        self.assertEqual(calls, [(True, True, self.ids)])
        self.assertEqual([tuple(r) for r in self.conn.execute('SELECT kind,job_id FROM requests ORDER BY id')], [('sync', self.ids[0]), ('sync', self.ids[1])])
        self.sup.tick()
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 2)

    def test_requires_explicit_reconciliation(self):
        self.sup.tick()
        self.assertEqual(self.states(), ('queued',) * 3)

    def test_rejections_never_start_either_job(self):
        self.sup.startup_reconcile()
        one = self.ids[0]
        cases = [
            ("UPDATE jobs SET state='preparing' WHERE id='third'", "UPDATE jobs SET state='queued' WHERE id='third'"),
            ("UPDATE jobs SET state='waiting_quota' WHERE id='third'", "UPDATE jobs SET state='queued' WHERE id='third'"),
            ("UPDATE jobs SET cancel_requested=1 WHERE id=?", "UPDATE jobs SET cancel_requested=0 WHERE id=?"),
            ("UPDATE jobs SET state='done' WHERE id=?", "UPDATE jobs SET state='queued' WHERE id=?"),
            ("UPDATE jobs SET harness='codex' WHERE id=?", "UPDATE jobs SET harness='mock' WHERE id=?"),
            ("UPDATE jobs SET current_attempt='claim' WHERE id='third'", "UPDATE jobs SET current_attempt=NULL WHERE id='third'"),
            ("INSERT INTO requests(kind,job_id,payload,status,created_at) VALUES ('sync','third','{}','pending',0)", "DELETE FROM requests"),
            ("INSERT INTO detached_launches(attempt_id,daemon_id,container_id) VALUES ('orphan','daemon','claim')", "DELETE FROM detached_launches"),
        ]
        for setup, cleanup in cases:
            with self.subTest(setup=setup):
                self.conn.execute(setup, (one,) if '?' in setup else ())
                with patch.object(self.sup, 'advance') as advance, patch.object(self.sup, 'handle_cancel') as cancel:
                    self.sup.tick()
                    advance.assert_not_called()
                    cancel.assert_not_called()
                self.assertEqual(self.conn.execute("SELECT count(*) FROM requests WHERE job_id IN (?,?)", self.ids).fetchone()[0], 0)
                self.conn.execute(cleanup, (one,) if '?' in cleanup else ())
        self.assertEqual(self.states(), ('queued',) * 3)
        for result in (False, None, 1, RuntimeError('verifier failed')):
            with self.subTest(result=result), patch.object(PairProof, '__call__', side_effect=result if isinstance(result, Exception) else None, return_value=result):
                self.sup.tick()
                self.assertEqual(self.states(), ('queued',) * 3)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_policy_drift_during_first_start_rolls_back_both(self):
        original = Supervisor.start_job
        def drift(instance, row):
            result = original(instance, row)
            self.project_file.write_text(self.project_file.read_text().replace('max_tasks_per_day = 2', 'max_tasks_per_day = 3'))
            return result
        self.sup.startup_reconcile()
        with patch.object(Supervisor, 'start_job', drift):
            self.sup.tick()
        self.assertEqual(self.states(), ('queued',) * 3)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_base_ref_drift_during_first_start_rolls_back_both(self):
        import subprocess
        original = Supervisor.start_job
        calls = []
        def drift(instance, row):
            result = original(instance, row)
            calls.append(row['id'])
            if len(calls) == 1:
                (self.source / 'left.txt').write_text('new base')
                subprocess.check_call(['git', '-C', str(self.source), 'add', 'left.txt'])
                subprocess.check_call(['git', '-C', str(self.source), 'commit', '-qm', 'new base'])
            return result
        self.sup.startup_reconcile()
        with patch.object(Supervisor, 'start_job', drift):
            self.sup.tick()
        self.assertEqual(calls, [self.ids[0]])
        self.assertEqual(self.states(), ('queued',) * 3)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_second_start_failure_rolls_back_first_request(self):
        original = Supervisor.start_job
        self.sup.startup_reconcile()
        for failure in (False, RuntimeError('failed')):
            def injected(instance, row):
                if row['id'] == self.ids[1]:
                    if isinstance(failure, Exception):
                        raise failure
                    return failure
                return original(instance, row)
            with self.subTest(failure=failure), patch.object(Supervisor, 'start_job', injected):
                self.sup.tick()
                self.assertEqual(self.states(), ('queued',) * 3)
                self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)
                self.assertFalse(self.conn.in_transaction)

    def test_constructor_and_runtime_refuse_arbitrary_verifier(self):
        args = (self.conn, self.side, self.sup.root, {k: dict(v) for k, v in self.sup.identities.items()}, self.sup.project_loader)
        for ids, verifier in (((self.ids[0], self.ids[0]), self.proof), (self.ids, None), (self.ids, lambda *args: True)):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                PairedLabSupervisor(*args, ids, verifier)
        self.sup.verify_pair = lambda *args: True
        self.sup.startup_reconcile()
        self.sup.tick()
        self.assertEqual(self.states(), ('queued',) * 3)
