"""Private, offline intake integration. No runner, broker, or provider is started."""
import argparse
from contextlib import closing
import json
import multiprocessing
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import test_pair_authority as authority_fixture
from proctor import common, disk_capacity, orch, pair_quota, workflow, workflow_base, workflow_recovery
from proctor.pair_authority import PairAuthority
from pair_intake_lab import PairIntakeLab, SyntheticApproval


def _race_controller(path, definition, authority, approval, base, start, pipe):
    """Forked synthetic controller: own SQLite connection and no services."""
    try:
        with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            lab = PairIntakeLab(conn, definition, authority, approval, base)
            pipe.send(('ready', os.getpid()))
            if not start.wait(60):
                raise RuntimeError('race start timed out')
            pipe.send(('result', lab.submit_pair()))
    except BaseException as exc:
        pipe.send(('error', repr(exc)))
    finally:
        pipe.close()


def _exit_controller(path, definition, authority, approval, base, boundary, jobs):
    """Exit a real child at a committed boundary, deliberately losing its reply."""
    try:
        with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            lab = PairIntakeLab(conn, definition, authority, approval, base)
            if boundary == 'claim':
                with mock.patch.object(workflow_recovery, 'reservation', side_effect=lambda *a, **k: os._exit(41)):
                    lab.submit_pair()
            elif boundary == 'staged':
                with mock.patch.object(workflow_recovery, 'commit_accounting', side_effect=lambda *a, **k: os._exit(42)):
                    lab.submit_pair()
            elif boundary == 'reserved':
                lab.reserve(jobs)
                os._exit(43)
    except BaseException:
        os._exit(90)
    os._exit(91)


def _race_reserve(path, definition, authority, approval, base, jobs, start, pipe):
    try:
        with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            lab = PairIntakeLab(conn, definition, authority, approval, base)
            pipe.send(('ready', os.getpid()))
            if not start.wait(60):
                raise RuntimeError('race start timed out')
            pipe.send(('result', lab.reserve(jobs)))
    except BaseException as exc:
        pipe.send(('error', repr(exc)))
    finally:
        pipe.close()


def _race_third(path, definition, authority, approval, base, jobs, start, pipe):
    try:
        with closing(sqlite3.connect(path, isolation_level=None, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            lab = PairIntakeLab(conn, definition, authority, approval, base)
            pipe.send(('ready', os.getpid()))
            if not start.wait(60):
                raise RuntimeError('race start timed out')
            pipe.send(('result', lab.wait_third(jobs, 'third')))
    except BaseException as exc:
        pipe.send(('error', repr(exc)))
    finally:
        pipe.close()


class PairIntakeTests(unittest.TestCase):
    def setUp(self):
        # Keep disposable source data on HOME, not the prescribed small tmpfs.
        self.temp_patch = mock.patch.object(tempfile, 'tempdir', os.environ['HOME'])
        self.temp_patch.start()
        self.addCleanup(self.temp_patch.stop)
        # The dedicated real-headroom test below opts out. All other cases use
        # a deterministic measurement while retaining the real capacity rules.
        if self._testMethodName != 'test_guard_and_real_disk_headroom_rechecked_on_replay':
            disk_patch = mock.patch.object(disk_capacity, 'available_bytes', return_value=64 * disk_capacity.GIB)
            disk_patch.start()
            self.addCleanup(disk_patch.stop)
        self.f = authority_fixture.PairAuthorityTests('runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        project = self.f.project_file
        project.write_text(project.read_text().replace('max_open_reviews = 1', 'max_open_reviews = 1\nday_gap_hours = 0'))
        settings = self.f.etc / 'settings.toml'
        text = settings.read_text().replace('per_task_usd = 0', 'per_task_usd = 5').replace('per_day_usd = 0', 'per_day_usd = 20').replace('per_month_usd = 0', 'per_month_usd = 30')
        text = text.replace('input = 1, output = 1', 'input = 1, output = 1, cache_read = 1, cache_write = 1').replace('[quota]\nenabled = false', '[quota]\nenabled = true')
        settings.write_text(text)
        self.now = time.time()
        self.f.definition['nodes'].append({'id':'third', 'role':'left', 'title':'Third root', 'goal':'Implement the third fixture safely', 'accept':['Fixture tests pass'], 'depends_on':[]})
        self.f.conn.execute("INSERT INTO quota(id,ts,util_5h,util_7d,status,overage_status,source) VALUES (2,?,?,?,'allowed','credits=false','synthetic')", (self.now, .1, .2))
        self.args = dict(run_id='offline-run', nonce='offline-nonce', issued_at=self.now-60, expires_at=self.now+600)
        def authority():
            return PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'), **self.args)
        # Model a separately supplied approval by reconstructing an independent
        # proposer. A test digest is not evidence of real operator approval.
        self.approved = SyntheticApproval.for_fixture(authority().proposal_digest())
        self.authority = authority()
        self.lab = PairIntakeLab(self.f.conn, self.f.definition, self.authority, self.approved, self.f.base)

    def ordinary_count(self):
        with closing(sqlite3.connect(self.f.state_dir / 'db/proctor.db')) as c:
            return c.execute('SELECT count(*) FROM jobs').fetchone()[0]

    def run_exit_child(self, boundary, jobs=None):
        ctx = multiprocessing.get_context('fork')
        proc = ctx.Process(target=_exit_controller,
            args=(self.f.state_dir / 'db/proctor.db', self.f.definition, self.authority,
                  self.approved, self.f.base, boundary, jobs))
        proc.start()
        try:
            proc.join(180)
            self.assertFalse(proc.is_alive(), 'child did not exit at boundary')
            self.assertEqual(proc.exitcode, {'claim': 41, 'staged': 42, 'reserved': 43}[boundary])
        finally:
            if proc.is_alive():
                proc.terminate()
            proc.join()

    def fresh_lab(self):
        conn = sqlite3.connect(self.f.state_dir / 'db/proctor.db', isolation_level=None, timeout=30)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        return conn, PairIntakeLab(conn, self.f.definition, self.authority, self.approved, self.f.base)

    def assert_offline(self, conn):
        for table in ('main.jobs', 'attempts', 'tokens', 'requests', 'detached_launches'):
            self.assertEqual(conn.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0, table)
        self.assertEqual(conn.execute('SELECT count(*) FROM usage').fetchone()[0], 0)

    def assert_complete_evidence(self, conn, jobs, reserved):
        state = orch.Store('example').snapshot()
        self.assertNotIn('workflow_pending', state)
        self.assertEqual(len(state['submitted']), 2)
        self.assertEqual({row[0] for row in conn.execute('SELECT id FROM intake_staging')}, set(jobs))
        self.assertEqual(tuple(conn.execute('SELECT run_id,nonce,digest FROM intake_authorization').fetchone()),
                         (self.args['run_id'], self.args['nonce'], self.approved.digest))
        receipts = conn.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts').fetchall()
        claims = conn.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims').fetchall()
        self.assertEqual(len(receipts), 2)
        self.assertEqual(len(claims), 2)
        for job, node in zip(jobs, self.f.definition['nodes'][:2]):
            key = workflow.node_key(workflow.definition_hash(self.f.definition), node['id'])
            r = next(r for r in receipts if r['job'] == job)
            self.assertEqual((r['project'], r['key'], r['payload']),
                ('example', key, workflow_recovery.payload(node['title'], node['goal'], node['accept'], node['role'])))
            self.assertEqual([dict(s) for s in state['submitted'] if s['job'] == job],
                [{'job': job, 'ts': r['ts'], **({'lane': r['lane']} if r['lane'] != 'main' else {})}])
            claim = next(c for c in claims if c['job'] == job)
            self.assertEqual((claim['project'], claim['key'], claim['nonce']), ('example', key, r['nonce']))
            self.assertGreater(claim['bytes'], 0)
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pair_quota_reservations'").fetchone()
        if reserved:
            rows = conn.execute('SELECT run_id,binding_sha256,job1,job2,task_usd,created_at FROM pair_quota_reservations').fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(tuple(rows[0])[:5], (self.args['run_id'], self.approved.digest, *jobs, '5'))
            self.assertGreater(rows[0]['created_at'], 0)
        else:
            self.assertFalse(exists)
        self.assert_offline(conn)

    def test_third_wait_requires_existing_reservation_and_reopens(self):
        jobs = self.lab.submit_pair()
        with self.assertRaises(ValueError):
            self.lab.wait_third(jobs, 'third')
        self.assertFalse(self.f.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
        self.lab.reserve(jobs)
        preview = workflow.inspect_workflow(self.f.definition, self.f.conn)
        self.assertEqual(next(n for n in preview['nodes'] if n['id'] == 'third')['eligibility'], 'eligible')
        tables = ('main.jobs', 'intake_staging', 'intake_authorization', 'workflow_disk_claims',
                  'workflow_accounting_receipts', 'pair_quota_reservations')
        before = {table: [tuple(row) for row in self.f.conn.execute('SELECT * FROM ' + table)] for table in tables}
        digest = workflow.definition_hash(self.f.definition)
        expected = {'version': 1, 'status': 'waiting', 'project': 'example',
                    'definition_sha256': digest, 'node_id': 'third',
                    'key': workflow.node_key(digest, 'third'), 'run_id': self.args['run_id'],
                    'binding_sha256': self.approved.digest, 'jobs': list(jobs)}
        self.assertEqual(self.lab.wait_third(jobs, 'third'), expected)
        fresh, lab = self.fresh_lab()
        self.assertEqual(orch.Store('example').snapshot()['intake_advisory_third_wait'], expected)
        self.assertEqual(lab.wait_third(jobs, 'third'), expected)
        self.assertEqual(workflow.capacity_waits(orch.Store('example').snapshot()), {})
        self.assertNotIn('workflow_capacity_waits', orch.Store('example').snapshot())
        self.assertEqual(before, {table: [tuple(row) for row in fresh.execute('SELECT * FROM ' + table)] for table in tables})
        self.assert_complete_evidence(fresh, jobs, True)

    def test_third_wait_replay_holds_without_erasing_wait(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        wait = self.lab.wait_third(jobs, 'third')
        self.f.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
        with self.assertRaises(pair_quota.PairQuotaError):
            self.lab.wait_third(jobs, 'third')
        self.assertEqual(orch.Store('example').snapshot()['intake_advisory_third_wait'], wait)
        self.f.conn.execute('UPDATE quota SET util_5h=.1 WHERE id=2')
        with orch.Store('example').locked(durable=True) as st:
            st['intake_advisory_third_wait'] = dict(wait, node_id='different')
        with self.assertRaisesRegex(ValueError, 'conflicting advisory wait'):
            self.lab.wait_third(jobs, 'third')
        self.assertEqual(orch.Store('example').snapshot()['intake_advisory_third_wait']['node_id'], 'different')
        self.assert_complete_evidence(self.f.conn, jobs, True)

    def test_third_wait_holds_on_drift_and_orphans(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        state = orch.Store('example').snapshot()
        receipt = self.f.conn.execute('SELECT project,key,job,ts,lane,payload,nonce FROM workflow_accounting_receipts LIMIT 1').fetchone()
        mutations = ('quota', 'stale_quota', 'disk', 'debit', 'orphan_debit', 'missing_receipt',
                     'orphan_receipt', 'reservation', 'wrong_node', 'policy', 'member', 'approval', 'claim')
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                if mutation == 'quota':
                    self.f.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
                elif mutation == 'stale_quota':
                    self.f.conn.execute('UPDATE quota SET ts=? WHERE id=2', (self.now - 601,))
                elif mutation == 'debit':
                    with orch.Store('example').locked(durable=True) as st:
                        st['submitted'].pop()
                elif mutation == 'orphan_debit':
                    with orch.Store('example').locked(durable=True) as st:
                        st['submitted'].append({'job': 'orphan', 'ts': self.now})
                elif mutation == 'orphan_receipt':
                    self.f.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)',
                        ('example', 'orphan-key', 'orphan-job', receipt['ts'], receipt['lane'], receipt['payload'], 'f' * 64))
                elif mutation == 'missing_receipt':
                    self.f.conn.execute('DELETE FROM workflow_accounting_receipts WHERE job=?', (receipt['job'],))
                elif mutation == 'reservation':
                    self.f.conn.execute("UPDATE pair_quota_reservations SET job1='wrong'")
                elif mutation == 'policy':
                    self.f.project_file.write_text(self.f.project_file.read_text().replace('day_gap_hours = 0', 'day_gap_hours = 1'))
                elif mutation == 'member':
                    original_title = self.f.conn.execute('SELECT title FROM intake_staging WHERE id=?', (jobs[0],)).fetchone()[0]
                    self.f.conn.execute("UPDATE intake_staging SET title='altered' WHERE id=?", (jobs[0],))
                elif mutation == 'approval':
                    self.lab.approved = SyntheticApproval.for_fixture('0' * 64)
                elif mutation == 'claim':
                    self.f.conn.execute("UPDATE intake_authorization SET nonce='wrong'")
                try:
                    if mutation == 'disk':
                        with mock.patch.object(disk_capacity, 'available_bytes', return_value=0):
                            with self.assertRaises(ValueError):
                                self.lab.wait_third(jobs, 'third')
                    else:
                        with self.assertRaises(ValueError):
                            self.lab.wait_third(jobs, 'left' if mutation == 'wrong_node' else 'third')
                    self.assertNotIn('intake_advisory_third_wait', orch.Store('example').snapshot())
                    self.assert_offline(self.f.conn)
                finally:
                    if mutation == 'quota':
                        self.f.conn.execute('UPDATE quota SET util_5h=.1 WHERE id=2')
                    elif mutation == 'stale_quota':
                        self.f.conn.execute('UPDATE quota SET ts=? WHERE id=2', (self.now,))
                    elif mutation in ('debit', 'orphan_debit'):
                        with orch.Store('example').locked(durable=True) as st:
                            st['submitted'] = state['submitted']
                    elif mutation == 'orphan_receipt':
                        self.f.conn.execute("DELETE FROM workflow_accounting_receipts WHERE key='orphan-key'")
                    elif mutation == 'missing_receipt':
                        self.f.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', tuple(receipt))
                    elif mutation == 'reservation':
                        self.f.conn.execute('UPDATE pair_quota_reservations SET job1=?', (jobs[0],))
                    elif mutation == 'policy':
                        self.f.project_file.write_text(self.f.project_file.read_text().replace('day_gap_hours = 1', 'day_gap_hours = 0'))
                    elif mutation == 'member':
                        self.f.conn.execute('UPDATE intake_staging SET title=? WHERE id=?', (original_title, jobs[0]))
                    elif mutation == 'approval':
                        self.lab.approved = self.approved
                    elif mutation == 'claim':
                        self.f.conn.execute('UPDATE intake_authorization SET nonce=?', (self.args['nonce'],))
        self.assert_complete_evidence(self.f.conn, jobs, True)

    def test_third_wait_two_processes_serialize_and_replay(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        ctx = multiprocessing.get_context('fork')
        start = ctx.Event()
        processes, pipes = [], []
        try:
            for _ in range(2):
                parent, child = ctx.Pipe(duplex=False)
                proc = ctx.Process(target=_race_third,
                    args=(self.f.state_dir / 'db/proctor.db', self.f.definition, self.authority,
                          self.approved, self.f.base, jobs, start, child))
                proc.start(); child.close()
                processes.append(proc); pipes.append(parent)
            ready = [p.recv() if p.poll(60) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'ready' for item in ready), ready)
            self.assertEqual(len({item[1] for item in ready}), 2)
            with orch.Store('example').locked(durable=True):
                start.set()
                self.assertFalse(any(p.poll(1) for p in pipes), 'wait passed held planner lock')
            results = [p.recv() if p.poll(180) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'result' for item in results), results)
            self.assertEqual(results[0][1], results[1][1])
            for proc in processes:
                proc.join(20)
                self.assertEqual(proc.exitcode, 0)
            fresh, lab = self.fresh_lab()
            self.assertEqual(orch.Store('example').snapshot()['intake_advisory_third_wait'], results[0][1])
            self.assertEqual(lab.wait_third(jobs, 'third'), results[0][1])
            self.assertEqual(workflow.capacity_waits(orch.Store('example').snapshot()), {})
            self.assert_complete_evidence(fresh, jobs, True)
        finally:
            start.set()
            for proc in processes:
                if proc.is_alive():
                    proc.terminate()
                proc.join()
            for pipe in pipes:
                pipe.close()

    def test_real_child_exit_after_durable_claim_holds_on_reopen(self):
        self.run_exit_child('claim')
        conn, lab = self.fresh_lab()
        self.assertEqual(tuple(conn.execute('SELECT run_id,nonce,digest FROM intake_authorization').fetchone()),
                         (self.args['run_id'], self.args['nonce'], self.approved.digest))
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
        state = orch.Store('example').snapshot()
        self.assertEqual(state['submitted'], [])
        self.assertNotIn('workflow_pending', state)
        for table in ('workflow_disk_claims', 'workflow_accounting_receipts', 'pair_quota_reservations'):
            self.assertFalse(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())
        with self.assertRaisesRegex(ValueError, 'incomplete claimed admission'):
            lab.submit_pair()
        self.assert_offline(conn)

    def test_real_child_exit_after_staging_holds_on_reopen(self):
        self.run_exit_child('staged')
        conn, lab = self.fresh_lab()
        state = orch.Store('example').snapshot()
        self.assertEqual(len(state['submitted']), 0)
        self.assertIn('workflow_pending', state)
        self.assertEqual(tuple(conn.execute('SELECT run_id,nonce,digest FROM intake_authorization').fetchone()),
                         (self.args['run_id'], self.args['nonce'], self.approved.digest))
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 1)
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        row = conn.execute('SELECT id,idem_key FROM intake_staging').fetchone()
        claim = conn.execute('SELECT key,nonce,job,bytes FROM workflow_disk_claims').fetchone()
        self.assertEqual((claim['key'], claim['nonce'], claim['job']),
                         (state['workflow_pending']['key'], state['workflow_pending']['nonce'], row['id']))
        self.assertEqual(row['idem_key'], claim['key'])
        self.assertGreater(claim['bytes'], 0)
        self.assertFalse(conn.execute("SELECT 1 FROM sqlite_master WHERE name='workflow_accounting_receipts'").fetchone())
        with self.assertRaisesRegex(ValueError, 'pending admission'):
            lab.submit_pair()
        self.assert_offline(conn)

    def test_real_child_exit_after_reserve_lost_reply_replays(self):
        jobs = self.lab.submit_pair()
        conn, _ = self.fresh_lab()
        self.assert_complete_evidence(conn, jobs, False)
        self.run_exit_child('reserved', jobs)
        fresh, lab = self.fresh_lab()
        self.assert_complete_evidence(fresh, jobs, True)
        row = fresh.execute('SELECT run_id,binding_sha256,job1,job2,task_usd,created_at FROM pair_quota_reservations').fetchone()
        expected = {'run_id': row[0], 'binding_sha256': row[1], 'jobs': (row[2], row[3]),
                    'task_usd': row[4], 'created_at': row[5]}
        self.assertEqual(lab.reserve(jobs), expected)
        self.assertEqual(lab.submit_pair(), jobs)
        self.assert_complete_evidence(fresh, jobs, True)

    def test_real_submissions_accounting_and_replay_after_reconnect(self):
        path = self.f.state_dir / 'db/proctor.db'
        competing = sqlite3.connect(path, isolation_level=None, timeout=0)
        competing.row_factory = sqlite3.Row
        self.addCleanup(competing.close)
        other = PairIntakeLab(competing, self.f.definition, self.authority, self.approved, self.f.base)
        jobs = self.lab.submit_pair()
        self.assertEqual(len(set(jobs)), 2)
        self.assertEqual(self.ordinary_count(), 0)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM main.jobs').fetchone()[0], 0)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 2)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 2)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 2)
        self.assertEqual(len(orch.Store('example').snapshot()['submitted']), 2)
        project, settings = common.load_project('example'), common.load_settings()
        state = orch.Store('example').snapshot()
        capacity = orch.capacity(self.f.conn, settings, 'example', project, state,
                                 orch.BranchView(project), 'gpt-6.1-terra', orch.clock(),
                                 expected_queued_id=jobs[0])
        self.assertTrue(any('tasks submitted today' in reason for reason in capacity['reasons']))
        preview = workflow.inspect_workflow(self.f.definition, self.f.conn)
        self.assertEqual(next(n for n in preview['nodes'] if n['id'] == 'third')['eligibility'], 'eligible')
        node = self.f.definition['nodes'][2]
        ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'],
            role=node['role'], harness=None, model=None, mock='good', force=False, json=True,
            workflow_definition=self.f.definition, workflow_node='third',
            workflow_key=workflow.node_key(workflow.definition_hash(self.f.definition), 'third'))
        with self.assertRaisesRegex(orch.OrchError, 'one active job|tasks submitted today'):
            orch.run_cli(orch.cmd_submit, ns, self.f.conn)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 2)
        self.f.conn.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(sqlite3.OperationalError):
                competing.execute('BEGIN IMMEDIATE')
        finally:
            self.f.conn.rollback()
        first = self.lab.reserve(jobs)
        with self.assertRaises(ValueError):
            self.lab.reserve(jobs[::-1])
        # This controller was created before the submissions; its stale TEMP
        # snapshot must be refreshed under the project lock before replay.
        self.assertEqual(jobs, other.submit_pair())
        self.assertEqual(first, other.reserve(jobs))
        competing.close()
        reopened = sqlite3.connect(path, isolation_level=None, timeout=0)
        reopened.row_factory = sqlite3.Row
        self.addCleanup(reopened.close)
        restarted = PairIntakeLab(reopened, self.f.definition, self.authority, self.approved, self.f.base)
        self.assertEqual(jobs, restarted.submit_pair())
        self.assertEqual(first, restarted.reserve(jobs))
        other_args = dict(self.args, run_id='other-run', nonce='other-nonce')
        second_authority = PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'), **other_args)
        restarted.authority = second_authority
        restarted.approved = SyntheticApproval.for_fixture(second_authority.proposal_digest())  # second synthetic approval
        with self.assertRaises(pair_quota.PairQuotaError):
            restarted.reserve(jobs)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], 1)
        self.assertEqual(self.ordinary_count(), 0)

    def test_wrong_approval_denied_before_submission(self):
        self.lab.approved = SyntheticApproval.for_fixture('0' * 64)
        with self.assertRaises(ValueError):
            self.lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)

    def test_guard_and_real_disk_headroom_rechecked_on_replay(self):
        # Actual filesystem acceptance is distinct from deterministic tests.
        # On a constrained CI filesystem, denial itself is the expected result.
        free = disk_capacity.available_bytes()
        policy = json.loads(disk_capacity.policy(common.load_settings()))
        required = max(policy['start_gib'], policy['floor_gib'] + 2 * (
            policy['worker_gib'] + policy['validation_gib'] + policy['integration_gib'])) * disk_capacity.GIB
        if free < required:
            self.exercise_low_disk_denial()
            return
        self.exercise_guard_and_disk_rechecks()

    def test_deterministic_low_disk_denies_and_keeps_hold(self):
        with mock.patch.object(disk_capacity, 'available_bytes', return_value=24 * disk_capacity.GIB):
            self.exercise_low_disk_denial()

    def exercise_low_disk_denial(self):
        with self.assertRaises(disk_capacity.CapacityDenied):
            self.lab.submit_pair()
        conn, _ = self.fresh_lab()
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
        self.assertIn('workflow_pending', orch.Store('example').snapshot())
        self.assert_offline(conn)

    def test_guard_and_deterministic_disk_headroom_rechecked_on_replay(self):
        self.exercise_guard_and_disk_rechecks()

    def exercise_guard_and_disk_rechecks(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        row = self.f.conn.execute('SELECT meta FROM jobs WHERE id=?', (jobs[0],)).fetchone()
        original = row[0]
        meta = json.loads(original); meta['workflow_base_guard']['project'] = 'wrong'
        self.f.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), jobs[0]))
        with self.assertRaises(workflow_base.BaseMismatch):
            self.lab.reserve(jobs)
        self.f.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (original, jobs[0]))
        # Fault injection into the measurement, not the capacity rule itself.
        with mock.patch.object(disk_capacity, 'available_bytes', return_value=0):
            with self.assertRaises(disk_capacity.CapacityDenied):
                self.lab.reserve(jobs)
        self.assertEqual(self.ordinary_count(), 0)

    def test_quota_denial_does_not_consume_binding(self):
        jobs = self.lab.submit_pair()
        self.f.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
        with self.assertRaises(pair_quota.PairQuotaError):
            self.lab.reserve(jobs)
        self.assertFalse(self.f.conn.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone())
        self.assertEqual(self.ordinary_count(), 0)

    def test_interruption_after_staged_commit_leaves_durable_hold(self):
        with mock.patch.object(workflow_recovery, 'commit_accounting', side_effect=RuntimeError('synthetic crash boundary')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic crash boundary'):
                self.lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)
        with closing(sqlite3.connect(self.f.state_dir / 'db/proctor.db')) as observer:
            self.assertEqual(observer.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 1)
            self.assertEqual(observer.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        self.assertIn('workflow_pending', orch.Store('example').snapshot())
        # A new connection cannot silently account or admit the partial pair.
        restarted = sqlite3.connect(self.f.state_dir / 'db/proctor.db', isolation_level=None)
        restarted.row_factory = sqlite3.Row
        self.addCleanup(restarted.close)
        lab = PairIntakeLab(restarted, self.f.definition, self.authority, self.approved, self.f.base)
        with self.assertRaisesRegex(ValueError, 'pending admission'):
            lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)

    def test_request_drift_rejected_before_admission(self):
        for field in ('definition', 'base', 'roots'):
            with self.subTest(field=field):
                lab = self.lab
                original_definition = json.loads(json.dumps(lab.definition))
                original_base = lab.base
                try:
                    if field == 'definition':
                        lab.definition['nodes'][0]['goal'] = 'Changed valid fixture goal'
                    elif field == 'base':
                        lab.base = '0' * 40
                    else:
                        lab.nodes = lab.nodes[::-1]
                    with self.assertRaises(ValueError):
                        lab.submit_pair()
                    self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
                    self.assertFalse(self.f.conn.execute("SELECT 1 FROM main.sqlite_master WHERE name='intake_authorization'").fetchone())
                    self.assertNotIn('workflow_pending', orch.Store('example').snapshot())
                    self.assertEqual(self.ordinary_count(), 0)
                finally:
                    lab.definition.clear(); lab.definition.update(original_definition)
                    lab.base, lab.nodes = original_base, tuple(lab.definition['nodes'][:2])

    def test_second_approval_cannot_take_over_before_reserve(self):
        jobs = self.lab.submit_pair()
        other = PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'),
                              **dict(self.args, run_id='other-run', nonce='other-nonce'))
        self.lab.authority, self.lab.approved = other, SyntheticApproval.for_fixture(other.proposal_digest())
        with self.assertRaises(ValueError):
            self.lab.reserve(jobs)
        self.assertEqual(self.ordinary_count(), 0)

    def test_first_submit_refuses_combined_budget_without_reserving(self):
        settings = self.f.etc / 'settings.toml'
        settings.write_text(settings.read_text().replace('per_day_usd = 20', 'per_day_usd = 9'))
        self.authority = PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'), **self.args)
        self.approved = SyntheticApproval.for_fixture(self.authority.proposal_digest())
        self.lab.authority, self.lab.approved = self.authority, self.approved
        with self.assertRaisesRegex(pair_quota.PairQuotaError, 'insufficient shared budget'):
            self.lab.submit_pair()
        conn, lab = self.fresh_lab()
        digest = workflow.definition_hash(self.f.definition)
        jobs = tuple(conn.execute('SELECT id FROM intake_staging WHERE idem_key=?',
                                 (workflow.node_key(digest, node['id']),)).fetchone()[0]
                     for node in self.f.definition['nodes'][:2])
        self.assert_complete_evidence(conn, jobs, False)
        with self.assertRaisesRegex(pair_quota.PairQuotaError, 'insufficient shared budget'):
            lab.submit_pair()
        with self.assertRaisesRegex(pair_quota.PairQuotaError, 'insufficient shared budget'):
            lab.reserve(jobs)
        self.assert_complete_evidence(conn, jobs, False)

    def test_first_submit_refuses_quota_lost_during_admission(self):
        original = workflow_recovery.commit_accounting
        calls = []
        def exhaust(*args, **kwargs):
            result = original(*args, **kwargs)
            calls.append(1)
            if len(calls) == 2:
                self.f.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
            return result
        with mock.patch.object(workflow_recovery, 'commit_accounting', side_effect=exhaust):
            with self.assertRaisesRegex(pair_quota.PairQuotaError, 'over-limit'):
                self.lab.submit_pair()
        self.assertEqual(len(calls), 2)
        conn, lab = self.fresh_lab()
        digest = workflow.definition_hash(self.f.definition)
        jobs = tuple(conn.execute('SELECT id FROM intake_staging WHERE idem_key=?',
                                 (workflow.node_key(digest, node['id']),)).fetchone()[0]
                     for node in self.f.definition['nodes'][:2])
        self.assert_complete_evidence(conn, jobs, False)
        with self.assertRaises(pair_quota.PairQuotaError):
            lab.submit_pair()
        with self.assertRaises(pair_quota.PairQuotaError):
            lab.reserve(jobs)
        self.assert_complete_evidence(conn, jobs, False)

    def test_submit_replay_revalidates_quota(self):
        self.lab.submit_pair()
        self.f.conn.execute('UPDATE quota SET util_5h=.85 WHERE id=2')
        with self.assertRaises(pair_quota.PairQuotaError):
            self.lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)

    def test_root_guard_rejects_nonempty_candidates(self):
        jobs = self.lab.submit_pair()
        row = self.f.conn.execute('SELECT meta FROM jobs WHERE id=?', (jobs[0],)).fetchone()
        meta = json.loads(row[0]); meta['workflow_base_guard']['candidates'] = [self.f.base]
        self.f.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), jobs[0]))
        with self.assertRaises(workflow_base.BaseMismatch):
            self.lab.reserve(jobs)
        self.assertEqual(self.ordinary_count(), 0)

    def test_wrong_database_rejected(self):
        with closing(sqlite3.connect(':memory:', isolation_level=None)) as other:
            with self.assertRaisesRegex(ValueError, 'fixture store'):
                PairIntakeLab(other, self.f.definition, self.authority, self.approved, self.f.base)
        with closing(sqlite3.connect(self.f.state_dir / 'db/copied.db', isolation_level=None)) as other:
            self.f.conn.backup(other)
            with self.assertRaisesRegex(ValueError, 'fixture store'):
                PairIntakeLab(other, self.f.definition, self.authority, self.approved, self.f.base)

    def test_approval_rejects_changed_store_identity(self):
        self.lab.approved = SyntheticApproval(self.approved.digest, self.approved.store,
                                              self.approved.device, self.approved.inode + 1)
        with self.assertRaisesRegex(ValueError, 'store changed'):
            self.lab.submit_pair()
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
        self.assertEqual(self.ordinary_count(), 0)

    def test_claim_before_pending_crash_fails_closed(self):
        with mock.patch.object(workflow_recovery, 'reservation', side_effect=RuntimeError('crash after claim')):
            with self.assertRaisesRegex(RuntimeError, 'crash after claim'):
                self.lab.submit_pair()
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_authorization').fetchone()[0], 1)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
        with self.assertRaisesRegex(ValueError, 'incomplete claimed admission'):
            self.lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)

    def test_spacing_blocks_second_root_and_partial_fails_closed(self):
        text = self.f.project_file.read_text().replace('day_gap_hours = 0',
                                                       'day_gap_hours = 1\nnight = "00-00"')
        self.f.project_file.write_text(text)
        authority = PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'), **self.args)
        self.lab.authority, self.lab.approved = authority, SyntheticApproval.for_fixture(authority.proposal_digest())
        with self.assertRaisesRegex(orch.OrchError, 'spacing:'):
            self.lab.submit_pair()
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 1)
        self.assertEqual(len(orch.Store('example').snapshot()['submitted']), 1)
        with self.assertRaisesRegex(ValueError, 'partial or ambiguous pair'):
            self.lab.submit_pair()
        self.assertEqual(self.ordinary_count(), 0)

    def _first_accounting_boundary(self, mutation):
        original = workflow_recovery.commit_accounting
        calls = []
        corrupt = {}
        def intervene(store, st, conn, project, job, pending):
            result = original(store, st, conn, project, job, pending)
            calls.append(job)
            if len(calls) == 1:
                if mutation == 'cancel':
                    conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (job,))
                elif mutation == 'metadata':
                    row = conn.execute('SELECT meta FROM jobs WHERE id=?', (job,)).fetchone()
                    meta = json.loads(row[0]); meta['unexpected'] = 'drift'
                    conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), job))
                elif mutation == 'activity':
                    conn.execute("INSERT INTO events(job_id,ts,kind,msg) VALUES (?,?,'launch','synthetic')", (job, self.now))
                elif mutation == 'receipt':
                    conn.execute("UPDATE workflow_accounting_receipts SET payload='drift' WHERE job=?", (job,))
                elif mutation == 'claim':
                    conn.execute('UPDATE workflow_disk_claims SET bytes=bytes+1 WHERE job=?', (job,))
                elif mutation == 'debit':
                    st['submitted'][0]['ts'] += 1
                    workflow_recovery.durable_state(store, st)
                elif mutation == 'duplicate_state':
                    path = store.path('state.json')
                    raw = path.read_text()
                    corrupt['debits'] = json.loads(raw)['submitted']
                    corrupt['raw'] = raw.replace('{', '{"submitted": [],', 1).encode()
                    path.write_bytes(corrupt['raw'])
            return result
        with mock.patch.object(workflow_recovery, 'commit_accounting', side_effect=intervene):
            with self.assertRaises((ValueError, orch.OrchError)):
                self.lab.submit_pair()
        self.assertEqual(len(calls), 1)
        conn, lab = self.fresh_lab()
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 1)
        staged = conn.execute('SELECT id,idem_key FROM intake_staging').fetchone()
        self.assertEqual(tuple(staged), (calls[0], workflow.node_key(workflow.definition_hash(self.f.definition), 'left')))
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 1)
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_authorization').fetchone()[0], 1)
        if mutation == 'duplicate_state':
            self.assertEqual(len(corrupt['debits']), 1)
            self.assertEqual(corrupt['debits'][0]['job'], calls[0])
            with self.assertRaises(orch.OrchError):
                orch.Store('example').snapshot()
            self.assertEqual(orch.Store('example').path('state.json').read_bytes(), corrupt['raw'])
        else:
            self.assertEqual(len(orch.Store('example').snapshot()['submitted']), 1)
            self.assertEqual(orch.Store('example').snapshot()['submitted'][0]['job'], calls[0])
        self.assert_offline(conn)
        with self.assertRaises((ValueError, orch.OrchError)):
            lab.submit_pair()
        if mutation == 'duplicate_state':
            self.assertEqual(orch.Store('example').path('state.json').read_bytes(), corrupt['raw'])
            with self.assertRaises(orch.OrchError):
                orch.Store('example').snapshot()

    def test_first_accounting_boundary_cancel(self):
        self._first_accounting_boundary('cancel')

    def test_first_accounting_boundary_metadata(self):
        self._first_accounting_boundary('metadata')

    def test_first_accounting_boundary_activity(self):
        self._first_accounting_boundary('activity')

    def test_first_accounting_boundary_receipt(self):
        self._first_accounting_boundary('receipt')

    def test_first_accounting_boundary_claim(self):
        self._first_accounting_boundary('claim')

    def test_first_accounting_boundary_debit(self):
        self._first_accounting_boundary('debit')

    def test_first_accounting_boundary_duplicate_state(self):
        self._first_accounting_boundary('duplicate_state')

    def _second_insertion_boundary(self, mutation):
        original = orch.submit_as_orchestrator
        calls = []
        def intervene(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                with closing(sqlite3.connect(self.f.state_dir / 'db/proctor.db', isolation_level=None)) as other:
                    if mutation == 'activity':
                        other.execute("INSERT INTO events(job_id,ts,kind,msg) SELECT id,?,'launch','synthetic' FROM intake_staging", (self.now,))
                    else:
                        other.execute("UPDATE workflow_accounting_receipts SET payload='drift'")
            return original(*args, **kwargs)
        with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=intervene):
            with self.assertRaises((ValueError, orch.OrchError)):
                self.lab.submit_pair()
        self.assertEqual(len(calls), 2)
        conn, lab = self.fresh_lab()
        self.assertEqual(conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 1)
        first = conn.execute('SELECT id,idem_key FROM intake_staging').fetchone()
        self.assertEqual(first['idem_key'], workflow.node_key(workflow.definition_hash(self.f.definition), 'left'))
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 1)
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        self.assertEqual(len(orch.Store('example').snapshot()['submitted']), 1)
        self.assertEqual(orch.Store('example').snapshot()['submitted'][0]['job'], first['id'])
        self.assertIn('workflow_pending', orch.Store('example').snapshot())
        self.assert_offline(conn)
        with self.assertRaises((ValueError, orch.OrchError)):
            lab.submit_pair()

    def test_second_insertion_boundary_activity(self):
        self._second_insertion_boundary('activity')

    def test_second_insertion_boundary_receipt(self):
        self._second_insertion_boundary('receipt')

    def test_staged_set_changed_before_second_insert_fails_closed(self):
        original = orch.submit_as_orchestrator
        calls = []
        def intervene(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                with closing(sqlite3.connect(self.f.state_dir / 'db/proctor.db', isolation_level=None)) as other:
                    other.execute("UPDATE intake_staging SET title='changed'")
            return original(*args, **kwargs)
        with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=intervene):
            with self.assertRaisesRegex(ValueError, 'complete staged set changed'):
                self.lab.submit_pair()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM main.intake_staging').fetchone()[0], 1)
        self.assertIn('workflow_pending', orch.Store('example').snapshot())
        self.assertEqual(self.ordinary_count(), 0)

    def test_two_processes_serialize_and_replay_under_planner_lock(self):
        ctx = multiprocessing.get_context('fork')
        start = ctx.Event()
        processes, pipes = [], []
        try:
            for _ in range(2):
                parent, child = ctx.Pipe(duplex=False)
                proc = ctx.Process(target=_race_controller,
                    args=(self.f.state_dir / 'db/proctor.db', self.f.definition, self.authority,
                          self.approved, self.f.base, start, child))
                proc.start(); child.close()
                processes.append(proc); pipes.append(parent)
            ready = [p.recv() if p.poll(60) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'ready' for item in ready), ready)
            self.assertEqual(len({item[1] for item in ready}), 2)
            with orch.Store('example').locked(durable=True):
                start.set()
                self.assertFalse(any(p.poll(1) for p in pipes), 'controller passed held planner lock')
            results = [p.recv() if p.poll(180) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'result' for item in results), results)
            self.assertEqual(results[0][1], results[1][1])
            for proc in processes:
                proc.join(20)
                self.assertEqual(proc.exitcode, 0)
            with closing(sqlite3.connect(self.f.state_dir / 'db/proctor.db')) as observer:
                self.assertEqual(observer.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 2)
                self.assertEqual(observer.execute('SELECT count(*) FROM intake_authorization').fetchone()[0], 1)
            self.assertEqual(self.ordinary_count(), 0)
        finally:
            start.set()
            for proc in processes:
                if proc.is_alive():
                    proc.terminate()
                proc.join()
            for pipe in pipes:
                pipe.close()

    def test_two_reserve_processes_serialize_and_replay_under_planner_lock(self):
        # Exactly one pair fits: a double debit would exceed the daily cap.
        settings = self.f.etc / 'settings.toml'
        settings.write_text(settings.read_text().replace('per_day_usd = 20', 'per_day_usd = 10'))
        self.authority = PairAuthority(self.f.definition, 'example', self.f.base, ('left', 'right'), **self.args)
        self.approved = SyntheticApproval.for_fixture(self.authority.proposal_digest())
        self.lab.authority, self.lab.approved = self.authority, self.approved
        jobs = self.lab.submit_pair()
        before, _ = self.fresh_lab()
        self.assert_complete_evidence(before, jobs, False)
        ctx = multiprocessing.get_context('fork')
        start = ctx.Event()
        processes, pipes = [], []
        try:
            for _ in range(2):
                parent, child = ctx.Pipe(duplex=False)
                proc = ctx.Process(target=_race_reserve,
                    args=(self.f.state_dir / 'db/proctor.db', self.f.definition, self.authority,
                          self.approved, self.f.base, jobs, start, child))
                proc.start(); child.close()
                processes.append(proc); pipes.append(parent)
            ready = [p.recv() if p.poll(60) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'ready' for item in ready), ready)
            self.assertEqual(len({item[1] for item in ready}), 2)
            with orch.Store('example').locked(durable=True):
                start.set()
                self.assertFalse(any(p.poll(1) for p in pipes), 'reserve passed held planner lock')
            results = [p.recv() if p.poll(180) else ('timeout', None) for p in pipes]
            self.assertTrue(all(item[0] == 'result' for item in results), results)
            self.assertEqual(results[0][1], results[1][1])
            for proc in processes:
                proc.join(20)
                self.assertEqual(proc.exitcode, 0)
            fresh, lab = self.fresh_lab()
            self.assert_complete_evidence(fresh, jobs, True)
            row = fresh.execute('SELECT run_id,binding_sha256,job1,job2,task_usd,created_at FROM pair_quota_reservations').fetchone()
            self.assertEqual(results[0][1], {'run_id': row[0], 'binding_sha256': row[1],
                'jobs': (row[2], row[3]), 'task_usd': row[4], 'created_at': row[5]})
            self.assertEqual(lab.reserve(jobs), results[0][1])
            self.assert_complete_evidence(fresh, jobs, True)
        finally:
            start.set()
            for proc in processes:
                if proc.is_alive():
                    proc.terminate()
                proc.join()
            for pipe in pipes:
                pipe.close()

    def test_raw_ambiguous_state_is_preserved_before_refusal(self):
        store = orch.Store('example')
        store.snapshot()
        path = store.path('state.json')
        original = path.read_bytes()
        for raw in (b'{"enabled_at":null,"submitted":[{"job":"old","ts":1}]}',
                    b'{"enabled_at":1,"submitted":[],"submitted":[]}',
                    b'{"enabled_at":1,"submitted":[{"job":"old","ts":1}]}',
                    b'{"enabled_at":1,"submitted": ['):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                with self.assertRaises((ValueError, orch.OrchError)):
                    self.lab.submit_pair()
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
                self.assertFalse(self.f.conn.execute("SELECT 1 FROM sqlite_master WHERE name='intake_authorization'").fetchone())
        path.write_bytes(original)
        self.assert_offline(self.f.conn)

    def test_orphan_evidence_holds_before_admission_and_on_replay(self):
        store = orch.Store('example')
        store.snapshot()
        path = store.path('state.json')
        original = path.read_bytes()
        state = json.loads(original)
        state['submitted'].append({'job': 'orphan', 'ts': self.now})
        path.write_text(json.dumps(state))
        raw = path.read_bytes()
        with self.assertRaises((ValueError, orch.OrchError)):
            self.lab.submit_pair()
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(self.f.conn.execute('SELECT count(*) FROM intake_staging').fetchone()[0], 0)
        path.write_bytes(original)
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        state = json.loads(path.read_bytes())
        state['submitted'].append({'job': 'orphan', 'ts': self.now})
        path.write_text(json.dumps(state))
        raw = path.read_bytes()
        for operation in (self.lab.submit_pair, lambda: self.lab.reserve(jobs), lambda: self.lab.wait_third(jobs, 'third')):
            with self.subTest(operation=operation):
                with self.assertRaises((ValueError, orch.OrchError)):
                    operation()
                self.assertEqual(path.read_bytes(), raw)
        self.assert_offline(self.f.conn)

    def test_orphan_receipt_holds_before_consumption_and_on_every_recheck(self):
        store = orch.Store('example')
        store.snapshot()
        path = store.path('state.json')
        self.f.conn.execute('CREATE TABLE workflow_accounting_receipts (project TEXT NOT NULL, key TEXT NOT NULL, job TEXT NOT NULL UNIQUE, ts REAL NOT NULL, lane TEXT NOT NULL, payload TEXT NOT NULL, nonce TEXT NOT NULL, PRIMARY KEY(project,key))')
        orphan = ('example', 'orphan-key', 'orphan-job', self.now, 'main', 'payload', 'f' * 64)
        self.f.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', orphan)
        raw = path.read_bytes()
        with self.assertRaises(ValueError):
            self.lab.submit_pair()
        self.assertEqual(path.read_bytes(), raw)
        self.assertFalse(self.f.conn.execute("SELECT 1 FROM sqlite_master WHERE name='intake_authorization'").fetchone())
        self.assertEqual(tuple(self.f.conn.execute('SELECT * FROM workflow_accounting_receipts').fetchone()), orphan)
        self.f.conn.execute("DELETE FROM workflow_accounting_receipts WHERE key='orphan-key'")
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        self.f.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', orphan)
        raw = path.read_bytes()
        before = [tuple(r) for r in self.f.conn.execute('SELECT * FROM workflow_accounting_receipts ORDER BY key')]
        for operation in (self.lab.submit_pair, lambda: self.lab.reserve(jobs), lambda: self.lab.wait_third(jobs, 'third')):
            with self.subTest(operation=operation):
                with self.assertRaises(ValueError):
                    operation()
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual([tuple(r) for r in self.f.conn.execute('SELECT * FROM workflow_accounting_receipts ORDER BY key')], before)
        self.assert_offline(self.f.conn)

    def test_rechecks_preserve_raw_uninitialized_duplicate_and_malformed_state(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        path = orch.Store('example').path('state.json')
        valid = path.read_bytes()
        state = json.loads(valid)
        state['enabled_at'] = None
        values = (json.dumps(state).encode(), b'{"nested":{"x":1,"x":2}}', b'{"submitted": [')
        for raw in values:
            path.write_bytes(raw)
            for operation in (self.lab.submit_pair, lambda: self.lab.reserve(jobs), lambda: self.lab.wait_third(jobs, 'third')):
                with self.subTest(raw=raw, operation=operation):
                    with self.assertRaises((ValueError, orch.OrchError)):
                        operation()
                    self.assertEqual(path.read_bytes(), raw)
        path.write_bytes(valid)
        self.assert_complete_evidence(self.f.conn, jobs, True)

    def test_missing_state_with_claim_only_never_initialized(self):
        self.run_exit_child('claim')
        conn, lab = self.fresh_lab()
        path = orch.Store('example').path('state.json')
        self.assertFalse(path.exists())
        claim = [tuple(r) for r in conn.execute('SELECT * FROM intake_authorization')]
        self.assertEqual(len(claim), 1)
        for operation in (lab.submit_pair, lambda: lab.reserve(('missing-a', 'missing-b')),
                          lambda: lab.wait_third(('missing-a', 'missing-b'), 'third')):
            with self.assertRaisesRegex(ValueError, 'planner state missing'):
                operation()
            self.assertFalse(path.exists())
            self.assertEqual([tuple(r) for r in conn.execute('SELECT * FROM intake_authorization')], claim)
        self.assert_offline(conn)

    def test_missing_state_with_claim_or_partial_pair_never_reconstructed(self):
        self.run_exit_child('staged')
        conn, lab = self.fresh_lab()
        path = orch.Store('example').path('state.json')
        path.unlink()
        before = [tuple(r) for r in conn.execute('SELECT * FROM intake_staging')]
        claim = [tuple(r) for r in conn.execute('SELECT * FROM intake_authorization')]
        for operation in (lab.submit_pair, lambda: lab.reserve(('missing-a', 'missing-b')),
                          lambda: lab.wait_third(('missing-a', 'missing-b'), 'third')):
            with self.assertRaises((ValueError, orch.OrchError, FileNotFoundError)):
                operation()
            self.assertFalse(path.exists())
            self.assertEqual([tuple(r) for r in conn.execute('SELECT * FROM intake_staging')], before)
            self.assertEqual([tuple(r) for r in conn.execute('SELECT * FROM intake_authorization')], claim)
        self.assert_offline(conn)

    def test_missing_state_with_completed_pair_never_reconstructed(self):
        jobs = self.lab.submit_pair()
        self.lab.reserve(jobs)
        path = orch.Store('example').path('state.json')
        path.unlink()
        tables = ('intake_staging', 'intake_authorization', 'workflow_disk_claims',
                  'workflow_accounting_receipts', 'pair_quota_reservations')
        before = {table: [tuple(r) for r in self.f.conn.execute('SELECT * FROM ' + table)] for table in tables}
        for operation in (self.lab.submit_pair, lambda: self.lab.reserve(jobs), lambda: self.lab.wait_third(jobs, 'third')):
            with self.assertRaises((ValueError, orch.OrchError, FileNotFoundError)):
                operation()
            self.assertFalse(path.exists())
            self.assertEqual({table: [tuple(r) for r in self.f.conn.execute('SELECT * FROM ' + table)] for table in tables}, before)
        self.assert_offline(self.f.conn)

    def test_orphan_receipt_after_first_accounting_blocks_partner(self):
        original = workflow_recovery.commit_accounting
        calls = []
        def inject(store, st, conn, project, job, pending):
            result = original(store, st, conn, project, job, pending)
            calls.append(job)
            if len(calls) == 1:
                conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)',
                             (project, 'orphan-key', 'orphan-job', pending['ts'], pending['lane'], pending['payload'], 'f' * 64))
            return result
        with mock.patch.object(workflow_recovery, 'commit_accounting', side_effect=inject):
            with self.assertRaises(ValueError):
                self.lab.submit_pair()
        conn, lab = self.fresh_lab()
        self.assertEqual(len(calls), 1)
        self.assertEqual([r[0] for r in conn.execute('SELECT id FROM intake_staging')], calls)
        self.assertEqual({r[0] for r in conn.execute('SELECT job FROM workflow_accounting_receipts')}, {calls[0], 'orphan-job'})
        self.assertEqual(conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        state = orch.Store('example').snapshot()
        self.assertEqual(len(state['submitted']), 1)
        self.assertEqual(state['submitted'][0]['job'], calls[0])
        with self.assertRaises(ValueError):
            lab.submit_pair()
        self.assert_offline(conn)

    def test_staging_cannot_be_written_to_normal_jobs(self):
        with self.assertRaisesRegex(sqlite3.DatabaseError, 'not authorized'):
            self.f.conn.execute("INSERT INTO main.jobs(id) VALUES ('escape')")
        self.assertEqual(self.ordinary_count(), 0)


if __name__ == '__main__':
    unittest.main()
