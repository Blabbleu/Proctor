"""Capacity wait drain, through real isolated CLI processes."""
import contextlib
import json
import os
import select
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from proctor import db, workflow

ROOT = Path(__file__).resolve().parents[1]
G = 1024 ** 3
CHILD = '''import sys
from unittest import mock
from proctor import cli, disk_capacity
free = int(sys.argv[1])
sys.argv = ['proctor', '--json', 'workflow'] + sys.argv[2:]
with mock.patch.object(disk_capacity, 'available_bytes', return_value=free):
    cli.main()
'''
BARRIER_CHILD = '''import sys
from unittest import mock
from proctor import cli, disk_capacity, orch
free, path, pin = sys.argv[1:]
original = orch.run_cli
def barrier(*args):
    if args[0] is orch.cmd_submit:
        print('READY', flush=True)
        if sys.stdin.read(1) != 'x': raise RuntimeError('barrier closed')
    return original(*args)
orch.run_cli = barrier
sys.argv = ['proctor', '--json', 'workflow', 'drain', path, '--sha256', pin]
with mock.patch.object(disk_capacity, 'available_bytes', return_value=int(free)): cli.main()
'''

class DrainCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='drain-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        etc, state = root / 'etc', root / 'state'
        shutil.copytree(ROOT / 'config', etc)
        (state / 'db').mkdir(parents=True)
        settings = etc / 'settings.toml'
        settings.write_text(settings.read_text() + '\n[workflow_disk_capacity]\nenabled = true\nisolated_lab = true\nstart_gib = 25\nfloor_gib = 10\nworker_gib = 3\nvalidation_gib = 2\nintegration_gib = 1\n')
        project = etc / 'projects/example/project.toml'
        project.write_text(project.read_text().replace('enabled = false', 'enabled = true').replace('/srv/projects/example', str(root / 'source')) + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
        self.definition = json.loads((ROOT / 'tests/fixtures/workflow-diamond.json').read_text())
        self.definition['project'] = 'example'
        self.path = root / 'definition.json'
        self.path.write_text(json.dumps(self.definition))
        self.pin = workflow.definition_hash(self.definition)
        self.env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
        self.state = state
        with contextlib.closing(db.connect(state / 'db/proctor.db')) as conn:
            db.init(conn)

    def call(self, free, *args):
        return subprocess.run([sys.executable, '-B', '-c', CHILD, str(free), *map(str, args)], cwd=ROOT, env=self.env, text=True, capture_output=True, timeout=30)

    def jobs(self):
        import sqlite3
        with contextlib.closing(sqlite3.connect(self.state / 'db/proctor.db')) as conn:
            return conn.execute('select id from jobs').fetchall()

    def test_real_drain_releases_only_pinned_project_and_admits_at_floor(self):
        import sqlite3
        root = self.path.parent
        settings = root / 'etc/settings.toml'
        settings.write_text(settings.read_text().replace('worker_gib = 3', 'worker_gib = 12'))
        project = root / 'etc/projects/example/project.toml'
        project.write_text(project.read_text().replace('max_tasks_per_day = 2', 'max_tasks_per_day = 4\nday_gap_hours = 0'))
        other_dir = root / 'etc/projects/other'
        shutil.copytree(project.parent, other_dir)
        other_project = other_dir / 'project.toml'
        other_project.write_text(other_project.read_text().replace('id = "example"', 'id = "other"'))
        # Two independent nodes: wait on the second before admitting the first.
        first = self.definition['nodes'][0]
        self.definition['nodes'] = [first, dict(first, id='second', title='A different independent task')]
        self.path.write_text(json.dumps(self.definition))
        self.pin = workflow.definition_hash(self.definition)
        other_def = dict(self.definition, project='other')
        other_path = root / 'other.json'; other_path.write_text(json.dumps(other_def))
        waiting = self.call(G, 'advance', self.path, 'second')
        self.assertIn('insufficient disk capacity', waiting.stderr)
        first_result = self.call(25 * G, 'advance', self.path, 'foundation')
        self.assertEqual(first_result.returncode, 0, (first_result.stdout, first_result.stderr))
        first_id = json.loads(first_result.stdout)['id']
        other_result = self.call(40 * G, 'advance', other_path, 'foundation')
        self.assertEqual(other_result.returncode, 0, (other_result.stdout, other_result.stderr))
        other_id = json.loads(other_result.stdout)['id']
        def real_cli(*args):
            return subprocess.run([sys.executable, '-B', '-m', 'proctor.cli', '--json', *map(str, args)], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=30)
        supervisor = '''import sys
from proctor import db, supervisor
s = supervisor.Supervisor()
s.handle_cancel(db.job(s.conn, sys.argv[1]))
'''
        for job in (first_id, other_id):
            result = real_cli('cancel', job)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            result = subprocess.run([sys.executable, '-B', '-c', supervisor, job], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            result = real_cli('orch', 'handled', job, '--outcome', 'cancelled')
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        # The same fresh measurement cannot admit while both claims are held.
        denied = self.call(40 * G, 'advance', self.path, 'second')
        self.assertNotEqual(denied.returncode, 0, denied.stdout)
        self.assertIn('insufficient disk capacity', denied.stderr)
        # An ambiguous pending hold blocks both release and replay, not just admission.
        state_file = self.state / 'orch/example/state.json'
        original_state = json.loads(state_file.read_text())
        ambiguous = dict(original_state, workflow_pending={'version': 2, 'key': workflow.node_key(self.pin, 'second'), 'nonce': 'invalid'})
        state_file.write_text(json.dumps(ambiguous))
        held = self.call(40 * G, 'drain', self.path, '--sha256', self.pin)
        self.assertEqual(held.returncode, 0, (held.stdout, held.stderr))
        self.assertEqual(json.loads(held.stdout)['releases'], [{'cycle': 1, 'jobs': []}])
        self.assertIn('error', json.loads(held.stdout)['attempts'][0])
        self.assertEqual(json.loads(state_file.read_text())['workflow_pending'], ambiguous['workflow_pending'])
        self.assertEqual(len(self.jobs()), 2)
        state_file.write_text(json.dumps(original_state))
        drained = self.call(40 * G, 'drain', self.path, '--sha256', self.pin)
        self.assertEqual(drained.returncode, 0, (drained.stdout, drained.stderr))
        output = json.loads(drained.stdout)
        self.assertEqual(output.get('releases'), [{'cycle': 1, 'jobs': [first_id]}])
        self.assertEqual(len(output['attempts']), 1)
        self.assertIn('result', output['attempts'][0], output)
        second_id = output['attempts'][0]['result']['id']
        def ledger():
            with contextlib.closing(sqlite3.connect(self.state / 'db/proctor.db')) as conn:
                return {table: conn.execute('select * from ' + table + ' order by rowid').fetchall()
                        for table in ('jobs', 'workflow_disk_claims', 'workflow_accounting_receipts', 'workflow_disk_releases')}
        before = ledger()
        self.assertEqual([r[0] for r in before['workflow_disk_releases']], [first_id])
        self.assertEqual(len(before['jobs']), 3)
        self.assertEqual(len(before['workflow_disk_claims']), 3)
        self.assertEqual(len(before['workflow_accounting_receipts']), 3)
        state_file = self.state / 'orch/example/state.json'
        state_before = json.loads(state_file.read_text())
        self.assertEqual({entry['job'] for entry in state_before['submitted']}, {first_id, second_id})
        again = self.call(40 * G, 'drain', self.path, '--sha256', self.pin, '--cycles', '2')
        self.assertEqual(again.returncode, 0, (again.stdout, again.stderr))
        self.assertEqual(json.loads(again.stdout)['releases'], [{'cycle': 1, 'jobs': []}, {'cycle': 2, 'jobs': []}])
        self.assertEqual(ledger(), before)
        self.assertEqual(json.loads(state_file.read_text())['submitted'], state_before['submitted'])
        self.assertNotIn(other_id, [r[0] for r in before['workflow_disk_releases']])
        # Treat the stored proof as opaque; corrupting it must stop the cycle.
        with contextlib.closing(sqlite3.connect(self.state / 'db/proctor.db')) as conn:
            conn.execute("update workflow_disk_releases set evidence=? where job=?", ('secret-invalid-proof', first_id))
            conn.commit()
        corrupted = ledger()
        refusal = self.call(40 * G, 'drain', self.path, '--sha256', self.pin)
        self.assertNotEqual(refusal.returncode, 0, refusal.stdout)
        self.assertIn('capacity release sweep refused', refusal.stderr)
        self.assertNotIn('secret-invalid-proof', refusal.stdout + refusal.stderr)
        self.assertEqual(ledger(), corrupted)
        self.assertEqual(json.loads(state_file.read_text())['submitted'], state_before['submitted'])

    def test_only_pinned_wait_is_admitted_once(self):
        low = self.call(1 * G, 'advance', self.path, 'foundation')
        self.assertNotEqual(low.returncode, 0, low.stdout)
        self.assertIn('insufficient disk capacity', low.stderr)
        wrong = self.call(100 * G, 'drain', self.path, '--sha256', '0' * 64, '--cycles', '1', '--interval', '0')
        self.assertNotEqual(wrong.returncode, 0)
        self.assertEqual(self.jobs(), [])
        drained = self.call(100 * G, 'drain', self.path, '--sha256', self.pin, '--cycles', '1', '--interval', '0')
        self.assertEqual(drained.returncode, 0, (drained.stdout, drained.stderr))
        self.assertEqual(len(self.jobs()), 1)
        again = self.call(100 * G, 'drain', self.path, '--sha256', self.pin, '--cycles', '1', '--interval', '0')
        self.assertEqual(again.returncode, 0, (again.stdout, again.stderr))
        self.assertEqual(len(self.jobs()), 1)

    def test_durable_locked_cancellation_finishes_with_synced_write(self):
        from unittest import mock
        from proctor import common, orch
        calls = []
        store = orch.Store('example')
        with mock.patch.object(common, 'STATE', self.state):
            store = orch.Store('example')
            original_write = store.write
            original_fsync = os.fsync
            def write(*args):
                calls.append('write')
                return original_write(*args)
            def sync(fd):
                calls.append('fsync')
                return original_fsync(fd)
            with mock.patch.object(store, 'write', side_effect=write), mock.patch.object(os, 'fsync', side_effect=sync):
                with store.locked(durable=True) as state:
                    state['workflow_capacity_waits'] = {}
        self.assertGreaterEqual(calls.count('fsync'), 2)
        self.assertEqual(calls[-2:], ['fsync', 'fsync'])

    def test_cancel_wait_and_low_space_persist_across_processes(self):
        low = self.call(G, 'advance', self.path, 'foundation')
        self.assertIn('insufficient disk capacity', low.stderr)
        denied = self.call(G, 'drain', self.path, '--sha256', self.pin, '--cycles', '2', '--interval', '0')
        self.assertEqual(denied.returncode, 0, denied.stderr)
        self.assertEqual(len(json.loads(denied.stdout)['attempts']), 2)
        self.assertEqual(self.jobs(), [])
        cancelled = self.call(G, 'cancel-wait', self.path, 'foundation', '--sha256', self.pin)
        self.assertEqual(cancelled.returncode, 0, cancelled.stderr)
        self.assertTrue(json.loads(cancelled.stdout)['removed'])
        result = self.call(100 * G, 'drain', self.path, '--sha256', self.pin)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['attempts'], [])
        self.assertEqual(self.jobs(), [])

    def test_blocked_first_wait_does_not_starve_other_node(self):
        self.definition['nodes'].append(dict(self.definition['nodes'][0], id='aaa', title='blocked child', depends_on=['foundation']))
        self.path.write_text(json.dumps(self.definition))
        self.pin = workflow.definition_hash(self.definition)
        low = self.call(G, 'advance', self.path, 'foundation')
        self.assertIn('insufficient disk capacity', low.stderr)
        state_file = self.state / 'orch/example/state.json'
        state = json.loads(state_file.read_text())
        waits = state['workflow_capacity_waits']
        waits[workflow.node_key(self.pin, 'aaa')] = waits[workflow.node_key(self.pin, 'foundation')]
        state_file.write_text(json.dumps(state))
        result = self.call(100 * G, 'drain', self.path, '--sha256', self.pin)
        self.assertEqual(result.returncode, 0, result.stderr)
        attempts = json.loads(result.stdout)['attempts']
        self.assertEqual([entry['node'] for entry in attempts], ['aaa', 'foundation'])
        self.assertIn('error', attempts[0])
        self.assertIn('result', attempts[1])
        self.assertEqual(len(self.jobs()), 1)

    def test_drain_crash_restarts_with_exactly_one_accounted_job(self):
        import sqlite3
        crash = '''import os, sys
from unittest import mock
from proctor import cli, disk_capacity, orch
original = orch.submit_as_orchestrator
point = sys.argv[1]
sys.argv = ['proctor', '--json', 'workflow', 'drain', sys.argv[2], '--sha256', sys.argv[3]]
def die(*args):
    if point == 'after': original(*args)
    os._exit(77)
orch.submit_as_orchestrator = die
with mock.patch.object(disk_capacity, 'available_bytes', return_value=100 * 1024 ** 3): cli.main()
'''
        for point in ('before', 'after'):
            with self.subTest(point=point):
                # Each subcase gets an independently pinned definition and state.
                if point == 'after':
                    self.tearDown()
                    self.doCleanups()
                    self.setUp()
                low = self.call(G, 'advance', self.path, 'foundation')
                self.assertIn('insufficient disk capacity', low.stderr)
                child = subprocess.run([sys.executable, '-B', '-c', crash, point, str(self.path), self.pin], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=30)
                self.assertEqual(child.returncode, 77, child.stderr)
                state_path = self.state / 'orch/example/state.json'
                saved = json.loads(state_path.read_text())
                nonce = saved['workflow_pending']['nonce']
                if point == 'before':
                    verify = '''import sys
from proctor import db, workflow, workflow_recovery
conn = db.connect()
workflow_recovery.reconcile(workflow.read_definition(sys.argv[1]), 'foundation', conn, expected_nonce='0' * 64, wait_required=True)
'''
                    mismatch = subprocess.run([sys.executable, '-B', '-c', verify, str(self.path)], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(mismatch.returncode, 0)
                    self.assertIn('nonce changed', mismatch.stderr)
                    self.assertEqual(json.loads(state_path.read_text())['workflow_pending'], saved['workflow_pending'])
                    without_wait = dict(saved, workflow_capacity_waits={})
                    state_path.write_text(json.dumps(without_wait))
                    match_script = verify.replace("expected_nonce='0' * 64", 'expected_nonce=sys.argv[2]')
                    missing = subprocess.run([sys.executable, '-B', '-c', match_script, str(self.path), nonce], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=30)
                    self.assertNotEqual(missing.returncode, 0)
                    self.assertIn('matching capacity wait required', missing.stderr)
                    self.assertEqual(json.loads(state_path.read_text())['workflow_pending'], saved['workflow_pending'])
                    state_path.write_text(json.dumps(saved))
                cancel = self.call(100 * G, 'cancel-wait', self.path, 'foundation', '--sha256', self.pin)
                self.assertNotEqual(cancel.returncode, 0, cancel.stdout)
                self.assertEqual(json.loads(state_path.read_text())['workflow_pending']['nonce'], nonce)
                resumed = self.call(100 * G, 'drain', self.path, '--sha256', self.pin)
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                saved = json.loads(state_path.read_text())
                self.assertNotIn('workflow_pending', saved)
                self.assertFalse(saved.get('workflow_capacity_waits'))
                self.assertEqual(len(saved['submitted']), 1)
                with contextlib.closing(sqlite3.connect(self.state / 'db/proctor.db')) as conn:
                    job = conn.execute('select id from jobs').fetchall()
                    claim = conn.execute('select job,nonce from workflow_disk_claims').fetchall()
                    receipt = conn.execute('select job,nonce from workflow_accounting_receipts').fetchall()
                    self.assertEqual(len(job), 1)
                    self.assertEqual(claim, receipt)
                    self.assertEqual(claim[0][0], job[0][0])
                    self.assertEqual(saved['submitted'][0]['job'], job[0][0])
                    if point == 'after': self.assertEqual(claim[0][1], nonce)

    def test_competing_drains_admit_once(self):
        low = self.call(G, 'advance', self.path, 'foundation')
        self.assertIn('insufficient disk capacity', low.stderr)
        cmd = [sys.executable, '-B', '-c', BARRIER_CHILD, str(100 * G), str(self.path), self.pin]
        children = [subprocess.Popen(cmd, cwd=ROOT, env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
        try:
            for child in children:
                self.assertTrue(select.select([child.stdout], [], [], 30)[0], 'admission barrier timeout')
                self.assertEqual(child.stdout.readline().strip(), 'READY')
            for child in children:
                child.stdin.write('x'); child.stdin.flush(); child.stdin.close(); child.stdin = None
            for child in children:
                out, err = child.communicate(timeout=30)
                self.assertEqual(child.returncode, 0, (out, err))
            self.assertEqual(len(self.jobs()), 1)
            import sqlite3
            with contextlib.closing(sqlite3.connect(self.state / 'db/proctor.db')) as conn:
                claim = conn.execute('select job,nonce from workflow_disk_claims').fetchall()
                receipt = conn.execute('select job,nonce from workflow_accounting_receipts').fetchall()
            self.assertEqual(len(claim), 1)
            self.assertEqual(claim, receipt)
            saved = json.loads((self.state / 'orch/example/state.json').read_text())
            self.assertEqual([entry['job'] for entry in saved['submitted']], [claim[0][0]])
        finally:
            for child in children:
                if child.poll() is None: child.kill()
                child.communicate(timeout=10)

    def test_cancelled_wait_not_recreated_by_stale_drainer(self):
        low = self.call(G, 'advance', self.path, 'foundation')
        self.assertIn('insufficient disk capacity', low.stderr)
        cmd = [sys.executable, '-B', '-c', BARRIER_CHILD, str(G), str(self.path), self.pin]
        child = subprocess.Popen(cmd, cwd=ROOT, env=self.env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([child.stdout], [], [], 30)[0], 'admission barrier timeout')
            self.assertEqual(child.stdout.readline().strip(), 'READY')
            cancelled = self.call(G, 'cancel-wait', self.path, 'foundation', '--sha256', self.pin)
            self.assertEqual(cancelled.returncode, 0, cancelled.stderr)
            child.stdin.write('x'); child.stdin.flush(); child.stdin.close(); child.stdin = None
            out, err = child.communicate(timeout=30)
            self.assertEqual(child.returncode, 0, (out, err))
            self.assertIn('no longer exists', out)
            saved = json.loads((self.state / 'orch/example/state.json').read_text())
            self.assertFalse(saved.get('workflow_capacity_waits'))
            self.assertNotIn('workflow_pending', saved)
            self.assertEqual(self.jobs(), [])
        finally:
            if child.poll() is None: child.kill()
            child.communicate(timeout=10)

if __name__ == '__main__': unittest.main()
