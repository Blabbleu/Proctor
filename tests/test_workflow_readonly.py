import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from unittest import mock

from proctor import db, workflow

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/workflow-diamond.json'


class WorkflowReadOnlyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='workflow ?#% ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(ROOT / 'config', self.root / 'etc')
        project = self.root / 'etc/projects/example/project.toml'
        project.write_text(project.read_text() + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
        self.state = self.root / 'state ?#%'
        (self.state / 'db').mkdir(parents=True)
        self.path = self.state / 'db/proctor.db'
        self.env = dict(os.environ, PROCTOR_ETC=str(self.root / 'etc'), PROCTOR_STATE=str(self.state))

    def invoke(self, action):
        return subprocess.run([sys.executable, '-m', 'proctor.cli', '--json', 'workflow', action, str(FIXTURE)],
                              cwd=ROOT, env=self.env, text=True, capture_output=True)

    def initialize(self):
        with closing(sqlite3.connect(self.path)) as conn:
            db.init(conn)
            conn.commit()
            self.assertEqual(conn.execute('PRAGMA journal_mode=DELETE').fetchone()[0], 'delete')

    def test_preview_and_status_do_not_modify_read_only_delete_database(self):
        self.initialize()
        self.path.chmod(0o444)
        (self.state / 'db').chmod(0o555)
        self.addCleanup((self.state / 'db').chmod, 0o755)
        before = self.path.read_bytes()
        info = self.path.stat()
        for action in ('preview', 'status'):
            with self.subTest(action=action):
                result = self.invoke(action)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['nodes'][0]['eligibility'], 'eligible')
                self.assertEqual(self.path.read_bytes(), before)
                after = self.path.stat()
                self.assertEqual((after.st_uid, after.st_gid, stat.S_IMODE(after.st_mode)),
                                 (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)))
                with closing(sqlite3.connect(f'{self.path.as_uri()}?mode=ro', uri=True)) as conn:
                    self.assertEqual(conn.execute('PRAGMA journal_mode').fetchone()[0], 'delete')

    def test_missing_database_is_not_created(self):
        for action in ('preview', 'status'):
            with self.subTest(action=action):
                result = self.invoke(action)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.path.exists())

    def test_committed_wal_row_visible_while_writer_remains_open(self):
        self.initialize()
        with closing(sqlite3.connect(self.path)) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            definition = workflow.read_definition(FIXTURE)
            key = workflow.node_key(workflow.definition_hash(definition), 'foundation')
            writer.execute("INSERT INTO jobs(id, project, title, goal, acceptance, harness, state, idem_key, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                           ('wal-job', 'example', 'title', 'goal', '[]', 'mock', 'queued', key, 1))
            writer.commit()
            self.assertTrue(Path(str(self.path) + '-wal').exists())
            for action in ('preview', 'status'):
                with self.subTest(action=action):
                    result = self.invoke(action)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['nodes'][0]['job']['id'], 'wal-job')

    def test_readonly_connection_enforces_query_only(self):
        self.initialize()
        self.path.chmod(0o644)
        with closing(db.connect_readonly(self.path)) as conn:
            self.assertEqual(conn.execute('PRAGMA query_only').fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute('DELETE FROM jobs')
            conn.execute('PRAGMA query_only=OFF')
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute('DELETE FROM jobs')

    def test_cli_closes_inspection_connection_even_on_error(self):
        from proctor import cli
        for action in ('preview', 'status'):
            for fails in (False, True):
                with self.subTest(action=action, fails=fails):
                    conn = sqlite3.connect(':memory:')
                    argv = ['proctor', 'workflow', action, str(FIXTURE)]
                    with mock.patch.object(sys, 'argv', argv), \
                         mock.patch.object(db, 'connect_readonly', return_value=conn), \
                         mock.patch.object(db, 'connect', side_effect=AssertionError('writer opened')), \
                         mock.patch.object(workflow, 'dispatch', side_effect=ValueError('test') if fails else None):
                        if fails:
                            with self.assertRaisesRegex(ValueError, 'test'):
                                cli.main()
                        else:
                            cli.main()
                    with self.assertRaises(sqlite3.ProgrammingError):
                        conn.execute('SELECT 1')
