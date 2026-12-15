"""Focused black-box acceptance for the offline JobFill-shaped pair lab."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / 'examples/jobfill_pair_lab.py'
sys.path.insert(0, str(ROOT / 'examples'))
from jobfill_lab_transport import LocalTransport, fixture_export


def enough_real_disk():
    s = os.statvfs(tempfile.gettempdir())
    return s.f_bavail * s.f_frsize >= 25 * 1024 ** 3


class JobfillPairLabTests(unittest.TestCase):
    def assert_handoff(self, handoff, jobs):
        self.assertEqual(set(handoff), {'digest', 'jobs', 'scope', 'authority', 'consumed_digest'})
        self.assertRegex(handoff['digest'], r'^[0-9a-f]{64}$')
        self.assertEqual(handoff['jobs'], jobs)
        self.assertEqual(handoff['scope'], 'mock-only')
        self.assertEqual(handoff['authority'], 'none')
        self.assertEqual(handoff['consumed_digest'], handoff['digest'])

    def test_queue_snapshot_rejects_third_activity_and_changed_sibling_sets(self):
        import sqlite3
        from jobfill_pair_lab import queue_snapshot
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.executescript('''
            CREATE TABLE jobs (id TEXT, state TEXT, current_attempt TEXT, attempt_seq INTEGER, phase_container TEXT);
            CREATE TABLE attempts (job_id TEXT);
            CREATE TABLE requests (job_id TEXT);
            CREATE TABLE usage (job_id TEXT);
            CREATE TABLE checks (job_id TEXT);
            CREATE TABLE workflow_disk_claims (job TEXT);
            CREATE TABLE workflow_accounting_receipts (job TEXT);
            INSERT INTO jobs VALUES ('a','running',NULL,1,NULL), ('b','running',NULL,1,NULL), ('c','queued',NULL,0,NULL);
            INSERT INTO workflow_disk_claims VALUES ('a'), ('b');
            INSERT INTO workflow_accounting_receipts VALUES ('a'), ('b');
        ''')
        store = mock.Mock()
        store.snapshot.return_value = {'submitted': [{'job': 'a'}, {'job': 'b'}]}
        snapshot = queue_snapshot(conn, store, ['a', 'b'], 'c', 'barrier', 3)
        self.assertEqual(snapshot['third']['state'], 'queued')
        self.assertEqual(snapshot['claims'], ['a', 'b'])
        for table in ('attempts', 'requests', 'usage', 'checks'):
            conn.execute('INSERT INTO ' + table + ' VALUES (?)', ('c',))
            with self.assertRaises(RuntimeError):
                queue_snapshot(conn, store, ['a', 'b'], 'c', 'barrier', 3)
            conn.execute('DELETE FROM ' + table)
        conn.execute("UPDATE jobs SET attempt_seq=1 WHERE id='c'")
        with self.assertRaises(RuntimeError):
            queue_snapshot(conn, store, ['a', 'b'], 'c', 'barrier', 3)
        conn.execute("UPDATE jobs SET attempt_seq=0 WHERE id='c'")
        for table in ('workflow_disk_claims', 'workflow_accounting_receipts'):
            conn.execute('UPDATE ' + table + " SET job='c' WHERE job='b'")
            with self.assertRaises(RuntimeError):
                queue_snapshot(conn, store, ['a', 'b'], 'c', 'barrier', 3)
            conn.execute('UPDATE ' + table + " SET job='b' WHERE job='c'")
        store.snapshot.return_value = {'submitted': [{'job': 'a'}, {'job': 'c'}]}
        with self.assertRaises(RuntimeError):
            queue_snapshot(conn, store, ['a', 'b'], 'c', 'barrier', 3)
        conn.close()

    @unittest.skipUnless(enough_real_disk(), 'real CLI requires at least 25 GiB available; capacity is not bypassed')
    def test_failing_joined_check_never_writes_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt.json'
            proc = subprocess.run([sys.executable, '-B', str(DRIVER), '--receipt', str(receipt), '--fail-joined'],
                                  capture_output=True, text=True, timeout=240, env=os.environ.copy())
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertFalse(receipt.exists())
            self.assertIn('joined check', proc.stderr.lower())

    @unittest.skipUnless(enough_real_disk(), 'real CLI requires at least 25 GiB available; capacity is not bypassed')
    def test_full_pair_creates_only_verified_schema_one_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt.json'
            evidence = Path(tmp) / 'evidence.json'
            env = dict(os.environ, GIT_DIR='/nonexistent', GIT_CONFIG_COUNT='1',
                       GIT_CONFIG_KEY_0='core.worktree', GIT_CONFIG_VALUE_0='/nonexistent')
            proc = subprocess.run([sys.executable, '-B', str(DRIVER), '--receipt', str(receipt), '--evidence', str(evidence)],
                                  capture_output=True, text=True, timeout=300, env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            saved = json.loads(receipt.read_text())
            self.assertEqual(set(saved), {'schema', 'project', 'job_id', 'candidate_sha', 'check', 'passed'})
            self.assertEqual(saved['schema'], 1)
            self.assertIs(saved['passed'], True)
            detail = json.loads(evidence.read_text())
            self.assert_handoff(detail['handoff'], detail['jobs'])
            self.assertEqual([r['job'] for r in detail['broker_sync']], detail['jobs'])
            self.assertEqual(len({r['request'] for r in detail['broker_sync']}), 2)
            for transfer in detail['broker_sync']:
                self.assertEqual(transfer['head'], detail['base'])
                self.assertGreater(transfer['size'], 0)
                self.assertRegex(transfer['sha256'], r'^[0-9a-f]{64}$')
            self.assertEqual(detail['disk']['measurement_source'], 'statvfs')
            self.assertEqual(saved['candidate_sha'], detail['joined'])
            self.assertEqual(len(set(detail['worker_pids'])), 2)
            self.assertEqual(detail['parents'], detail['candidates'])
            self.assertEqual(detail['sibling_checks'], [
                {'job': jid, 'commit_sha': sha, 'exit_code': 0, 'status': 'pass', 'required': 1}
                for jid, sha in zip(detail['jobs'], detail['candidates'])])
            queue = detail['serial_queue']
            third = queue['first']['id']
            self.assertEqual(queue['first']['state'], 'queued')
            self.assertEqual(queue['repeat'], {'id': third, 'state': 'queued', 'duplicate': True})
            self.assertNotIn(third, detail['jobs'])
            self.assertEqual([s['stage'] for s in queue['snapshots']],
                             ['before-tick', 'sync-requested', 'baseline-launched', 'barrier',
                              'validation-launched', 'siblings-validated', 'reopened'])
            for snap in queue['snapshots']:
                self.assertEqual(snap['third'], {'id': third, 'state': 'queued', 'current_attempt': None,
                                                  'attempt_seq': 0, 'phase_container': None})
                self.assertEqual(snap['activity'], dict.fromkeys(('attempts', 'requests', 'usage', 'checks'), 0))
                self.assertEqual(snap['claims'], sorted(detail['jobs']))
                self.assertEqual(snap['receipts'], snap['claims'])
                self.assertEqual(snap['debits'], snap['claims'])
            self.assertEqual(sorted(c['job'] for c in detail['disk']['claims']), sorted(detail['jobs']))
            self.assertTrue(detail['reopened_verified'])
            self.assertEqual(detail['source_head'], detail['base'])
            self.assertEqual(len(detail['disk']['measurements']), 2)
            self.assertEqual(len(detail['disk']['claims']), 2)
            for measurement in detail['disk']['measurements']:
                self.assertGreaterEqual(measurement['available_bytes'], 25 * 1024 ** 3)
                self.assertGreaterEqual(measurement['projected_bytes'], 10 * 1024 ** 3)
            self.assertLessEqual(detail['barrier']['observed_monotonic_ns'], detail['barrier']['release_monotonic_ns'])
            self.assertEqual({x['pid'] for x in detail['fixture_skill']['workers']}, set(detail['worker_pids']))
            self.assertTrue(all(x['sha256'] == detail['fixture_skill']['trusted_sha256'] for x in detail['fixture_skill']['workers']))

    def test_fault_reopens_live_attempts_and_cancels_only_one(self):
        # Synthetic capacity is restricted to the in-process test seam.
        script = ("import json,sys,tempfile; from pathlib import Path; "
                  "sys.path.insert(0,sys.argv[1]); from jobfill_pair_lab import run; "
                  "t=tempfile.TemporaryDirectory(); "
                  "receipt,evidence=run(Path(t.name), fault=True, _test_available_bytes=lambda: 100*1024**3); "
                  "print(json.dumps({'receipt':receipt,'evidence':evidence})); t.cleanup()")
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=180, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertIsNone(result['receipt'])
        e = result['evidence']
        self.assertEqual(e['mode'], 'fault')
        self.assert_handoff(e['handoff'], e['jobs'])
        self.assertEqual(e['disk']['measurement_source'], 'synthetic-unit-test')
        self.assertEqual(len(e['original_attempts']), 2)
        self.assertEqual(e['original_attempts'], e['reopened_attempts'])
        self.assertEqual(e['starts_before'], e['starts_after'])
        self.assertEqual(len(e['starts_after']), 4)
        self.assertTrue(set(e['starts_before'][2:]).issubset(e['reopened_inspections']))
        self.assertEqual(e['cancelled']['state'], 'cancelled')
        self.assertEqual(e['cancelled']['attempt_status'], 'aborted')
        self.assertTrue(e['sibling']['alive'])
        self.assertEqual(e['sibling']['attempt'], e['original_attempts'][1])
        self.assertTrue(e['join_refused'])
        self.assertTrue(e['join_refusal'])
        self.assertEqual(e['join_refusal_cause'], 'incomplete pair launches')
        self.assertTrue(e['public_skill']['reopened_verified'])
        self.assertEqual(len(e['public_skill']['workers']), 2)
        self.assertEqual([w['job'] for w in e['public_skill']['workers']], e['jobs'])
        self.assertNotIn('passed', e)
        # Fault mode must reject a receipt destination before executing a lab.
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt.json'
            proc = subprocess.run([sys.executable, '-B', str(DRIVER), '--fault', '--receipt', str(receipt)],
                                  capture_output=True, text=True, timeout=10, env=os.environ.copy())
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('--fault cannot be combined', proc.stderr)
            self.assertFalse(receipt.exists())

    def test_intake_closes_sqlite_before_first_running_pair_controller(self):
        # Observe the real submit-to-controller transition, not a later restart.
        script = '''
import contextlib, sqlite3, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
original_connect = sqlite3.connect
connections = []
def connect(*args, **kwargs):
    conn = original_connect(*args, **kwargs)
    if str(args[0]).endswith('/state/db/proctor.db'):
        connections.append(conn)
        if len(connections) == 1:
            from proctor.running_pair import RunningPairSupervisor
            global original_init
            original_init = RunningPairSupervisor.__init__
            stack.enter_context(mock.patch.object(RunningPairSupervisor, '__init__', checked_init))
    return conn
def checked_init(self, conn, *args, **kwargs):
    if len(connections) < 2 or conn is connections[0]:
        raise AssertionError('intake connection was not reopened before controller')
    try:
        connections[0].execute('SELECT 1')
    except sqlite3.ProgrammingError:
        pass
    else:
        raise AssertionError('intake connection remains open before controller')
    return original_init(self, conn, *args, **kwargs)
with tempfile.TemporaryDirectory() as tmp:
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(sqlite3, 'connect', connect))
        receipt, evidence = lab.run(Path(tmp), _test_available_bytes=lambda: 100*1024**3)
        assert receipt['passed'] and evidence['reopened_verified']
'''
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=300, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_controlled_synthetic_capacity_pair_without_rsync(self):
        # Only the in-process test API accepts injection, never the CLI.
        script = ("import json,sys,tempfile; from pathlib import Path; "
                  "sys.path.insert(0,sys.argv[1]); from jobfill_pair_lab import run; "
                  "t=tempfile.TemporaryDirectory(); "
                  "receipt,evidence=run(Path(t.name), _test_available_bytes=lambda: 100*1024**3); "
                  "print(json.dumps({'receipt':receipt,'disk':evidence['disk'],'public':evidence['public_skill'],'queue':evidence['serial_queue'],'jobs':evidence['jobs'],'handoff':evidence['handoff'],'pids':evidence['worker_pids']})); t.cleanup()")
        env = os.environ.copy()
        env.pop('PROCTOR_PAIR_TEST_RSYNC', None)
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result['receipt']['passed'])
        self.assert_handoff(result['handoff'], result['jobs'])
        self.assertEqual(result['disk']['measurement_source'], 'synthetic-unit-test')
        self.assertEqual(len(result['disk']['claims']), 2)
        public = result['public']
        manifest = json.loads((ROOT / 'skills/manifest.json').read_bytes())
        self.assertEqual(public['manifest_sha256'], hashlib.sha256((ROOT / 'skills/manifest.json').read_bytes()).hexdigest())
        self.assertEqual(len(public['workers']), 2)
        self.assertEqual(len({w['evidence']['pid'] for w in public['workers']}), 2)
        self.assertEqual([w['job'] for w in public['workers']], result['jobs'])
        self.assertTrue({w['evidence']['pid'] for w in public['workers']}.isdisjoint(result['pids']))
        for worker in public['workers']:
            self.assertEqual(worker['evidence']['manifest'], public['manifest_sha256'])
            self.assertEqual(worker['evidence']['files'], manifest['files'])
            self.assertEqual(worker['evidence']['input_sha256'], worker['payload_sha256'])
        self.assertTrue(public['reopened_verified'])
        self.assertEqual([s['stage'] for s in result['queue']['snapshots']],
                         ['before-tick', 'sync-requested', 'baseline-launched', 'barrier',
                          'validation-launched', 'siblings-validated', 'reopened'])

    def test_public_payload_and_reopened_evidence_tampering_never_create_receipt(self):
        # Inject only inside this subprocess test. The CLI itself has no tamper
        # switch or synthetic-capacity option.
        script = '''
import json, os, subprocess, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
mode = sys.argv[2]
base = lab.LocalTransport
checks = []
class Tamper(base):
    def __call__(self, *args, **kwargs):
        if args[0] == 'start' and mode == 'payload':
            mounts, _, labels = self.options(self.created[args[1]])
            if labels['proctor.phase'] == 'worker-r0' and not checks:
                payload = Path(mounts['/job/in']) / 'skill-payload.json'
                data = json.loads(payload.read_bytes())
                data['files'][next(iter(data['files']))] = 'AA=='
                payload.write_text(json.dumps(data))
                checks.append((args[1], Path(mounts['/work']), Path(mounts['/job/out'])))
        return super().__call__(*args, **kwargs)
    def close(self):
        try:
            if mode == 'payload':
                cid, work, out = checks[0]
                assert self.children[cid].wait(timeout=10) == 78
                assert not (out / 'ready').exists()
                assert subprocess.check_output(['git', '-C', str(work), 'status', '--porcelain']) == b''
        finally:
            super().close()
calls = []
original_run = lab.run
def synthetic_run(root, *args, **kwargs):
    os.environ.update(HOME=str(root/'home'), TMPDIR=str(root/'tmp'),
                      PROCTOR_ETC=str(root/'etc'), PROCTOR_STATE=str(root/'state'))
    from proctor.running_pair import RunningPairSupervisor
    original = RunningPairSupervisor.startup_reconcile
    def reopen(self):
        result = original(self)
        calls.append(1)
        if mode in ('reopen', 'fault-reopen') and len(calls) == 2:
            path = self.jdir(self.pair[0]) / 'out/worker-r0/skill-evidence.json'
            data = json.loads(path.read_bytes()); data['input_sha256'] = '0' * 64
            path.write_text(json.dumps(data))
        return result
    with mock.patch.object(RunningPairSupervisor, 'startup_reconcile', reopen):
        return original_run(root, *args, _test_available_bytes=lambda: 100*1024**3, **kwargs)
with tempfile.TemporaryDirectory() as tmp:
    receipt, evidence = Path(tmp)/'receipt.json', Path(tmp)/'evidence.json'
    sys.argv = ['lab', '--evidence', str(evidence)]
    sys.argv += ['--fault'] if mode == 'fault-reopen' else ['--receipt', str(receipt)]
    with mock.patch.object(lab, 'LocalTransport', Tamper), \\
         mock.patch.object(lab, 'run', synthetic_run):
        try:
            lab.main()
        except (RuntimeError, ValueError) as exc:
            assert ('barrier' in str(exc) if mode == 'payload' else 'public skill evidence mismatch' in str(exc)), str(exc)
        else:
            raise AssertionError('tampering accepted')
    assert not receipt.exists() and not evidence.exists()
    assert checks if mode == 'payload' else len(calls) == 2
'''
        for mode in ('payload', 'reopen', 'fault-reopen'):
            with self.subTest(mode=mode):
                proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples'), mode],
                                      capture_output=True, text=True, timeout=180, env=os.environ.copy())
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_damaged_shipped_bundle_refused_before_admission(self):
        script = '''
import json, shutil, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
original_run = lab.run
with tempfile.TemporaryDirectory() as tmp:
    temp = Path(tmp)
    fixture = temp/'shipped'
    fixture.mkdir()
    shutil.copytree(lab.ROOT/'config', fixture/'config')
    shutil.copytree(lab.ROOT/'skills', fixture/'skills')
    manifest = json.loads((fixture/'skills/manifest.json').read_bytes())
    damaged = fixture/'skills'/next(iter(manifest['files']))
    damaged.write_bytes(damaged.read_bytes() + b'tamper')
    receipt = temp/'receipt'
    def check_run(root, *args, **kwargs):
        try: return original_run(root, *args, **kwargs)
        finally: assert not (root/'state/db/proctor.db').exists()
    sys.argv = ['lab', '--receipt', str(receipt)]
    with mock.patch.object(lab, 'ROOT', fixture), mock.patch.object(lab, 'run', check_run):
        try: lab.main()
        except Exception as exc: assert type(exc).__name__ == 'Conflict'
        else: raise AssertionError('damaged bundle accepted')
    assert not receipt.exists()
'''
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_main_persists_evidence_and_blocks_failed_join_with_synthetic_capacity(self):
        script = '''
import contextlib, io, json, sys, tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
import jobfill_pair_lab as lab
mode = sys.argv[2]
original = lab.run
def synthetic(root, *args, **kwargs):
    return original(root, *args, _test_available_bytes=lambda: 100*1024**3, **kwargs)
with tempfile.TemporaryDirectory() as tmp:
    receipt, evidence = Path(tmp)/'receipt', Path(tmp)/'evidence'
    sys.argv = ['lab', '--evidence', str(evidence)]
    if mode == 'fault': sys.argv += ['--fault']
    else: sys.argv += ['--receipt', str(receipt)]
    if mode == 'failed': sys.argv += ['--fail-joined']
    with mock.patch.object(lab, 'run', synthetic), contextlib.redirect_stdout(io.StringIO()) as output:
        if mode == 'failed':
            try: lab.main()
            except RuntimeError as exc: assert 'joined check' in str(exc)
            else: raise AssertionError('failed check accepted')
        else: lab.main()
    if mode == 'failed':
        assert not receipt.exists() and not evidence.exists()
    else:
        detail = json.loads(evidence.read_bytes())
        assert detail['public_skill']['reopened_verified']
        assert len(detail['public_skill']['workers']) == 2
        assert detail['disk']['measurement_source'] == 'synthetic-unit-test'
        if mode == 'fault':
            assert not receipt.exists() and json.loads(output.getvalue()) == detail
        else:
            saved = json.loads(receipt.read_bytes())
            assert saved == json.loads(output.getvalue()) and saved['passed']
            assert saved['candidate_sha'] == detail['joined']
'''
        for mode in ('success', 'fault', 'failed'):
            with self.subTest(mode=mode):
                proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples'), mode],
                                      capture_output=True, text=True, timeout=180, env=os.environ.copy())
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_fixture_only_export_and_strict_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, clean = root / 'source', root / 'clean'
            source.mkdir(); clean.mkdir()
            base = b'def normalize(value):\n    return value\n'
            output = b'def normalize(value):\n    return " ".join(value.split())\n'
            for directory in (source, clean):
                (directory / '.git').mkdir()
                for name in ('title', 'company'):
                    (directory / (name + '.py')).write_bytes(base)
            (source / 'title.py').write_bytes(output)
            excludes = root / 'excludes'
            excludes.write_text('/.proctor-*\n')
            fixture_export(source, clean, excludes, 'title')
            self.assertEqual((clean / 'title.py').read_bytes(), output)
            (clean / 'title.py').write_bytes(base)
            (source / 'extra').write_text('not allowed')
            with self.assertRaises(ValueError):
                fixture_export(source, clean, excludes, 'title')
            (source / 'extra').unlink()
            (source / 'title.py').unlink()
            (source / 'title.py').symlink_to(clean / 'title.py')
            with self.assertRaises(ValueError):
                fixture_export(source, clean, excludes, 'title')
            with mock.patch.dict(os.environ, {'PROCTOR_PAIR_TEST_RSYNC': ''}):
                with self.assertRaises(ValueError):
                    LocalTransport(root, {}, {})

    def test_changed_fixture_skill_stops_child_before_edit(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, clear=True):
            root = Path(tmp)
            work, out = root / 'work', root / 'out'
            work.mkdir(); out.mkdir()
            (work / 'title.py').write_text('original')
            transport = LocalTransport(root, {'job': 'title'}, {'title': 'changed'})
            try:
                transport.skill.chmod(0o600)
                transport.skill.write_text('tampered')
                spec = ('create', '-v', str(work) + ':/work:rw', '-v', str(out) + ':/job/out:rw',
                        '--label', 'proctor.phase=worker-r0', '--label', 'proctor.job=job')
                cid = transport(*spec).stdout
                transport('start', cid)
                self.assertNotEqual(transport.children[cid].wait(timeout=10), 0)
                self.assertEqual((work / 'title.py').read_text(), 'original')
                self.assertFalse((out / 'ready').exists())
            finally:
                transport.close()
