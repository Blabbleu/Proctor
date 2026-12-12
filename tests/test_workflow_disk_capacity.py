import argparse
import contextlib
import io
import json
import multiprocessing
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proctor import common, db, orch, workflow, workflow_recovery, disk_capacity

ROOT = Path(__file__).resolve().parents[1]
G = 1024 ** 3
POLICY = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3,
          'validation_gib': 2, 'integration_gib': 1}


def connect(path):
    conn = sqlite3.connect(path, isolation_level=None, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def insert_job(conn, project, key, nonce, job):
    conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (job, project, 'synthetic', 'synthetic', '[]', 'mock', 'queued', key, 1,
                  json.dumps({'origin': 'orchestrator', 'workflow_reservation': nonce})))


def race(state, project, start, results):
    common.STATE = Path(state)
    conn = connect(common.STATE / 'db/proctor.db')
    start.wait()
    try:
        conn.execute('BEGIN IMMEDIATE')
        insert_job(conn, project, 'key', 'nonce-' + project, 'job-' + project)
        with mock.patch.object(disk_capacity, 'available_bytes', return_value=31 * G):
            disk_capacity.reserve(conn, {'workflow_disk_capacity': dict(POLICY, worker_gib=8)}, project, 'key', 'nonce-' + project, 'job-' + project)
        conn.execute('COMMIT')
        results.put('admitted')
    except Exception as e:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        results.put(type(e).__name__ + ':' + str(e))
    finally:
        conn.close()


class DiskCapacityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / 'state'
        (self.state / 'db').mkdir(parents=True)
        self.patcher = mock.patch.object(common, 'STATE', self.state)
        self.patcher.start()
        self.conn = connect(self.state / 'db/proctor.db')
        self.conn.executescript('BEGIN;\n' + db.SCHEMA + '\nCOMMIT;')

    def tearDown(self):
        self.conn.close()
        self.patcher.stop()
        self.tmp.cleanup()

    def reserve(self, settings=None, project='one', key='key', nonce='nonce', job='job', free=31*G):
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            insert_job(self.conn, project, key, nonce, job)
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=free):
                disk_capacity.reserve(self.conn, settings if settings is not None else {'workflow_disk_capacity': POLICY}, project, key, nonce, job)
            self.conn.execute('COMMIT')
        except BaseException:
            self.conn.execute('ROLLBACK')
            raise

    def test_real_process_contention_and_restart(self):
        start = multiprocessing.Event()
        results = multiprocessing.Queue()
        processes = [multiprocessing.Process(target=race, args=(str(self.state), p, start, results)) for p in ('a', 'b')]
        for p in processes: p.start()
        start.set()
        values = [results.get(timeout=20) for _ in processes]
        for p in processes:
            p.join(20)
            self.assertEqual(p.exitcode, 0)
        self.assertEqual(values.count('admitted'), 1, values)
        self.assertTrue(any('capacity' in x for x in values if x != 'admitted'), values)
        self.conn.close(); self.conn = connect(self.state / 'db/proctor.db')
        with self.assertRaisesRegex(disk_capacity.CapacityError, 'capacity'):
            self.reserve(settings={'workflow_disk_capacity': dict(POLICY, worker_gib=8)}, project='new')
        self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)

    def test_unknown_low_malformed_and_drift_fail_closed(self):
        with self.assertRaises(disk_capacity.CapacityError): self.reserve(free=24*G)
        with mock.patch.object(disk_capacity, 'available_bytes', side_effect=OSError('unknown')):
            self.conn.execute('BEGIN IMMEDIATE')
            try:
                insert_job(self.conn, 'a', 'k', 'n', 'j')
                with self.assertRaisesRegex(disk_capacity.CapacityError, 'measurement or accounting'):
                    disk_capacity.reserve(self.conn, {'workflow_disk_capacity': POLICY}, 'a', 'k', 'n', 'j')
            finally: self.conn.execute('ROLLBACK')
        self.reserve()
        with self.assertRaises(disk_capacity.CapacityError): self.reserve(settings={}, project='two', job='job2')
        with self.assertRaises(disk_capacity.CapacityError): self.reserve(settings={'workflow_disk_capacity': dict(POLICY, worker_gib=1)}, project='two', job='job2')
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.reserve(self.conn, {'workflow_disk_capacity': POLICY}, 'two', 'key', 'other', 'job')
        finally:
            self.conn.execute('ROLLBACK')

    def test_reservation_rolls_back_with_job_transaction(self):
        self.conn.execute('BEGIN IMMEDIATE')
        insert_job(self.conn, 'one', 'key', 'nonce', 'job')
        with mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G):
            disk_capacity.reserve(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')
        self.conn.execute('ROLLBACK')
        self.reserve(project='two')
        self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)

    def test_advance_crash_reconcile_and_replay_keep_single_claim(self):
        etc = self.root / 'etc'; shutil.copytree(ROOT / 'config', etc)
        project = etc / 'projects/example/project.toml'
        project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
        definition = workflow.read_definition(ROOT / 'tests/fixtures/workflow-diamond.json')
        node = definition['nodes'][0]
        ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
        with mock.patch.object(common, 'ETC', etc):
            original_settings = orch.load_settings()
        original_settings['workflow_disk_capacity'] = POLICY
        real = orch.submit_as_orchestrator
        def crash(*args):
            real(*args)
            raise RuntimeError('crash')
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=original_settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=crash):
                with self.assertRaisesRegex(RuntimeError, 'crash'): orch.cmd_submit(ns, self.conn)
            self.conn.close(); self.conn = connect(self.state / 'db/proctor.db')
            self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)
            workflow_recovery.reconcile(definition, node['id'], self.conn)
            orch.cmd_submit(ns, self.conn)
            self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 1)

    def test_verified_available_uses_unprivileged_blocks(self):
        class Stat: f_frsize = 4096; f_bavail = 123; f_bfree = 999; f_blocks = 1000
        with mock.patch('os.statvfs', return_value=Stat()):
            self.assertEqual(disk_capacity.available_bytes(), 4096 * 123)

    def test_raw_start_and_post_reservation_floor_boundaries(self):
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(free=25*G-1)
        self.reserve(free=25*G)
        self.reserve(project='two', job='job2', free=28*G)
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(project='three', job='job3', free=28*G-1)
        self.reserve(project='three', job='job3', free=28*G)

    def test_invalid_statvfs_bounds(self):
        class Stat: f_frsize = 4096; f_bavail = 10; f_bfree = 9; f_blocks = 20
        with mock.patch('os.statvfs', return_value=Stat()):
            with self.assertRaises(disk_capacity.CapacityError): disk_capacity.available_bytes()
        Stat.f_bfree = 21
        with mock.patch('os.statvfs', return_value=Stat()):
            with self.assertRaises(disk_capacity.CapacityError): disk_capacity.available_bytes()
        Stat.f_bfree = 10; Stat.f_blocks = 1 << 62
        with mock.patch('os.statvfs', return_value=Stat()):
            with self.assertRaises(disk_capacity.CapacityError): disk_capacity.available_bytes()
        Stat.f_blocks = 20; Stat.f_frsize = True
        with mock.patch('os.statvfs', return_value=Stat()):
            with self.assertRaises(disk_capacity.CapacityError): disk_capacity.available_bytes()

    def test_start_policy_cannot_be_lowered_below_25(self):
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(settings={'workflow_disk_capacity': dict(POLICY, start_gib=24)}, free=100*G)

    def test_missing_claim_table_fails_closed(self):
        self.reserve()
        self.conn.execute('DROP TABLE workflow_disk_claims')
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(project='two', job='job2', free=100*G)

    def test_drift_in_existing_claim_refuses_next_admission_and_replay(self):
        self.reserve()
        self.conn.execute('UPDATE workflow_disk_claims SET bytes=1')
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(project='two', job='job2', free=100*G)
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')

    def test_wrong_owner_and_unclaimed_workflow_refuse_next_admission(self):
        self.reserve()
        self.conn.execute("UPDATE workflow_disk_claims SET nonce='wrong'")
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(project='two', job='job2', free=100*G)
        self.conn.execute("UPDATE workflow_disk_claims SET nonce='nonce'")
        insert_job(self.conn, 'legacy', 'workflow-legacy-node', 'legacy', 'legacy-job')
        with self.assertRaises(disk_capacity.CapacityError):
            self.reserve(project='two', job='job2', free=100*G)
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')

    def test_missing_policy_and_other_job_drift_refuse_replay(self):
        self.reserve()
        self.reserve(project='two', job='job2', free=100*G)
        self.conn.execute("UPDATE workflow_disk_claims SET bytes=1 WHERE job='job2'")
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')
        self.conn.execute("UPDATE workflow_disk_claims SET bytes=? WHERE job='job2'", (6*G,))
        self.conn.execute('DROP TABLE workflow_disk_policy')
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')
        self.conn.execute('DROP TABLE workflow_disk_claims')
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.check_policy(self.conn, {'workflow_disk_capacity': POLICY})

    def test_real_submit_denial_clears_hold_but_uncertain_error_retains_it(self):
        self.conn.close(); self.conn = db.connect(self.state / 'db/proctor.db')
        self.assertEqual(self.conn.execute('pragma journal_mode').fetchone()[0], 'wal')
        etc = self.root / 'etc'; shutil.copytree(ROOT / 'config', etc)
        project = etc / 'projects/example/project.toml'
        project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
        definition = workflow.read_definition(ROOT / 'tests/fixtures/workflow-diamond.json')
        node = definition['nodes'][0]
        ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
        with mock.patch.object(common, 'ETC', etc):
            settings = orch.load_settings()
        settings['workflow_disk_capacity'] = POLICY
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=24*G):
                with self.assertRaisesRegex(orch.OrchError, 'insufficient disk capacity'):
                    orch.cmd_submit(ns, self.conn)
            saved = orch.Store('example').snapshot(init=False)
            self.assertNotIn('workflow_pending', saved)
            self.assertEqual(saved['submitted'], [])
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 0)
            with mock.patch.object(disk_capacity, 'available_bytes', side_effect=OSError('unknown')):
                with self.assertRaises(orch.OrchError):
                    orch.cmd_submit(ns, self.conn)
            saved = orch.Store('example').snapshot(init=False)
            self.assertIn('workflow_pending', saved)
            self.assertEqual(saved['submitted'], [])
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 0)

    def setup_submit(self):
        etc = self.root / 'etc'; shutil.copytree(ROOT / 'config', etc)
        project = etc / 'projects/example/project.toml'
        project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
        definition = workflow.read_definition(ROOT / 'tests/fixtures/workflow-diamond.json')
        node = definition['nodes'][0]
        ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
        with mock.patch.object(common, 'ETC', etc): settings = orch.load_settings()
        settings['workflow_disk_capacity'] = POLICY
        return etc, settings, definition, node, ns

    def test_capacity_wait_denial_restart_status_and_retry(self):
        etc, settings, definition, node, ns = self.setup_submit()
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=24*G):
                for _ in range(2):
                    with self.assertRaisesRegex(orch.OrchError, 'insufficient disk capacity'):
                        orch.cmd_submit(ns, self.conn)
                path = self.root / 'workflow.json'
                path.write_text(json.dumps(definition))
                with self.assertRaises(SystemExit) as refused:
                    workflow.dispatch(argparse.Namespace(workflow_cmd='advance', definition=str(path), node=node['id']), self.conn)
                self.assertIn('insufficient disk capacity', str(refused.exception.code))
            store = orch.Store('example')
            before = store.snapshot(init=False)
            self.assertEqual(before['workflow_capacity_waits'], {ns.workflow_key: disk_capacity.policy(settings)})
            self.assertNotIn('workflow_pending', before)
            self.assertEqual(before['submitted'], [])
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 0)
            self.assertFalse(disk_capacity.claim_exists(self.conn, 'example', ns.workflow_key))
            self.assertEqual(self.conn.execute('select count(*) from workflow_accounting_receipts').fetchone()[0], 0)
            self.conn.close(); self.conn = connect(self.state / 'db/proctor.db')
            state_path = store.path('state.json'); data = state_path.read_bytes()
            info = workflow.inspect_workflow(definition, self.conn)
            self.assertEqual(state_path.read_bytes(), data)
            self.assertTrue(info['nodes'][0]['capacity_wait'])
            self.assertEqual(info['nodes'][0]['eligibility'], 'eligible')
            self.assertFalse(info['nodes'][1]['capacity_wait'])
            self.assertEqual(info['nodes'][1]['eligibility'], 'blocked')
            with mock.patch('proctor.dependency_proof.collect', side_effect=orch.OrchError('dependency blocked')):
                blocked = workflow.inspect_workflow(definition, self.conn)['nodes'][0]
                self.assertTrue(blocked['capacity_wait'])
                self.assertEqual((blocked['eligibility'], blocked['reason'], blocked['job']), ('blocked', 'dependency blocked', None))
                with self.assertRaisesRegex(orch.OrchError, 'dependency blocked'):
                    orch.cmd_submit(ns, self.conn)
            altered = json.loads(json.dumps(definition)); altered['nodes'][0]['title'] += ' other'
            self.assertFalse(workflow.inspect_workflow(altered, self.conn)['nodes'][0]['capacity_wait'])
            for drift in ({}, {'workflow_disk_capacity': dict(POLICY, worker_gib=4)}):
                with mock.patch.object(orch, 'load_settings', return_value=drift), mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G):
                    with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
                self.assertEqual(store.snapshot(init=False)['workflow_capacity_waits'], before['workflow_capacity_waits'])
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G) as measured:
                orch.cmd_submit(ns, self.conn)
                orch.cmd_submit(ns, self.conn)
                self.assertEqual(measured.call_count, 1)
            after = store.snapshot(init=False)
            self.assertFalse(after.get('workflow_capacity_waits'))
            self.assertEqual(len(after['submitted']), 1)
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 1)
            self.assertEqual(self.conn.execute('select count(*),sum(bytes) from workflow_disk_claims').fetchone()[:], (1, 6*G))
            self.assertEqual(self.conn.execute('select count(*) from workflow_accounting_receipts').fetchone()[0], 1)

    def test_capacity_wait_unknown_reconcile_and_crash_recovery(self):
        etc, settings, definition, node, ns = self.setup_submit()
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(disk_capacity, 'available_bytes', side_effect=OSError('unknown')):
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
            store = orch.Store('example')
            self.assertFalse(store.snapshot(init=False).get('workflow_capacity_waits'))
            workflow_recovery.reconcile(definition, node['id'], self.conn)
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=24*G):
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
            with mock.patch.object(disk_capacity, 'available_bytes', side_effect=OSError('unknown')):
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
            self.assertTrue(store.snapshot(init=False)['workflow_capacity_waits'])
            workflow_recovery.reconcile(definition, node['id'], self.conn)
            self.assertTrue(store.snapshot(init=False)['workflow_capacity_waits'])
            real = orch.submit_as_orchestrator
            def crash(*args):
                real(*args)
                raise RuntimeError('after commit')
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G), mock.patch.object(orch, 'submit_as_orchestrator', side_effect=crash):
                with self.assertRaises(RuntimeError): orch.cmd_submit(ns, self.conn)
            self.assertTrue(store.snapshot(init=False)['workflow_capacity_waits'])
            self.assertEqual(workflow_recovery.reconcile(definition, node['id'], self.conn)['result'], 'recovered')
            self.assertFalse(store.snapshot(init=False).get('workflow_capacity_waits'))
            self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)

    def test_capacity_wait_malformed_fails_closed(self):
        etc, settings, definition, node, ns = self.setup_submit()
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            store = orch.Store('example')
            for bad in ([], {'bad': 'bad'}, {ns.workflow_key: 'bad'}, {ns.workflow_key: None}):
                with store.locked() as st: st['workflow_capacity_waits'] = bad
                with self.assertRaises(workflow.WorkflowError): workflow.inspect_workflow(definition, self.conn)
                with self.assertRaises((orch.OrchError, workflow.WorkflowError)):
                    orch.cmd_submit(ns, self.conn)
                self.assertEqual(store.snapshot(init=False)['workflow_capacity_waits'], bad)
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 0)

    def test_capacity_wait_bound_and_ambiguous_denial(self):
        etc, settings, definition, node, ns = self.setup_submit()
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            store = orch.Store('example')
            pin = disk_capacity.policy(settings)
            waits = {workflow.node_key(f'{i:064x}', 'node'): pin for i in range(128)}
            with store.locked() as st: st['workflow_capacity_waits'] = waits
            with self.assertRaisesRegex(orch.OrchError, 'limit'):
                orch.cmd_submit(ns, self.conn)
            self.assertEqual(store.snapshot(init=False)['workflow_capacity_waits'], waits)
            self.assertNotIn('workflow_pending', store.snapshot(init=False))
            with store.locked() as st: st['workflow_capacity_waits'] = dict(waits, **{ns.workflow_key: pin})
            with self.assertRaises(workflow.WorkflowError): workflow.inspect_workflow(definition, self.conn)
            with store.locked() as st: st['workflow_capacity_waits'] = {}
            def ambiguous(*args):
                self.conn.execute('BEGIN IMMEDIATE')
                raise disk_capacity.CapacityDenied('ambiguous rollback')
            try:
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=ambiguous):
                    with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
                state = store.snapshot(init=False)
                self.assertIn('workflow_pending', state)
                self.assertFalse(state['workflow_capacity_waits'])
            finally:
                if self.conn.in_transaction: self.conn.execute('ROLLBACK')

    def test_capacity_wait_process_restart_and_exact_clear(self):
        etc, settings, definition, node, ns = self.setup_submit()
        settings_file = etc / 'settings.toml'
        settings_file.write_text(settings_file.read_text() + '\n[workflow_disk_capacity]\nenabled = true\nisolated_lab = true\nworker_gib = 3\nvalidation_gib = 2\nintegration_gib = 1\n')
        fixture = self.root / 'definition.json'
        fixture.write_text(json.dumps(definition))
        second = json.loads(json.dumps(definition))
        second['nodes'][0]['title'] = 'A different synthetic workflow title'
        fixture2 = self.root / 'definition2.json'
        fixture2.write_text(json.dumps(second))
        key2 = workflow.node_key(workflow.definition_hash(second), node['id'])
        script = '''import argparse, contextlib, io, json, os, sys
from proctor import db, disk_capacity, orch, workflow, workflow_recovery
conn = db.connect(os.environ['PROCTOR_STATE'] + '/db/proctor.db')
definition = workflow.read_definition(sys.argv[1])
node = definition['nodes'][0]
key = workflow.node_key(workflow.definition_hash(definition), node['id'])
ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=key)
action = sys.argv[2]
disk_capacity.available_bytes = lambda: (24 if action == 'deny' else 100) * 1024 ** 3
if action == 'status':
    print(json.dumps(workflow.inspect_workflow(definition, conn)))
elif action == 'recover':
    print(json.dumps(workflow_recovery.reconcile(definition, node['id'], conn)))
else:
    if action == 'crash':
        submit = orch.submit_as_orchestrator
        def crash(*args):
            submit(*args)
            os._exit(77)
        orch.submit_as_orchestrator = crash
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            orch.cmd_submit(ns, conn)
        except orch.OrchError as exc:
            if action != 'deny' or 'insufficient disk capacity' not in str(exc): raise
            sys.exit(5)
    if action == 'deny': sys.exit(1)
'''
        env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(self.state))
        def run(path, action):
            return subprocess.run([sys.executable, '-B', '-c', script, str(path), action], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        for path in (fixture, fixture, fixture2):
            result = run(path, 'deny')
            self.assertEqual(result.returncode, 5, result.stderr)
        state_path = self.state / 'orch/example/state.json'
        before = state_path.read_bytes()
        result = run(fixture, 'status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['nodes'][0]['capacity_wait'])
        self.assertEqual(state_path.read_bytes(), before)
        self.assertEqual(set(json.loads(before)['workflow_capacity_waits']), {ns.workflow_key, key2})
        result = run(fixture, 'crash')
        self.assertEqual(result.returncode, 77, result.stderr)
        result = run(fixture, 'recover')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['result'], 'recovered')
        saved = json.loads(state_path.read_text())
        self.assertEqual(set(saved['workflow_capacity_waits']), {key2})
        self.assertEqual(len(saved['submitted']), 1)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 1)

    def test_lab_process_death_around_job_claim_commit(self):
        child_script = '''import argparse, contextlib, io, json, os, sys
from proctor import db, disk_capacity, orch, workflow, workflow_recovery
conn = db.connect(os.environ['PROCTOR_STATE'] + '/db/proctor.db')
definition = workflow.read_definition(sys.argv[1])
node = definition['nodes'][0]
ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
disk_capacity.available_bytes = lambda: 100 * 1024 ** 3
if os.environ['ACTION'] == 'crash':
    if os.environ['POINT'] == 'before':
        reserve = disk_capacity.reserve
        def die_before(*args):
            reserve(*args)
            assert conn.in_transaction
            assert conn.execute('SELECT count(*) FROM jobs').fetchone()[0] == 1
            assert conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0] == 1
            os._exit(77)
        disk_capacity.reserve = die_before
    else:
        submit = orch.submit_as_orchestrator
        def die_after(*args):
            submit(*args)
            assert not conn.in_transaction
            os._exit(77)
        orch.submit_as_orchestrator = die_after
    orch.cmd_submit(ns, conn)
else:
    with contextlib.closing(conn), contextlib.redirect_stdout(io.StringIO()):
        result = workflow_recovery.reconcile(definition, node['id'], conn)
        orch.cmd_submit(ns, conn)
        orch.cmd_submit(ns, conn)
    print(json.dumps(result))
'''
        fixture = str(ROOT / 'tests/fixtures/workflow-diamond.json')
        for point in ('before', 'after'):
            with self.subTest(point=point), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                etc = root / 'etc'; shutil.copytree(ROOT / 'config', etc)
                project = etc / 'projects/example/project.toml'
                project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
                settings = etc / 'settings.toml'
                settings.write_text(settings.read_text() + '\n[workflow_disk_capacity]\nenabled = true\nisolated_lab = true\nworker_gib = 3\nvalidation_gib = 2\nintegration_gib = 1\n')
                state = root / 'state'; (state / 'db').mkdir(parents=True)
                with contextlib.closing(db.connect(state / 'db/proctor.db')) as conn:
                    db.init(conn)
                env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state), POINT=point, ACTION='crash')
                child = subprocess.run([sys.executable, '-B', '-c', child_script, fixture], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
                self.assertEqual(child.returncode, 77, (child.stdout, child.stderr))
                state_file = state / 'orch/example/state.json'
                before = json.loads(state_file.read_text())
                pending = before['workflow_pending']
                self.assertEqual(pending['version'], 2)
                self.assertEqual(before['submitted'], [])
                with contextlib.closing(connect(state / 'db/proctor.db')) as conn:
                    self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], int(point == 'after'))
                    has_claims = conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='workflow_disk_claims'").fetchone()[0]
                    if point == 'before':
                        self.assertEqual(has_claims, 0)
                    else:
                        self.assertEqual(conn.execute('SELECT count(*),sum(bytes) FROM workflow_disk_claims').fetchone()[:], (1, 6*G))
                env['ACTION'] = 'recover'
                recovered = subprocess.run([sys.executable, '-B', '-c', child_script, fixture], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
                self.assertEqual(recovered.returncode, 0, (recovered.stdout, recovered.stderr))
                result = json.loads(recovered.stdout)
                self.assertEqual(result['result'], 'cleared' if point == 'before' else 'recovered')
                saved = json.loads(state_file.read_text())
                self.assertNotIn('workflow_pending', saved)
                self.assertEqual(len(saved['submitted']), 1)
                if point == 'after':
                    self.assertEqual(saved['submitted'][0]['ts'], pending['ts'])
                    self.assertEqual(saved['submitted'][0]['job'], result['id'])
                with contextlib.closing(connect(state / 'db/proctor.db')) as conn:
                    jobs = conn.execute('SELECT id,project,idem_key,meta FROM jobs').fetchall()
                    claims = conn.execute('SELECT project,key,nonce,job,bytes FROM workflow_disk_claims').fetchall()
                    receipts = conn.execute('SELECT project,key,nonce,job,ts FROM workflow_accounting_receipts').fetchall()
                    self.assertEqual((len(jobs), len(claims), len(receipts)), (1, 1, 1))
                    job, claim, receipt = jobs[0], claims[0], receipts[0]
                    self.assertEqual((claim['project'], claim['key'], claim['job'], claim['bytes']), (job['project'], job['idem_key'], job['id'], 6*G))
                    self.assertEqual(claim['nonce'], json.loads(job['meta'])['workflow_reservation'])
                    self.assertEqual((receipt['project'], receipt['key'], receipt['nonce'], receipt['job']), (claim['project'], claim['key'], claim['nonce'], claim['job']))
                    self.assertEqual((saved['submitted'][0]['job'], saved['submitted'][0]['ts']), (job['id'], receipt['ts']))
                    if point == 'after':
                        self.assertEqual(claim['nonce'], pending['nonce'])

    def test_reconcile_refuses_caller_write_transaction_before_inspection(self):
        self.conn.execute('CREATE TEMP TABLE caller_data (value INTEGER)')
        self.conn.execute('BEGIN IMMEDIATE')
        self.conn.execute('INSERT INTO caller_data VALUES (42)')
        statements = []
        self.conn.set_trace_callback(statements.append)
        try:
            with mock.patch.object(workflow, 'inspect_workflow', side_effect=AssertionError('inspected')), mock.patch.object(orch, 'Store', side_effect=AssertionError('opened store')):
                with self.assertRaisesRegex(workflow.WorkflowError, 'transaction'):
                    workflow_recovery.reconcile({}, 'unused', self.conn)
            self.assertEqual(statements, [])
            self.assertTrue(self.conn.in_transaction)
            self.assertEqual(self.conn.execute('SELECT value FROM caller_data').fetchone()[0], 42)
        finally:
            self.conn.set_trace_callback(None)
            self.conn.execute('ROLLBACK')
        self.assertEqual(self.conn.execute('SELECT count(*) FROM caller_data').fetchone()[0], 0)

    def test_wal_stale_reader_reconcile_preserves_hold(self):
        self._check_wal_stale_reader_reconcile_preserves_hold(implicit=False)

    def test_wal_stale_cursor_reconcile_preserves_hold(self):
        self._check_wal_stale_reader_reconcile_preserves_hold(implicit=True)

    def _check_wal_stale_reader_reconcile_preserves_hold(self, implicit):
        etc, settings, definition, node, ns = self.setup_submit()
        self.conn.close(); self.conn = db.connect(self.state / 'db/proctor.db')
        self.assertEqual(self.conn.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        reader = connect(self.state / 'db/proctor.db')
        real = orch.submit_as_orchestrator
        def crash(*args):
            real(*args)
            raise RuntimeError('after commit')
        cursor = None
        try:
            if implicit:
                cursor = reader.execute('SELECT name FROM main.sqlite_master')
                self.assertIsNotNone(cursor.fetchone())
                self.assertFalse(reader.in_transaction)
            else:
                reader.execute('BEGIN')
            self.assertEqual(reader.execute('SELECT count(*) FROM jobs').fetchone()[0], 0)
            with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G), contextlib.redirect_stdout(io.StringIO()):
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=crash):
                    with self.assertRaisesRegex(RuntimeError, 'after commit'):
                        orch.cmd_submit(ns, self.conn)
                store = orch.Store('example')
                before = store.snapshot(init=False)
                self.assertEqual(before['workflow_pending']['version'], 2)
                self.assertEqual(before['submitted'], [])
                self.assertEqual(self.conn.execute('SELECT count(*),sum(bytes) FROM workflow_disk_claims').fetchone()[:], (1, 6*G))
                if implicit:
                    self.assertEqual(self.conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
                    self.assertEqual(reader.execute('SELECT count(*) FROM jobs').fetchone()[0], 0)
                    self.assertFalse(reader.in_transaction)
                statements = []
                reader.set_trace_callback(statements.append)
                with self.assertRaisesRegex(workflow.WorkflowError, 'snapshot' if implicit else 'transaction'):
                    workflow_recovery.reconcile(definition, node['id'], reader)
                reader.set_trace_callback(None)
                if implicit:
                    self.assertFalse(reader.in_transaction)
                else:
                    self.assertEqual(statements, [])
                    self.assertTrue(reader.in_transaction)
                self.assertEqual(store.snapshot(init=False), before)
                if implicit:
                    assert cursor is not None
                    cursor.close()
                else:
                    reader.execute('ROLLBACK')
                result = workflow_recovery.reconcile(definition, node['id'], reader)
                self.assertEqual(result['result'], 'recovered')
                saved = store.snapshot(init=False)
                self.assertNotIn('workflow_pending', saved)
                self.assertEqual(saved['submitted'], [{'job': result['id'], 'ts': before['workflow_pending']['ts']}])
                self.assertEqual(reader.execute('SELECT count(*),sum(bytes) FROM workflow_disk_claims').fetchone()[:], (1, 6*G))
                self.assertEqual(reader.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 1)
                orch.cmd_submit(ns, reader)
                self.assertEqual(len(store.snapshot(init=False)['submitted']), 1)
                self.assertEqual(reader.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
                self.assertEqual(reader.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)
        finally:
            reader.close()

    def test_wal_low_then_safe_retry_single_debit_and_claim(self):
        etc, settings, definition, node, ns = self.setup_submit()
        self.conn.close(); self.conn = db.connect(self.state / 'db/proctor.db')
        self.assertEqual(self.conn.execute('pragma journal_mode').fetchone()[0], 'wal')
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=24*G):
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 0)
            self.assertNotIn('workflow_pending', orch.Store('example').snapshot(init=False))
            with mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G):
                orch.cmd_submit(ns, self.conn)
                orch.cmd_submit(ns, self.conn)
            saved = orch.Store('example').snapshot(init=False)
            self.assertEqual(len(saved['submitted']), 1)
            self.assertEqual(self.conn.execute('select count(*) from jobs').fetchone()[0], 1)
            self.assertEqual(self.conn.execute('select count(*),sum(bytes) from workflow_disk_claims').fetchone()[:], (1, 6*G))
            self.assertEqual(self.conn.execute('select count(*) from workflow_accounting_receipts').fetchone()[0], 1)
            project = common.load_project('example')
            cap = orch.capacity(self.conn, settings, 'example', project, saved, orch.BranchView(project), 'mock')
            self.assertEqual(cap['tasks_today'], 1)

    def test_terminal_job_never_frees_slot(self):
        settings = {'workflow_disk_capacity': dict(POLICY, worker_gib=8)}
        self.reserve(settings=settings, free=25*G)
        self.conn.execute("UPDATE jobs SET state='failed' WHERE id='job'")
        with self.assertRaises(disk_capacity.CapacityDenied): self.reserve(settings=settings, project='two', job='job2', free=25*G)
        self.assertEqual(self.conn.execute('select count(*) from workflow_disk_claims').fetchone()[0], 1)

    def test_wrong_ledger_cannot_clear_hold_or_replay(self):
        etc, settings, definition, node, ns = self.setup_submit()
        real = orch.submit_as_orchestrator
        def crash(*args):
            real(*args)
            raise RuntimeError('crash')
        wrong = db.connect(self.root / 'copy.db')
        try:
            with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G), contextlib.redirect_stdout(io.StringIO()):
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=crash):
                    with self.assertRaises(RuntimeError): orch.cmd_submit(ns, self.conn)
                db.init(wrong)
                with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], wrong)
                self.assertIn('workflow_pending', orch.Store('example').snapshot(init=False))
                workflow_recovery.reconcile(definition, node['id'], self.conn)
                self.conn.backup(wrong)
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, wrong)
                self.assertEqual(len(orch.Store('example').snapshot(init=False)['submitted']), 1)
        finally: wrong.close()

    def test_preinsert_lab_hold_pins_policy_and_ledger(self):
        etc, settings, definition, node, ns = self.setup_submit()
        wrong = db.connect(self.root / 'wrong.db')
        try:
            db.init(wrong)
            with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=RuntimeError('before insert')):
                    with self.assertRaises(RuntimeError): orch.cmd_submit(ns, self.conn)
                pending = orch.Store('example').snapshot(init=False)['workflow_pending']
                self.assertEqual(pending['version'], 2)
                self.assertEqual(pending['disk_policy'], disk_capacity.policy(settings))
                for altered in ({}, {'workflow_disk_capacity': dict(POLICY, worker_gib=4)}):
                    with mock.patch.object(orch, 'load_settings', return_value=altered):
                        with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], self.conn)
                    self.assertEqual(orch.Store('example').snapshot(init=False)['workflow_pending'], pending)
                with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], wrong)
                self.assertEqual(orch.Store('example').snapshot(init=False)['workflow_pending'], pending)
                self.assertEqual(workflow_recovery.reconcile(definition, node['id'], self.conn)['result'], 'cleared')
        finally: wrong.close()

    def test_serial_v1_recovery_needs_no_settings_but_rejects_lab_tables(self):
        etc, settings, definition, node, ns = self.setup_submit()
        settings.pop('workflow_disk_capacity')
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=RuntimeError('before insert')):
                with self.assertRaises(RuntimeError): orch.cmd_submit(ns, self.conn)
            pending = orch.Store('example').snapshot(init=False)['workflow_pending']
            self.assertEqual(pending['version'], 1)
            self.conn.execute('CREATE TABLE workflow_disk_policy (id INTEGER, policy TEXT)')
            with mock.patch.object(orch, 'load_settings', side_effect=AssertionError('settings read')):
                with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], self.conn)
                self.assertEqual(orch.Store('example').snapshot(init=False)['workflow_pending'], pending)
                self.conn.execute('DROP TABLE workflow_disk_policy')
                self.assertEqual(workflow_recovery.reconcile(definition, node['id'], self.conn)['result'], 'cleared')

    def test_wal_policy_check_uses_one_snapshot(self):
        self.conn.execute('PRAGMA journal_mode=WAL')
        writer = connect(self.state / 'db/proctor.db')
        original = disk_capacity._table_exists
        fired = []
        def interleave(conn, name):
            result = original(conn, name)
            if not fired and name == 'workflow_disk_policy':
                fired.append(True)
                writer.execute('BEGIN IMMEDIATE')
                writer.execute('CREATE TABLE workflow_disk_policy (id INTEGER, policy TEXT)')
                writer.execute('CREATE TABLE workflow_disk_claims (project TEXT,key TEXT,nonce TEXT,job TEXT,bytes INTEGER)')
                writer.execute('INSERT INTO workflow_disk_policy VALUES (1,?)', (disk_capacity.policy({'workflow_disk_capacity': POLICY}),))
                writer.execute('COMMIT')
            return result
        try:
            with mock.patch.object(disk_capacity, '_table_exists', side_effect=interleave):
                self.assertIsNone(disk_capacity.check_policy(self.conn, {}))
            self.assertFalse(self.conn.in_transaction)
            with self.assertRaises(disk_capacity.CapacityError): disk_capacity.check_policy(self.conn, {})
            self.assertFalse(self.conn.in_transaction)
        finally: writer.close()

    def test_wal_verify_job_uses_one_snapshot(self):
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.reserve()
        writer = connect(self.state / 'db/proctor.db')
        original = disk_capacity._verify_claims
        def interleave(*args):
            original(*args)
            writer.execute("UPDATE workflow_disk_claims SET nonce='changed'")
        try:
            with mock.patch.object(disk_capacity, '_verify_claims', side_effect=interleave):
                disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')
            self.assertFalse(self.conn.in_transaction)
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.verify_job(self.conn, {'workflow_disk_capacity': POLICY}, 'one', 'key', 'nonce', 'job')
            self.assertFalse(self.conn.in_transaction)
        finally: writer.close()

    def test_downgraded_committed_lab_hold_cannot_recover(self):
        etc, settings, definition, node, ns = self.setup_submit()
        real = orch.submit_as_orchestrator
        def crash(*args):
            real(*args)
            raise RuntimeError('after commit')
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100*G), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=crash):
                with self.assertRaises(RuntimeError): orch.cmd_submit(ns, self.conn)
            store = orch.Store('example')
            with store.locked() as state:
                state['workflow_pending']['version'] = 1
                del state['workflow_pending']['disk_policy']
            pending = store.snapshot(init=False)['workflow_pending']
            with mock.patch.object(orch, 'load_settings', side_effect=AssertionError('settings read')):
                with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], self.conn)
            self.assertEqual(store.snapshot(init=False)['workflow_pending'], pending)
            self.assertEqual(self.conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 1)

    def test_snapshot_preserves_caller_write_transaction_and_closes_on_error(self):
        self.conn.execute('BEGIN IMMEDIATE')
        disk_capacity.check_policy(self.conn, {})
        self.assertTrue(self.conn.in_transaction)
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.check_policy(self.conn, {'workflow_disk_capacity': {'enabled': False}})
        self.assertTrue(self.conn.in_transaction)
        self.conn.execute('ROLLBACK')
        with self.assertRaises(disk_capacity.CapacityError):
            disk_capacity.check_policy(self.conn, {'workflow_disk_capacity': {'enabled': False}})
        self.assertFalse(self.conn.in_transaction)

    def test_orphan_receipt_cannot_clear_hold(self):
        etc, settings, definition, node, ns = self.setup_submit()
        with mock.patch.object(common, 'ETC', etc), mock.patch.object(orch, 'load_settings', return_value=settings), contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(disk_capacity, 'available_bytes', side_effect=OSError('unknown')):
                with self.assertRaises(orch.OrchError): orch.cmd_submit(ns, self.conn)
            pending = orch.Store('example').snapshot(init=False)['workflow_pending']
            workflow_recovery.receipts(self.conn)
            self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('example', ns.workflow_key, 'missing', pending['ts'], pending['lane'], pending['payload'], pending['nonce']))
            with self.assertRaises(workflow.WorkflowError): workflow_recovery.reconcile(definition, node['id'], self.conn)
            self.assertIn('workflow_pending', orch.Store('example').snapshot(init=False))
