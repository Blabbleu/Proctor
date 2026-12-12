"""Exercise actual supervisor sync and check routing with disposable Git state."""
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from proctor import db, private_git_lab
from proctor.lab_supervisor import LabSupervisor
from proctor.supervisor import Blocked, Supervisor


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


class LabSupervisorStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        git(self.source, 'init', '-q', '-b', 'main')
        git(self.source, 'config', 'user.name', 'Test')
        git(self.source, 'config', 'user.email', 'test@example.invalid')
        (self.source / 'file').write_text('test')
        git(self.source, 'add', 'file')
        git(self.source, 'commit', '-qm', 'base')
        self.base = git(self.source, 'rev-parse', 'HEAD')
        self.bundle = self.root / 'source.bundle'
        git(self.source, 'bundle', 'create', str(self.bundle), 'refs/heads/main')
        self.store = self.root / 'store'
        self.store.mkdir(mode=0o700)
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.side_path = self.root / 'side.sqlite'
        self.side = sqlite3.connect(self.side_path, isolation_level=None)
        private_git_lab.init_ledger(self.side)
        self.addCleanup(self.side.close)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,step,created_at,base_branch,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          ('j-test', 'sample', 'title', 'goal', '[]', 'mock', 'mock', 'preparing', 'sync', 1, 'main', json.dumps({'sync_req': 1})))
        self.project = {'id': 'sample', 'base_branch': 'main', 'source': {'path': str(self.source)},
                        'data': {'copy': [], 'mount_ro': []}, 'checks': [], 'prepare': []}
        self.identity = {'job': 'j-test', 'project': 'sample', 'source': str(self.source), 'base': self.base, 'branch': 'main'}
        self.sup = LabSupervisor(self.conn, self.side, self.store, {'j-test': self.identity}, lambda _: self.project)
        self.sup.request_result = Mock(return_value=({'bundle': str(self.bundle), 'head': self.base}, {'status': 'done'}))
        self.sup.ensure_project_image = Mock(side_effect=RuntimeError('image boundary'))
        self.sup.ev = Mock()

    def job(self):
        return db.job(self.conn, 'j-test')

    def sync(self):
        with self.assertRaisesRegex(RuntimeError, 'image boundary'):
            self.sup.step_sync(self.job(), self.project)

    def test_actual_sync_import_and_checks_use_private_store(self):
        self.sync()
        expected = self.sup.job_mirror(self.job())
        self.assertEqual(expected, self.store / 'j-test' / 'mirror.git')
        self.assertEqual(git(expected, 'rev-parse', 'refs/remotes/source/main'), self.base)
        jobdir = self.root / 'job'
        (jobdir / 'in').mkdir(parents=True)
        (jobdir / 'in/checks-baseline.json').write_text('{}')
        self.sup.jdir = Mock(return_value=jobdir)
        self.sup.checks_spec = Mock(return_value=jobdir)
        self.sup.launch = Mock(return_value='attempt')
        self.assertEqual(self.sup.launch_checks(self.job(), self.project, 'baseline', self.base), 'attempt')
        self.assertEqual(self.sup.launch.call_args.args[4][0], (str(expected), '/mirror', 'ro'))
        with self.assertRaises(Blocked):
            self.sup.mirror('sample')

    def test_drift_and_marker_rejected_before_checks_launch(self):
        self.sync()
        self.project['source']['path'] = '/changed'
        with self.assertRaises(Blocked):
            self.sup.job_mirror(self.job())
        self.project['source']['path'] = str(self.source)
        (self.store / 'j-test/owner.json').write_text('{}')
        jobdir = self.root / 'job'
        (jobdir / 'in').mkdir(parents=True)
        (jobdir / 'in/checks-baseline.json').write_text('{}')
        self.sup.jdir = Mock(return_value=jobdir)
        self.sup.checks_spec = Mock(return_value=jobdir)
        self.sup.launch = Mock()
        with self.assertRaises(Blocked):
            self.sup.launch_checks(self.job(), self.project, 'baseline', self.base)
        self.sup.launch.assert_not_called()

    def test_authoritative_job_and_reported_head_must_match(self):
        self.sup.request_result.return_value = ({'bundle': str(self.bundle), 'head': '0' * 40}, {'status': 'done'})
        with self.assertRaises(Blocked):
            self.sup.step_sync(self.job(), self.project)
        self.sup.ensure_project_image.assert_not_called()
        self.conn.execute("UPDATE jobs SET project='changed' WHERE id='j-test'")
        with self.assertRaises(Blocked):
            self.sup.job_mirror(self.job())

    def test_restart_reopens_record_and_rejects_missing_root(self):
        self.sync()
        side = sqlite3.connect(self.side_path, isolation_level=None)
        self.addCleanup(side.close)
        restarted = LabSupervisor(self.conn, side, self.store, {'j-test': self.identity}, lambda _: self.project)
        self.assertEqual(restarted.job_mirror(self.job()), self.store / 'j-test/mirror.git')
        self.store.rename(self.root / 'moved-store')
        with self.assertRaises(Blocked):
            restarted.job_mirror(self.job())

    def test_constructor_copies_identities_and_rejects_same_ledger(self):
        self.identity['source'] = '/changed-after-construction'
        self.sync()
        self.assertEqual(self.sup.job_mirror(self.job()), self.store / 'j-test/mirror.git')
        with self.assertRaises(ValueError):
            LabSupervisor(self.conn, self.conn, self.store, {}, lambda _: self.project)

    def test_normal_supervisor_job_mirror_remains_serial_path(self):
        s = Supervisor.__new__(Supervisor)
        s.mirror = Mock(return_value=self.root / 'shared')
        self.assertEqual(s.job_mirror({'project': 'sample'}), self.root / 'shared')
        s.mirror.assert_called_once_with('sample')
