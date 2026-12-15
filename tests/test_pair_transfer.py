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
    def test_broker_missing_evidence_holds_before_import(self):
        import hashlib
        from proctor import broker
        self.runner.tick()
        project = common.load_project('example')
        digest = hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        request_ids = tuple(db.meta(db.job(self.conn, jid))['sync_req'] for jid in self.ids)
        route = lab_sync.OfflinePairDispatch(request_ids, self.identities, self.source_identity,
                                            common.load_project, digest)
        broker.broker_loop(lambda: self.conn, offline_pair=route)
        self.conn.execute('DROP TRIGGER lab_sync_evidence_no_delete')
        self.conn.execute('DELETE FROM lab_sync_evidence WHERE job=?', (self.ids[0],))
        with mock.patch('proctor.private_git_lab.import_bundle') as imp, \
             mock.patch.object(self.runner, 'launch') as launch, \
             mock.patch.object(self.runner, 'ensure_project_image', side_effect=RuntimeError('boundary')):
            with self.assertLogs('proctor-supervisor', level='ERROR'):
                self.runner.tick()
            self.assertNotIn(self.ids[0], [call.args[3]['job'] for call in imp.call_args_list])
            launch.assert_not_called()
        self.assertFalse(self.conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=?', (self.ids[0],)).fetchone())
        self.assertFalse(self.conn.execute('SELECT 1 FROM attempts WHERE job_id=?', (self.ids[0],)).fetchone())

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


    def test_mock_only_admission_still_holds(self):
        self.conn.execute("UPDATE jobs SET harness='codex' WHERE id=?", (self.ids[0],))
        with mock.patch.object(self.runner, 'launch') as launch:
            self.runner.tick()
            launch.assert_not_called()
        self.assertEqual([db.job(self.conn, j)['state'] for j in self.ids], ['queued', 'queued'])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_cancellation_survives_malformed_sync(self):
        self.runner.tick()
        self.dispatch()
        jid = self.ids[0]
        rid = db.meta(db.job(self.conn, jid))['sync_req']
        self.conn.execute("UPDATE requests SET result='{}' WHERE id=?", (rid,))
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (jid,))
        with mock.patch('proctor.private_git_lab.import_bundle') as imp, mock.patch.object(self.runner, 'launch') as launch, mock.patch.object(self.runner, 'ensure_project_image', side_effect=RuntimeError('boundary')):
            with self.assertLogs('proctor-supervisor', level='ERROR'):
                self.runner.tick()
            self.assertNotIn(jid, [call.args[3]['job'] for call in imp.call_args_list])
            launch.assert_not_called()
        self.assertEqual(db.job(self.conn, jid)['state'], 'cancelled')
        self.assertFalse(self.conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=?', (jid,)).fetchone())

    def check_malformed_sync_hold_and_resume(self, mode):
        self.runner.tick()
        self.dispatch()
        jid, sibling = self.ids
        job = db.job(self.conn, jid)
        rid = db.meta(job)['sync_req']
        sibling_rid = db.meta(db.job(self.conn, sibling))['sync_req']
        original_meta = job['meta']
        request = self.conn.execute('SELECT payload,result FROM requests WHERE id=?', (rid,)).fetchone()
        payload, raw_result = request
        result = json.loads(raw_result)
        self.conn.execute("UPDATE requests SET status='pending' WHERE id=?", (sibling_rid,))
        if mode == 'payload_duplicate':
            payload = '{"project":"example","project":"example"}'
        elif mode == 'result_duplicate':
            raw_result = raw_result[:-1] + ',"head":' + json.dumps(result['head']) + '}'
        elif mode == 'result_remote':
            result['remote'] = 'not-null'
            raw_result = json.dumps(result)
        elif mode == 'result_extra':
            result['extra'] = True
            raw_result = json.dumps(result)
        elif mode == 'result_missing_remote':
            del result['remote']
            raw_result = json.dumps(result)
        elif mode == 'result_missing_head':
            del result['head']
            raw_result = json.dumps(result)
        elif mode == 'result_missing_bundle':
            del result['bundle']
            raw_result = json.dumps(result)
        elif mode == 'metadata_duplicate':
            meta = original_meta[:-1] + ',"sync_req":' + str(rid) + '}'
            self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (meta, jid))
        elif mode == 'metadata_bool':
            self.assertEqual(rid, 1)
            meta = json.loads(original_meta)
            meta['sync_req'] = True
            self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (json.dumps(meta), jid))
        else:
            self.fail('unknown mutation')
        self.conn.execute('UPDATE requests SET payload=?,result=? WHERE id=?', (payload, raw_result, rid))
        with mock.patch('proctor.private_git_lab.import_bundle') as imp, mock.patch.object(self.runner, 'ensure_project_image') as images, mock.patch.object(self.runner, 'launch') as launch:
            self.runner.tick()
            imp.assert_not_called()
            images.assert_not_called()
            launch.assert_not_called()
        self.assertFalse(self.conn.execute('SELECT 1 FROM running_pair_consumed WHERE job=?', (jid,)).fetchone())
        self.assertEqual(db.job(self.conn, jid)['step'], 'sync')
        self.conn.execute('UPDATE jobs SET meta=? WHERE id=?', (original_meta, jid))
        self.conn.execute('UPDATE requests SET payload=?,result=? WHERE id=?', (*request, rid))
        self.conn.execute("UPDATE requests SET status='done' WHERE id=?", (sibling_rid,))
        self.conn.close()
        self.side.close()
        self.conn = sqlite3.connect(self.state / 'db/proctor.db', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.side = sqlite3.connect(Path(self.tmp.name) / 'side.sqlite', isolation_level=None)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.side.close)
        restarted = self.make_runner(PairProof(self.definition, common.load_project('example'), self.base, self.ids))
        with mock.patch.object(restarted, 'ensure_project_image', side_effect=RuntimeError('boundary')) as images, self.assertLogs('proctor-supervisor', level='ERROR'):
            restarted.tick()
        self.assertEqual({c.args[0]['id'] for c in images.call_args_list}, set(self.ids))
        self.assertEqual(images.call_count, 2)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM running_pair_consumed WHERE job=? AND request=?', (jid, rid)).fetchone()[0], 1)
        self.assertTrue(restarted.job_mirror(db.job(self.conn, jid)).is_dir())
        with mock.patch.object(restarted, 'ensure_project_image') as images:
            restarted.tick()
            images.assert_not_called()


def _malformed_test(mode):
    def test(self):
        self.check_malformed_sync_hold_and_resume(mode)
    return test


for _mode in ('payload_duplicate', 'result_duplicate', 'result_remote', 'result_extra',
              'result_missing_remote', 'result_missing_head', 'result_missing_bundle',
              'metadata_duplicate', 'metadata_bool'):
    setattr(PairTransferTests, 'test_malformed_sync_' + _mode, _malformed_test(_mode))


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
