"""Broker boundary: bounded, explicit offline pair, never serial fallback."""
import hashlib
import json
import subprocess
import types
import unittest
from unittest import mock

import test_lab_sync
from test_lab_sync import git
from proctor import broker, db, lab_sync


class BrokerPairTests(unittest.TestCase):
    setUp = test_lab_sync.SyncTests.setUp

    def route(self, ids=None, identities=None, project=None):
        ids = ids or tuple(db.meta(db.job(self.conn, j))['sync_req'] for j in self.identities)
        project = self.project if project is None else project
        digest = hashlib.sha256(json.dumps(project, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        return lab_sync.OfflinePairDispatch(ids, identities or self.identities, self.source_identity,
                                            lambda _: self.project, digest)

    def run_route(self, route):
        with mock.patch.object(broker, 'send_outbox', side_effect=AssertionError('outbox')), \
             mock.patch.dict(broker.HANDLERS, {k: mock.Mock(side_effect=AssertionError('serial handler')) for k in broker.HANDLERS}):
            return broker.broker_loop(lambda: self.conn, offline_pair=route)

    def test_broker_pair_dispatch_and_replay_no_side_effects(self):
        self.conn.execute("INSERT INTO requests(kind,job_id,payload,created_at) VALUES ('publish','unrelated','{}',1)")
        route = self.route()
        self.run_route(route)
        rows = self.conn.execute('SELECT * FROM requests ORDER BY id').fetchall()
        self.assertEqual([r['status'] for r in rows], ['done', 'done', 'pending'])
        for row in rows[:2]:
            result = json.loads(row['result'])
            self.assertEqual((result['head'], result['remote']), (self.base, None))
            self.assertTrue(lab_sync.verify_transfer(self.conn, row['job_id'], row['id'], result))
            self.assertEqual(git(self.src, 'bundle', 'list-heads', result['bundle']), self.base + ' refs/heads/main')
        before = [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')]
        files = sorted(p.name for p in self.xfer.iterdir())
        with mock.patch.object(lab_sync, 'dispatch_sync', side_effect=AssertionError('duplicate')):
            with self.assertRaises(ValueError): self.run_route(route)
        self.assertEqual(before, [tuple(r) for r in self.conn.execute('SELECT * FROM requests ORDER BY id')])
        self.assertEqual(files, sorted(p.name for p in self.xfer.iterdir()))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)

    def test_rejects_wrong_binding_before_any_claim(self):
        first, second = (db.meta(db.job(self.conn, j))['sync_req'] for j in self.identities)
        for change, undo in [
            ("UPDATE jobs SET harness='claude' WHERE id='j-two'", "UPDATE jobs SET harness='mock' WHERE id='j-two'"),
            ("UPDATE jobs SET project='other' WHERE id='j-two'", "UPDATE jobs SET project='sample' WHERE id='j-two'"),
            ("UPDATE jobs SET base_commit='bad' WHERE id='j-two'", "UPDATE jobs SET base_commit=NULL WHERE id='j-two'"),
            (f"UPDATE requests SET status='running' WHERE id={second}", f"UPDATE requests SET status='pending' WHERE id={second}"),
            (f"UPDATE requests SET kind='publish' WHERE id={second}", f"UPDATE requests SET kind='sync' WHERE id={second}"),
            (f"UPDATE requests SET payload='{{}}' WHERE id={second}", f"UPDATE requests SET payload='{{\"project\": \"sample\"}}' WHERE id={second}"),
        ]:
            with self.subTest(change=change):
                self.conn.execute(change)
                with self.assertRaises(ValueError): self.run_route(self.route())
                self.assertEqual(self.conn.execute('SELECT status FROM requests WHERE id=?', (first,)).fetchone()[0], 'pending')
                self.assertEqual(list(self.xfer.iterdir()), [])
                self.conn.execute(undo)
        with self.assertRaises(ValueError): self.run_route(self.route(ids=(first, first)))
        with self.assertRaises(ValueError): self.run_route(self.route(ids=(first, 999)))
        with self.assertRaises(ValueError): self.run_route(self.route(ids=(second, first)))
        wrong = dict(self.project, id='other')
        with self.assertRaises(ValueError): self.run_route(self.route(project=wrong))
        original = self.conn.execute("SELECT meta FROM jobs WHERE id='j-two'").fetchone()[0]
        meta = json.loads(original); meta['sync_req'] = True
        self.conn.execute("UPDATE jobs SET meta=? WHERE id='j-two'", (json.dumps(meta),))
        with self.assertRaises(ValueError): self.run_route(self.route())
        self.conn.execute("UPDATE jobs SET meta=? WHERE id='j-two'", (original,))
        target = self.xfer / (str(second) + '-j-two.bundle')
        target.write_text('retain')
        with self.assertRaises(ValueError): self.run_route(self.route())
        self.assertEqual(target.read_text(), 'retain')
        target.unlink()
        self.assertEqual(self.conn.execute('SELECT status FROM requests WHERE id=?', (first,)).fetchone()[0], 'pending')
        self.assertEqual(list(self.xfer.iterdir()), [])

    def test_moved_base_rejected_before_any_claim(self):
        (self.src / 'a').write_text('changed'); git(self.src, 'commit', '-qam', 'moved')
        with self.assertRaises(ValueError): self.run_route(self.route())
        self.assertEqual([r[0] for r in self.conn.execute('SELECT status FROM requests ORDER BY id')], ['pending', 'pending'])
        self.assertEqual(list(self.xfer.iterdir()), [])

    def test_missing_evidence_never_replayed(self):
        route = self.route()
        self.run_route(route)
        self.conn.execute('DROP TRIGGER lab_sync_evidence_no_delete')
        self.conn.execute('DELETE FROM lab_sync_evidence')
        with mock.patch.object(lab_sync, 'dispatch_sync', side_effect=AssertionError('duplicate')):
            with self.assertRaises(ValueError): self.run_route(route)
        for row in self.conn.execute('SELECT * FROM requests'):
            self.assertFalse(lab_sync.verify_transfer(self.conn, row['job_id'], row['id'], json.loads(row['result'])))

    def test_failure_after_claim_stays_running_and_restart_does_not_resend(self):
        route = self.route()
        original = lab_sync._git
        def fail(source, *args, **kwargs):
            if args[:2] == ('bundle', 'create'):
                raise lab_sync.SyncError('interrupted transfer')
            return original(source, *args, **kwargs)
        with mock.patch.object(lab_sync, '_git', side_effect=fail):
            with self.assertRaises(lab_sync.SyncError): self.run_route(route)
        self.assertEqual([r[0] for r in self.conn.execute('SELECT status FROM requests ORDER BY id')], ['running', 'pending'])
        files = sorted(p.name for p in self.xfer.iterdir())
        with mock.patch.object(lab_sync, 'dispatch_sync', side_effect=AssertionError('duplicate')):
            with self.assertRaises(ValueError): self.run_route(route)
        self.assertEqual(files, sorted(p.name for p in self.xfer.iterdir()))

    def test_default_broker_still_runs_real_serial_sync(self):
        # The production branch claims first and calls the real generic handler.
        self.project['source']['owner'] = 'fixture'
        self.project['publish'] = {}
        (self.root / 'xfer').mkdir(exist_ok=True)
        observed = []
        def owner_git(owner, repo, *args, stdout=None, timeout=300, check=True):
            self.assertEqual((owner, repo), ('fixture', str(self.src)))
            self.assertIn(args[0], ('bundle', 'rev-parse', 'remote'))
            observed.append(args[0])
            return subprocess.run(['/usr/bin/git', '-C', repo, *args], stdout=stdout or subprocess.PIPE,
                                  stderr=subprocess.PIPE, check=check, text=stdout is None,
                                  env={'PATH':'/usr/bin:/bin', 'HOME':str(self.root), 'GIT_CONFIG_NOSYSTEM':'1', 'GIT_TERMINAL_PROMPT':'0'})
        class StopLoop(BaseException): pass
        def handle(conn, req, payload):
            self.assertEqual(conn.execute('SELECT status FROM requests WHERE id=?', (req['id'],)).fetchone()[0], 'running')
            return broker.handle_sync(conn, req, payload)
        with mock.patch.object(broker, 'STATE', self.root), mock.patch.object(broker, 'load_project', return_value=self.project), \
             mock.patch.object(broker, 'owner_git', side_effect=owner_git), mock.patch.object(broker.shutil, 'chown'), \
             mock.patch.object(broker, 'send_outbox'), mock.patch.object(broker, 'time', types.SimpleNamespace(sleep=mock.Mock(side_effect=StopLoop))), \
             mock.patch.dict(broker.HANDLERS, {'sync': handle}):
            with self.assertRaises(StopLoop): broker.broker_loop(lambda: self.conn)
        rows = self.conn.execute('SELECT * FROM requests ORDER BY id').fetchall()
        self.assertEqual([r['status'] for r in rows], ['done', 'done'])
        self.assertEqual(observed, ['bundle', 'rev-parse', 'remote'] * 2)
        for row in rows:
            result = json.loads(row['result'])
            self.assertEqual((result['head'], result['remote']), (self.base, ''))
            self.assertEqual(git(self.src, 'bundle', 'list-heads', result['bundle']), self.base + ' refs/heads/main')
        self.assertIsNone(self.conn.execute("SELECT name FROM sqlite_master WHERE name='lab_sync_evidence'").fetchone())
