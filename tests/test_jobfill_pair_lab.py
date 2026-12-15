"""Focused black-box acceptance for the offline JobFill-shaped pair lab."""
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
        self.assertNotIn('passed', e)
        # Fault mode must reject a receipt destination before executing a lab.
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'receipt.json'
            proc = subprocess.run([sys.executable, '-B', str(DRIVER), '--fault', '--receipt', str(receipt)],
                                  capture_output=True, text=True, timeout=10, env=os.environ.copy())
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('--fault cannot be combined', proc.stderr)
            self.assertFalse(receipt.exists())

    def test_controlled_synthetic_capacity_pair_without_rsync(self):
        # Only the in-process test API accepts injection, never the CLI.
        script = ("import json,sys,tempfile; from pathlib import Path; "
                  "sys.path.insert(0,sys.argv[1]); from jobfill_pair_lab import run; "
                  "t=tempfile.TemporaryDirectory(); "
                  "receipt,evidence=run(Path(t.name), _test_available_bytes=lambda: 100*1024**3); "
                  "print(json.dumps({'receipt':receipt,'disk':evidence['disk']})); t.cleanup()")
        env = os.environ.copy()
        env.pop('PROCTOR_PAIR_TEST_RSYNC', None)
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result['receipt']['passed'])
        self.assertEqual(result['disk']['measurement_source'], 'synthetic-unit-test')
        self.assertEqual(len(result['disk']['claims']), 2)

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
