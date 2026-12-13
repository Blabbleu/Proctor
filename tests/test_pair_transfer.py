import json
import os
import tempfile
import shutil
import subprocess
import sqlite3
from pathlib import Path
import unittest
from unittest import mock

from proctor import common, db, lab_sync
from proctor.pair_proof import PairProof
import test_running_pair


class PairTransferTests(unittest.TestCase):
    setUp = test_running_pair.RunningPairTests.setUp
    make_runner = test_running_pair.RunningPairTests.make_runner
    dispatch = test_running_pair.RunningPairTests.dispatch
    def test_snapshot_policy_rejected_before_start(self):
        for key in ('copy', 'mount_ro'):
            with self.subTest(key=key):
                text = self.project_file.read_text()
                self.project_file.write_text(text + '\n[data]\n' + key + ' = ["some-data"]\n')
                project = common.load_project('example')
                proof = PairProof(self.definition, project, self.base, self.ids)
                runner = self.make_runner(proof)
                runner.tick()
                self.assertEqual([db.job(self.conn, j)['state'] for j in self.ids], ['queued', 'queued'])
                self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)
                self.project_file.write_text(text)

    def test_completed_bundle_substitution_is_held_before_import(self):
        self.runner.tick()
        self.dispatch()
        jid = self.ids[0]
        rid = db.meta(db.job(self.conn, jid))['sync_req']
        result = json.loads(self.conn.execute('SELECT result FROM requests WHERE id=?', (rid,)).fetchone()[0])
        original = self.xfer / 'original.bundle'
        shutil.copyfile(result['bundle'], original)
        for mode in ('bytes', 'path'):
            with self.subTest(mode=mode):
                if mode == 'bytes':
                    before = subprocess.check_output(['/usr/bin/git', 'bundle', 'list-heads', result['bundle']])
                    with open(result['bundle'], 'ab') as f: f.write(b'extra')
                    self.assertEqual(subprocess.check_output(['/usr/bin/git', 'bundle', 'list-heads', result['bundle']]), before)
                else:
                    shutil.copyfile(original, result['bundle'])
                    altered = dict(result, bundle=str(original))
                    self.conn.execute('UPDATE requests SET result=? WHERE id=?', (json.dumps(altered), rid))
                with mock.patch.object(self.runner, 'ensure_project_image', side_effect=RuntimeError('boundary')), mock.patch('proctor.private_git_lab.import_bundle', wraps=__import__('proctor.private_git_lab', fromlist=['import_bundle']).import_bundle) as imp:
                    if mode == 'bytes':
                        with self.assertLogs('proctor-supervisor', level='ERROR') as captured:
                            self.runner.tick()
                        self.assertIn('RuntimeError: boundary', '\n'.join(captured.output))
                    else:
                        self.runner.tick()
                    self.assertNotIn(jid, [c.args[3]['job'] for c in imp.call_args_list])
                self.assertFalse(self.conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=?', (jid,)).fetchone())
                self.conn.execute('UPDATE requests SET result=? WHERE id=?', (json.dumps(result), rid))
        shutil.copyfile(original, result['bundle'])
        self.conn.close()
        self.side.close()
        self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.side.close)
        restarted = self.make_runner(PairProof(self.definition, common.load_project('example'), self.base, self.ids))
        with mock.patch.object(restarted, 'ensure_project_image', side_effect=RuntimeError('boundary')), self.assertLogs('proctor-supervisor', level='ERROR'):
            restarted.tick()
        self.assertTrue(restarted.job_mirror(db.job(self.conn, jid)).is_dir())

    def test_import_consumer_rechecks_result_and_evidence_is_immutable(self):
        import sqlite3
        from proctor.supervisor import Blocked
        self.runner.tick()
        self.dispatch()
        jid = self.ids[0]
        job = db.job(self.conn, jid)
        rid = db.meta(job)['sync_req']
        result = json.loads(self.conn.execute('SELECT result FROM requests WHERE id=?', (rid,)).fetchone()[0])
        for sql in ("UPDATE lab_sync_evidence SET sha256='bad'", 'DELETE FROM lab_sync_evidence', 'INSERT OR REPLACE INTO lab_sync_evidence SELECT * FROM lab_sync_evidence'):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(sql)
        other = self.xfer / 'copy.bundle'
        shutil.copyfile(result['bundle'], other)
        with mock.patch('proctor.private_git_lab.import_bundle') as imp:
            with self.assertRaises(Blocked):
                self.runner.import_mirror(job, common.load_project('example'), dict(result, bundle=str(other)))
            imp.assert_not_called()
        with open(result['bundle'], 'ab') as f:
            f.write(b'extra')
        with mock.patch('proctor.private_git_lab.import_bundle') as imp:
            with self.assertRaises(Blocked):
                self.runner.import_mirror(job, common.load_project('example'), result)
            imp.assert_not_called()


class TransferEvidenceBoundaryTests(unittest.TestCase):
    def test_mismatched_path_is_rejected_before_fingerprint(self):
        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.execute('CREATE TABLE lab_sync_evidence (job TEXT, request INTEGER, path TEXT, size INTEGER, sha256 TEXT)')
        conn.execute('INSERT INTO lab_sync_evidence VALUES (?,?,?,?,?)', ('job', 1, '/trusted/bundle', 5, 'digest'))
        with mock.patch.object(lab_sync, 'transfer_evidence') as fingerprint:
            self.assertFalse(lab_sync.verify_transfer(conn, 'job', 1, {'bundle': '/untrusted/bundle'}))
            fingerprint.assert_not_called()

    def test_hash_read_is_limited_to_size_plus_one(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'bundle'
            path.write_bytes(b'abc')
            actual_read = os.read
            calls = []
            def growing(fd, size):
                calls.append(size)
                if len(calls) > 2:
                    self.fail('read continued beyond declared size plus one')
                data = actual_read(fd, size)
                return data if data else b'x'
            with mock.patch.object(lab_sync.os, 'read', side_effect=growing):
                with self.assertRaises(lab_sync.SyncError):
                    lab_sync.transfer_evidence(str(path))
            self.assertLessEqual(max(calls), 4)

    def test_trusted_size_mismatch_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'bundle'
            path.write_bytes(b'abcd')
            conn = sqlite3.connect(':memory:')
            self.addCleanup(conn.close)
            conn.execute('CREATE TABLE lab_sync_evidence (job TEXT, request INTEGER, path TEXT, size INTEGER, sha256 TEXT)')
            conn.execute('INSERT INTO lab_sync_evidence VALUES (?,?,?,?,?)', ('job', 1, str(path), 3, 'digest'))
            with mock.patch.object(lab_sync.os, 'read', return_value=b'') as read:
                with self.assertRaises(lab_sync.SyncError):
                    lab_sync.verify_transfer(conn, 'job', 1, {'bundle': str(path)})
                read.assert_not_called()
