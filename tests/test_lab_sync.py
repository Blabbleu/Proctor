import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from proctor import db, private_git_lab
from proctor.lab_supervisor import LabSupervisor
from proctor.supervisor import Supervisor


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # Patch imported aliases as well as common.STATE: disk checks and job
        # paths must stay inside the fixture even on an installed host.
        for target in ('proctor.common.STATE', 'proctor.supervisor.STATE', 'proctor.db.STATE'):
            state_patch = patch(target, self.root)
            state_patch.start()
            self.addCleanup(state_patch.stop)
        self.src = self.root / 'src'; self.src.mkdir()
        git(self.src, 'init', '-q', '-b', 'main')
        git(self.src, 'config', 'user.name', 'Test')
        git(self.src, 'config', 'user.email', 'test@example.invalid')
        (self.src / 'a').write_text('a')
        git(self.src, 'add', 'a'); git(self.src, 'commit', '-qm', 'base')
        self.base = git(self.src, 'rev-parse', 'HEAD')
        self.xfer = self.root / 'xfer'; self.xfer.mkdir(mode=0o700)
        self.store = self.root / 'store'; self.store.mkdir(mode=0o700)
        self.project = {'id':'sample', 'base_branch':'main', 'source':{'path':str(self.src)}, 'limits':{'task_minutes':10}, 'data':{'copy':[], 'mount_ro':[]}}
        self.identities = {j: {'job':j, 'project':'sample', 'source':str(self.src), 'base':self.base, 'branch':'main'} for j in ('j-one','j-two')}
        s = self.src.stat(); c = (self.src / '.git').stat()
        self.source_identity = {'path':str(self.src), 'dev':s.st_dev, 'ino':s.st_ino, 'common_dir':str(self.src / '.git'), 'common_dev':c.st_dev, 'common_ino':c.st_ino, 'xfer':str(self.xfer)}
        self.conn = sqlite3.connect(':memory:', isolation_level=None); self.conn.row_factory = sqlite3.Row; db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.side = sqlite3.connect(':memory:', isolation_level=None); private_git_lab.init_ledger(self.side); self.addCleanup(self.side.close)
        self.sup = LabSupervisor(self.conn, self.side, self.store, self.identities, lambda _: self.project)
        self.sup.settings = {'runner':{'min_free_disk_gb':0}}
        for j in self.identities:
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,step,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (j,'sample','title','goal','[]','mock','mock','queued','queued',1,'{}'))
            with patch('proctor.supervisor.load_project', return_value=self.project):
                Supervisor.start_job(self.sup, db.job(self.conn,j))

    def dispatch(self, job):
        from proctor.lab_sync import dispatch_sync
        return dispatch_sync(self.conn, job, identities=self.identities, source_identity=self.source_identity, project_loader=lambda _: self.project)

    def test_two_real_requests_import_to_private_mirrors(self):
        for job in self.identities:
            result = self.dispatch(job)
            self.assertEqual(result['head'], self.base)
            with patch.object(self.sup, 'ensure_project_image', side_effect=RuntimeError('image boundary')):
                with self.assertRaisesRegex(RuntimeError, 'image boundary'):
                    self.sup.step_sync(db.job(self.conn, job), self.project)
            self.assertEqual(git(self.sup.job_mirror(db.job(self.conn,job)), 'rev-parse', 'refs/remotes/source/main'), self.base)
        self.assertNotEqual(self.sup.job_mirror(db.job(self.conn,'j-one')), self.sup.job_mirror(db.job(self.conn,'j-two')))

    def test_replay_is_rejected(self):
        self.dispatch('j-one')
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_moved_base_is_rejected(self):
        (self.src / 'a').write_text('b'); git(self.src, 'commit', '-qam', 'new')
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_switched_project_path_is_rejected(self):
        self.project['source']['path'] = str(self.root)
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_rejects_other_request_kinds_and_payloads(self):
        rid = db.meta(db.job(self.conn,'j-one'))['sync_req']
        for kind in ('publish', 'merge', 'provider', 'snapshot'):
            self.conn.execute('UPDATE requests SET kind=? WHERE id=?', (kind,rid))
            with self.assertRaises(ValueError): self.dispatch('j-one')
        self.conn.execute('UPDATE requests SET kind=?,payload=? WHERE id=?', ('sync', '{"project":"sample","extra":true}', rid))
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_existing_transfer_is_not_removed(self):
        rid = db.meta(db.job(self.conn,'j-one'))['sync_req']
        target = self.xfer / (str(rid) + '-j-one.bundle')
        target.write_text('retain')
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.assertEqual(target.read_text(), 'retain')

    def test_source_identity_and_transfer_location(self):
        self.source_identity['common_ino'] += 1
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.source_identity['common_ino'] -= 1
        inside = self.src / 'xfer'; inside.mkdir(mode=0o700)
        self.source_identity['xfer'] = str(inside)
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.assertEqual(list(inside.iterdir()), [])

    def test_cancellation_duplicate_payload_and_sibling_mismatch(self):
        rid = db.meta(db.job(self.conn,'j-one'))['sync_req']
        self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', ('j-one',))
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.conn.execute('UPDATE jobs SET cancel_requested=0 WHERE id=?', ('j-one',))
        self.conn.execute('INSERT INTO requests(kind,job_id,payload,created_at) VALUES (?,?,?,?)', ('sync','j-one','{}',1))
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.conn.execute('DELETE FROM requests WHERE id!=? AND job_id=?', (rid,'j-one'))
        self.conn.execute('UPDATE requests SET payload=? WHERE id=?', ('{"project":"sample","project":"sample"}', rid))
        with self.assertRaises(ValueError): self.dispatch('j-one')
        self.conn.execute('UPDATE requests SET payload=? WHERE id=?', ('{"project":"sample"}',rid))
        for field, value in [('base','0'*40), ('branch','other'), ('source','/other'), ('project','other')]:
            original = self.identities['j-two'][field]
            self.identities['j-two'][field] = value
            with self.assertRaises(ValueError): self.dispatch('j-one')
            self.identities['j-two'][field] = original

    def test_replaced_xfer_retains_evidence_and_cannot_publish(self):
        from proctor import lab_sync
        original = lab_sync._git
        def replace(source, *args, **kwargs):
            result = original(source, *args, **kwargs)
            if args[:2] == ('bundle','create'):
                self.xfer.rename(self.root / 'old-xfer')
                self.xfer.mkdir(mode=0o700)
                (self.xfer / ('1-j-one.bundle')).write_text('evidence')
            return result
        with patch.object(lab_sync, '_git', side_effect=replace):
            with self.assertRaises(ValueError): self.dispatch('j-one')
        self.assertEqual((self.xfer / '1-j-one.bundle').read_text(), 'evidence')
        self.assertTrue((self.root / 'old-xfer' / '1-j-one.bundle').exists())
        self.assertEqual(self.conn.execute('SELECT status FROM requests WHERE id=1').fetchone()[0], 'running')
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_cancellation_at_publish_retains_transfer(self):
        from proctor import lab_sync
        original = lab_sync._git
        def cancel(source, *args, **kwargs):
            result = original(source, *args, **kwargs)
            if args[:2] == ('bundle','list-heads'):
                self.conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', ('j-one',))
            return result
        with patch.object(lab_sync, '_git', side_effect=cancel):
            with self.assertRaises(ValueError): self.dispatch('j-one')
        self.assertTrue((self.xfer / '1-j-one.bundle').exists())
        self.assertEqual(self.conn.execute('SELECT status FROM requests WHERE id=1').fetchone()[0], 'running')
        with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_transfer_mutations_at_publication_rejected(self):
        from proctor import lab_sync
        original = lab_sync._git
        for mode in ('replace', 'link', 'size'):
            with self.subTest(mode=mode):
                rid = db.meta(db.job(self.conn,'j-one'))['sync_req']
                target = self.xfer / (str(rid) + '-j-one.bundle')
                def mutate(source, *args, **kwargs):
                    result = original(source, *args, **kwargs)
                    if args[:2] == ('bundle','list-heads'):
                        if mode == 'replace':
                            target.rename(self.xfer / ('original-' + str(rid)))
                            target.write_bytes(b'replacement')
                        elif mode == 'link':
                            os.link(target, self.xfer / 'link')
                        else:
                            with target.open('ab') as f: f.truncate(64 * 1024 * 1024 + 1)
                    return result
                with patch.object(lab_sync, '_git', side_effect=mutate):
                    with self.assertRaises(ValueError): self.dispatch('j-one')
                self.assertTrue(target.exists())
                self.assertEqual(self.conn.execute('SELECT status FROM requests WHERE id=?', (rid,)).fetchone()[0], 'running')
                with self.assertRaises(ValueError): self.dispatch('j-one')
                self.conn.execute("UPDATE requests SET status='failed' WHERE id=?", (rid,))
                new_id = self.sup.request('sync', 'j-one', {'project':'sample'})
                self.sup.set_meta(db.job(self.conn, 'j-one'), sync_req=new_id)

    def test_job_identity_rechecked_at_publication(self):
        from proctor import lab_sync
        original = lab_sync._git
        def mutate(source, *args, **kwargs):
            result = original(source, *args, **kwargs)
            if args[:2] == ('bundle','list-heads'):
                self.conn.execute('UPDATE jobs SET base_branch=? WHERE id=?', ('other','j-one'))
            return result
        with patch.object(lab_sync, '_git', side_effect=mutate):
            with self.assertRaises(ValueError): self.dispatch('j-one')
        self.assertTrue((self.xfer / '1-j-one.bundle').exists())

    def test_unset_base_changed_to_expected_during_transfer_is_rejected(self):
        from proctor import lab_sync
        original = lab_sync._git
        def mutate(source, *args, **kwargs):
            result = original(source, *args, **kwargs)
            if args[:2] == ('bundle','list-heads'):
                self.conn.execute('UPDATE jobs SET base_commit=? WHERE id=?', (self.base,'j-one'))
            return result
        with patch.object(lab_sync, '_git', side_effect=mutate):
            with self.assertRaises(ValueError): self.dispatch('j-one')

    def test_request_job_mismatch_is_rejected(self):
        rid = db.meta(db.job(self.conn,'j-one'))['sync_req']
        self.conn.execute('UPDATE requests SET job_id=? WHERE id=?', ('j-two',rid))
        with self.assertRaises(ValueError): self.dispatch('j-one')
